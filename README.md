# listmode-parser

Dependency-free Python parser for metadata embedded near the tail of Siemens listmode/raw files such as `.ptr` and `.ptd`.

Tested with Siemens listmode/raw files from:

- Siemens NAEOTOM Alpha
- Siemens Biograph 128
- Siemens Biograph Vision Quadra

- read tail ranges of `64 KiB`, `384 KiB`, then `1 MiB`
- find the embedded `DICM` marker used by the raw tail metadata
- parse explicit VR little-endian DICOM elements
- expose all parseable top-level tags, not only PatientID

## Library Use

```python
from listmode_parser import get_patient_id, read_metadata_dict

patient_id = get_patient_id(r"C:\path\file.ptr")
metadata = read_metadata_dict(r"C:\path\file.ptd")

print(patient_id)
print(metadata["0010,0020"]["value"])
```

## CLI Use

```powershell
python -m listmode_parser C:\path\file.ptr
python -m listmode_parser C:\path\file.ptd --patient-id
python -m listmode_parser C:\path\file.ptd --tag 0010,0020
python -m listmode_parser C:\path\file.ptd --sidecar
python -m listmode_parser C:\path\file.ptd --sidecar --out C:\metadata\file.ptd.metadata.json
```

When installed as a package:

```powershell
listmode-parser C:\path\file.ptd --json
```

## Notes

This is intentionally small and dependency-free. It is not a replacement for a full DICOM toolkit such as pydicom. It focuses on the top-level tail metadata needed from listmode/raw files and skips complex nested sequence contents.

Sidecar export writes JSON metadata only. It does not modify or anonymise the source raw file.
