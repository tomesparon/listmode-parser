import contextlib
import io
import json
import os
import struct
import sys
import tempfile
import unittest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from listmode_parser import get_patient_id, read_metadata, read_metadata_dict  # noqa: E402
from listmode_parser.cli import main, normalize_tag_arg  # noqa: E402
from listmode_parser.dicom_tail import parse_dicom_bytes, read_tail_bytes  # noqa: E402
from listmode_parser.sidecar import default_sidecar_path, write_sidecar  # noqa: E402


def element(group, elem, vr, value):
    if isinstance(value, str):
        raw = value.encode("ascii")
        if len(raw) % 2:
            raw += b"\x00" if vr == "UI" else b" "
    else:
        raw = value

    head = struct.pack("<HH", group, elem) + vr.encode("ascii")
    if vr in {"OB", "OD", "OF", "OL", "OW", "SQ", "UC", "UR", "UT", "UN"}:
        return head + b"\x00\x00" + struct.pack("<I", len(raw)) + raw
    return head + struct.pack("<H", len(raw)) + raw


def dicom_tail():
    return (
        b"prefix"
        + (b"\x00" * 128)
        + b"DICM"
        + element(0x0002, 0x0010, "UI", "1.2.840.10008.1.2.1")
        + element(0x0010, 0x0010, "PN", "Bloggs^Joe")
        + element(0x0010, 0x0020, "LO", "S306526925")
        + element(0x0010, 0x0021, "LO", "SITE")
        + element(0x0010, 0x0030, "DA", "19560702")
        + element(0x0028, 0x0010, "US", struct.pack("<H", 512))
        + (b"\x00" * 64)
    )


class DicomTailTests(unittest.TestCase):
    def test_parse_all_available_top_level_tags(self):
        path = self._write_temp_file(dicom_tail())
        metadata = read_metadata_dict(path)

        self.assertEqual(metadata["0010,0010"]["value"], "Bloggs^Joe")
        self.assertEqual(metadata["0010,0020"]["value"], "S306526925")
        self.assertEqual(metadata["0010,0021"]["value"], "SITE")
        self.assertEqual(metadata["0010,0030"]["value"], "19560702")
        self.assertEqual(metadata["0028,0010"]["value"], 512)

    def test_get_patient_id_matches_powershell_helper_behavior(self):
        path = self._write_temp_file(b"leading raw bytes" + dicom_tail())
        self.assertEqual(get_patient_id(path), "S306526925")

    def test_read_tail_uses_increasing_ranges_until_marker_is_found(self):
        body = b"x" * (70 * 1024)
        path = self._write_temp_file(body + dicom_tail())
        tail = read_tail_bytes(path)

        self.assertIn(b"DICM", tail)
        self.assertLess(len(tail), os.path.getsize(path))

    def test_parse_bytes_api_accepts_already_read_data(self):
        elements = parse_dicom_bytes(dicom_tail())
        tags = [item.tag for item in elements]

        self.assertIn("0010,0020", tags)

    def test_cli_prints_unquoted_tag_value(self):
        path = self._write_temp_file(dicom_tail())
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            exit_code = main([path, "--tag", "0010,0030"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(output.getvalue().strip(), "19560702")

    def test_cli_normalizes_common_tag_forms(self):
        self.assertEqual(normalize_tag_arg(["0010,0030"]), "0010,0030")
        self.assertEqual(normalize_tag_arg(["00100030"]), "0010,0030")
        self.assertEqual(normalize_tag_arg(["(0010,0030)"]), "0010,0030")
        self.assertEqual(normalize_tag_arg(["0010", "0030"]), "0010,0030")
        self.assertEqual(normalize_tag_arg(["10,30"]), "0010,0030")
        self.assertEqual(normalize_tag_arg(["10", "30"]), "0010,0030")

    def test_write_sidecar_defaults_next_to_source(self):
        path = self._write_temp_file(dicom_tail())
        sidecar_path = write_sidecar(path)
        self.addCleanup(_remove_file, sidecar_path)

        self.assertEqual(sidecar_path, default_sidecar_path(path))
        with open(sidecar_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)

        self.assertEqual(payload["schema"], "listmode-parser-sidecar")
        self.assertEqual(payload["source"]["name"], os.path.basename(path))
        self.assertEqual(payload["metadata"]["0010,0030"]["value"], "19560702")

    def test_cli_writes_sidecar_to_explicit_output_path(self):
        path = self._write_temp_file(dicom_tail())
        out_path = path + ".custom.json"
        self.addCleanup(_remove_file, out_path)
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            exit_code = main([path, "--sidecar", "--out", out_path])

        self.assertEqual(exit_code, 0)
        self.assertEqual(output.getvalue().strip(), out_path)
        with open(out_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload["metadata"]["0010,0020"]["value"], "S306526925")

    def _write_temp_file(self, data):
        handle = tempfile.NamedTemporaryFile(delete=False)
        with handle:
            handle.write(data)
        self.addCleanup(_remove_file, handle.name)
        return handle.name


def _remove_file(path):
    if os.path.exists(path):
        os.unlink(path)


if __name__ == "__main__":
    unittest.main()
