import gzip
import struct
import tempfile
import unittest
from pathlib import Path

from file_validation import validate_research_file


def field(value, width):
    return str(value).encode("ascii").ljust(width, b" ")


def make_edf():
    fixed = (
        field("0", 8) + field("", 80) + field("", 80) + field("01.01.01", 8) + field("00.00.00", 8)
        + field(512, 8) + field("", 44) + field(1, 8) + field(1, 8) + field(1, 4)
    )
    groups = [
        field("EEG Fp1", 16), field("", 80), field("uV", 8), field(-100, 8), field(100, 8),
        field(-32768, 8), field(32767, 8), field("", 80), field(2, 8), field("", 32),
    ]
    return fixed + b"".join(groups) + b"\0" * 4


def make_nifti():
    data = bytearray(352 + 2 * 2 * 2 * 2)
    struct.pack_into("<i", data, 0, 348)
    struct.pack_into("<8h", data, 40, 3, 2, 2, 2, 1, 1, 1, 1)
    struct.pack_into("<h", data, 70, 4)
    struct.pack_into("<h", data, 72, 16)
    struct.pack_into("<8f", data, 76, 1, 1, 1, 1, 0, 0, 0, 0)
    struct.pack_into("<f", data, 108, 352)
    struct.pack_into("<h", data, 252, 1)
    data[344:348] = b"n+1\0"
    return bytes(data)


class FileValidationTests(unittest.TestCase):
    def test_edf_structural_metadata_and_signal_record_are_checked(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "recording.edf"
            path.write_bytes(make_edf())
            result = validate_research_file("eeg", path, path.name)
        self.assertEqual(result["channel_count"], 1)
        self.assertEqual(result["channel_labels"], ["EEG Fp1"])
        self.assertEqual(result["sampling_rates_hz"], [2.0])
        self.assertEqual(result["duration_seconds"], 1.0)
        self.assertEqual(result["scientific_qc"], "not_run")

    def test_truncated_nifti_fails_and_gzipped_nifti_is_supported(self):
        with tempfile.TemporaryDirectory() as temporary:
            truncated = Path(temporary) / "broken.nii"
            truncated.write_bytes(make_nifti()[:-2])
            with self.assertRaisesRegex(ValueError, "truncated"):
                validate_research_file("mri", truncated, truncated.name)
            compressed = Path(temporary) / "scan.nii.gz"
            compressed.write_bytes(gzip.compress(make_nifti()))
            result = validate_research_file("mri", compressed, compressed.name)
        self.assertEqual(result["dimensions"], [2, 2, 2])
        self.assertEqual(result["orientation_metadata"], "qform")
        self.assertEqual(result["scientific_qc"], "not_run")

    def test_wrong_modality_format_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "scan.dcm"
            path.write_bytes(b"not parsed by the current workflow")
            with self.assertRaisesRegex(ValueError, "NIfTI-1"):
                validate_research_file("mri", path, path.name)


if __name__ == "__main__":
    unittest.main()
