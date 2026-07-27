# Changelog

## 0.1.0

Initial release.

- Added dependency-free Siemens raw/listmode tail metadata parsing.
- Added CLI tag lookup and PatientID helper.
- Added JSON sidecar export.
- Added support notes for the Siemens scanner families tested in the README.
- Added install command: `pip install listmode-parser`.
- Added CLI examples for tag lookup, PatientID, full JSON output, and sidecar export.
- Added library examples for `read_metadata_dict`, `get_patient_id`, `build_sidecar`, and `write_sidecar`.
- Documented limitations: this is a tail-DICOM metadata reader, not a full DICOM parser, reconstruction tool, or anonymisation tool.
