import argparse
import json
import re
import sys

from .dicom_tail import DicomTailError, get_patient_id, read_metadata_dict
from .sidecar import write_sidecar


def build_parser():
    parser = argparse.ArgumentParser(
        prog="listmode-parser",
        description="Parse embedded DICOM tail metadata from Siemens listmode/raw files.",
    )
    parser.add_argument("path", help="Path to a .ptr, .ptd, or related raw file.")
    parser.add_argument("--patient-id", action="store_true", help="Print only PatientID (0010,0020).")
    parser.add_argument(
        "--issuer-fallback",
        action="store_true",
        help="For --patient-id, fall back to Issuer of Patient ID (0010,0021).",
    )
    parser.add_argument("--tag", nargs="+", help="Print one tag value, for example 0010,0020.")
    parser.add_argument("--json", action="store_true", help="Print metadata as JSON.")
    parser.add_argument(
        "--sidecar",
        action="store_true",
        help="Write a JSON sidecar next to the source file as <file>.metadata.json.",
    )
    parser.add_argument("--out", help="Output path for --sidecar.")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.patient_id:
            patient_id = get_patient_id(args.path, include_issuer_fallback=args.issuer_fallback)
            if not patient_id:
                return 2
            print(patient_id)
            return 0

        if args.sidecar:
            sidecar_path = write_sidecar(args.path, out_path=args.out)
            print(sidecar_path)
            return 0

        metadata = read_metadata_dict(args.path)
        if args.tag:
            key = normalize_tag_arg(args.tag)
            item = metadata.get(key)
            if not item:
                return 2
            print(item["value"])
            return 0

        print(json.dumps(metadata, indent=2, sort_keys=True))
        return 0
    except DicomTailError as exc:
        print(str(exc), file=sys.stderr)
        return 1


def normalize_tag_arg(value):
    if isinstance(value, (list, tuple)):
        value = ",".join(str(part) for part in value)
    raw_value = str(value)
    parts = re.split(r"[^0-9A-Fa-f]+", raw_value.strip())
    parts = [part for part in parts if part]
    if len(parts) == 2 and all(1 <= len(part) <= 4 for part in parts):
        return f"{parts[0].zfill(4)},{parts[1].zfill(4)}".upper()

    key = re.sub(r"[^0-9A-Fa-f]", "", raw_value)
    if len(key) != 8:
        raise DicomTailError(f"Invalid DICOM tag: {value}")
    return (key[:4] + "," + key[4:]).upper()


if __name__ == "__main__":
    raise SystemExit(main())
