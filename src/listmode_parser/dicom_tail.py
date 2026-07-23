from dataclasses import dataclass
import struct
from typing import Any, Dict, Iterable, List, Optional, Tuple


DICM_MARKER = b"DICM"
TAIL_TIERS = (64 * 1024, 384 * 1024, 1024 * 1024)
LONG_VRS = {"OB", "OD", "OF", "OL", "OW", "SQ", "UC", "UR", "UT", "UN"}
TEXT_VRS = {
    "AE",
    "AS",
    "CS",
    "DA",
    "DS",
    "DT",
    "IS",
    "LO",
    "LT",
    "PN",
    "SH",
    "ST",
    "TM",
    "UC",
    "UI",
    "UR",
    "UT",
}
NUMERIC_VRS = {"FL", "FD", "SL", "SS", "UL", "US"}


class DicomTailError(Exception):
    """Base error for tail metadata parsing."""


class NoDicomTailError(DicomTailError):
    """Raised when no embedded DICOM marker is found in the scanned tail bytes."""


class UnsupportedTransferSyntaxError(DicomTailError):
    """Raised when the embedded dataset uses a transfer syntax this parser cannot read."""


@dataclass(frozen=True)
class DicomElement:
    group: int
    element: int
    vr: str
    length: int
    value: Any
    offset: int
    raw_value: bytes

    @property
    def tag(self) -> str:
        return f"{self.group:04X},{self.element:04X}"

    def as_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "vr": self.vr,
            "length": self.length,
            "value": self.value,
            "offset": self.offset,
        }


def read_metadata(path: str, max_tail_bytes: int = TAIL_TIERS[-1]) -> List[DicomElement]:
    """Read all parseable top-level DICOM elements from the embedded tail metadata."""
    tail = read_tail_bytes(path, max_tail_bytes=max_tail_bytes)
    marker_offset = tail.find(DICM_MARKER)
    if marker_offset < 0:
        raise NoDicomTailError(f"No embedded DICM marker found in tail metadata: {path}")

    return parse_dicom_bytes(tail, marker_offset=marker_offset)


def read_metadata_dict(path: str, max_tail_bytes: int = TAIL_TIERS[-1]) -> Dict[str, Dict[str, Any]]:
    """Read metadata keyed by uppercase DICOM tag, for example '0010,0020'."""
    return {element.tag: element.as_dict() for element in read_metadata(path, max_tail_bytes=max_tail_bytes)}


def get_patient_id(
    path: str,
    include_issuer_fallback: bool = False,
    max_tail_bytes: int = TAIL_TIERS[-1],
) -> Optional[str]:
    """Return PatientID (0010,0020), optionally falling back to issuer (0010,0021)."""
    metadata = read_metadata_dict(path, max_tail_bytes=max_tail_bytes)
    patient_id = _normalized_string_value(metadata.get("0010,0020"))
    if patient_id:
        return patient_id.upper()

    if include_issuer_fallback:
        issuer = _normalized_string_value(metadata.get("0010,0021"))
        if issuer:
            return issuer.upper()

    return None


def read_tail_bytes(path: str, max_tail_bytes: int = TAIL_TIERS[-1]) -> bytes:
    """Read increasing tail ranges until the DICM marker is found or the cap is reached."""
    with open(path, "rb") as handle:
        handle.seek(0, 2)
        file_length = handle.tell()
        if file_length <= 0:
            return b""

        tiers = tuple(tier for tier in TAIL_TIERS if tier <= max_tail_bytes)
        if not tiers or tiers[-1] != max_tail_bytes:
            tiers = tiers + (max_tail_bytes,)

        last_tail = b""
        for desired in tiers:
            range_bytes = min(file_length, int(desired))
            if range_bytes <= 0:
                continue
            handle.seek(file_length - range_bytes)
            tail = handle.read(range_bytes)
            last_tail = tail
            if DICM_MARKER in tail or range_bytes >= file_length:
                return tail

        return last_tail


def parse_dicom_bytes(data: bytes, marker_offset: Optional[int] = None) -> List[DicomElement]:
    """Parse top-level DICOM elements from bytes containing a DICM marker."""
    if marker_offset is None:
        marker_offset = data.find(DICM_MARKER)
    if marker_offset < 0:
        raise NoDicomTailError("No embedded DICM marker found in supplied bytes.")

    offset = marker_offset + len(DICM_MARKER)
    end = len(data)
    elements: List[DicomElement] = []
    explicit_vr = True
    little_endian = True

    while offset + 8 <= end:
        parsed = _read_element(data, offset, end, explicit_vr=explicit_vr, little_endian=little_endian)
        if parsed is None:
            break

        element, next_offset = parsed
        elements.append(element)

        if element.tag == "0002,0010":
            transfer_syntax = _normalized_value(element.value)
            explicit_vr, little_endian = _transfer_syntax_modes(transfer_syntax)

        offset = next_offset

    return elements


def _read_element(
    data: bytes,
    offset: int,
    end: int,
    explicit_vr: bool,
    little_endian: bool,
) -> Optional[Tuple[DicomElement, int]]:
    endian = "<" if little_endian else ">"
    if offset + 8 > end:
        return None

    group, element = struct.unpack_from(endian + "HH", data, offset)
    if group == 0 and element == 0:
        return None
    if group == 0xFFFE:
        return None

    if explicit_vr:
        vr_bytes = data[offset + 4 : offset + 6]
        if not _is_vr(vr_bytes):
            return None
        vr = vr_bytes.decode("ascii")
        if vr in LONG_VRS:
            if offset + 12 > end:
                return None
            length = struct.unpack_from(endian + "I", data, offset + 8)[0]
            value_offset = offset + 12
        else:
            length = struct.unpack_from(endian + "H", data, offset + 6)[0]
            value_offset = offset + 8
    else:
        vr = "UN"
        length = struct.unpack_from(endian + "I", data, offset + 4)[0]
        value_offset = offset + 8

    if length == 0xFFFFFFFF:
        next_offset = _skip_undefined_length_item(data, value_offset, end, endian)
        raw_value = data[value_offset:next_offset]
        value = None
        return DicomElement(group, element, vr, length, value, offset, raw_value), next_offset

    value_end = value_offset + length
    if length < 0 or value_end > end:
        return None

    raw_value = data[value_offset:value_end]
    value = decode_value(vr, raw_value, little_endian=little_endian)
    return DicomElement(group, element, vr, length, value, offset, raw_value), value_end


def decode_value(vr: str, raw_value: bytes, little_endian: bool = True) -> Any:
    if vr in TEXT_VRS or vr == "UN":
        text = raw_value.rstrip(b"\x00 ").decode("utf-8", errors="replace")
        if "\\" in text:
            return [part.strip() for part in text.split("\\")]
        return text.strip()

    endian = "<" if little_endian else ">"
    if vr in NUMERIC_VRS:
        return _decode_numeric(vr, raw_value, endian)

    if vr == "AT" and len(raw_value) % 4 == 0:
        tags = []
        for index in range(0, len(raw_value), 4):
            group, element = struct.unpack_from(endian + "HH", raw_value, index)
            tags.append(f"{group:04X},{element:04X}")
        return tags[0] if len(tags) == 1 else tags

    return raw_value.hex()


def _decode_numeric(vr: str, raw_value: bytes, endian: str) -> Any:
    formats = {
        "FL": "f",
        "FD": "d",
        "SL": "i",
        "SS": "h",
        "UL": "I",
        "US": "H",
    }
    sizes = {
        "FL": 4,
        "FD": 8,
        "SL": 4,
        "SS": 2,
        "UL": 4,
        "US": 2,
    }
    size = sizes[vr]
    if len(raw_value) % size != 0:
        return raw_value.hex()

    values = [
        struct.unpack_from(endian + formats[vr], raw_value, index)[0]
        for index in range(0, len(raw_value), size)
    ]
    return values[0] if len(values) == 1 else values


def _transfer_syntax_modes(transfer_syntax: str) -> Tuple[bool, bool]:
    if transfer_syntax == "1.2.840.10008.1.2":
        return False, True
    if transfer_syntax == "1.2.840.10008.1.2.1":
        return True, True
    if transfer_syntax == "1.2.840.10008.1.2.1.99":
        return True, True
    if transfer_syntax == "1.2.840.10008.1.2.2":
        raise UnsupportedTransferSyntaxError("Explicit VR big-endian DICOM is not supported.")
    return True, True


def _skip_undefined_length_item(data: bytes, offset: int, end: int, endian: str) -> int:
    cursor = offset
    while cursor + 8 <= end:
        group, element = struct.unpack_from(endian + "HH", data, cursor)
        length = struct.unpack_from(endian + "I", data, cursor + 4)[0]
        cursor += 8
        if group == 0xFFFE and element == 0xE0DD:
            return cursor
        if length == 0xFFFFFFFF:
            return end
        cursor += length
    return end


def _is_vr(value: bytes) -> bool:
    return len(value) == 2 and all(65 <= byte <= 90 for byte in value)


def _normalized_string_value(item: Optional[Dict[str, Any]]) -> Optional[str]:
    if not item:
        return None
    value = item.get("value")
    normalized = _normalized_value(value)
    return normalized or None


def _normalized_value(value: Any) -> str:
    if isinstance(value, list):
        value = "\\".join(str(part) for part in value)
    return str(value).strip().strip("\x00 ") if value is not None else ""
