from datetime import datetime, timezone
import json
import os
from typing import Any, Dict, Optional

from .dicom_tail import read_metadata_dict


SIDECAR_SCHEMA_VERSION = "0.1"


def default_sidecar_path(path: str) -> str:
    return f"{path}.metadata.json"


def build_sidecar(path: str) -> Dict[str, Any]:
    stat = os.stat(path)
    return {
        "schema": "listmode-parser-sidecar",
        "schema_version": SIDECAR_SCHEMA_VERSION,
        "source": {
            "path": os.path.abspath(path),
            "name": os.path.basename(path),
            "size_bytes": stat.st_size,
            "modified_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        },
        "metadata": read_metadata_dict(path),
    }


def write_sidecar(path: str, out_path: Optional[str] = None) -> str:
    sidecar_path = out_path or default_sidecar_path(path)
    parent = os.path.dirname(os.path.abspath(sidecar_path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    payload = build_sidecar(path)
    with open(sidecar_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")

    return sidecar_path
