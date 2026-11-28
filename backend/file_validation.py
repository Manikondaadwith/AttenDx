"""Structural file checks for the guided assessment upload step.

These checks confirm a readable container and consistent structural metadata only.
They are not scientific QC and do not run EEG/MRI preprocessing.
"""
import gzip
import math
import struct
from pathlib import Path


MAX_DECOMPRESSED_BYTES = 1_073_741_824
NIFTI_BITS_PER_VOXEL = {2: 8, 4: 16, 8: 32, 16: 32, 32: 64, 64: 64, 128: 24, 256: 8, 512: 16, 768: 32, 1024: 64, 1280: 128}


def _number(raw: bytes, format_code: str) -> float:
    value = struct.unpack(format_code, raw)[0]
    if not math.isfinite(float(value)):
        raise ValueError("The file contains invalid numeric metadata.")
    return value


def _edf(path: Path, is_bdf: bool) -> dict:
    size = path.stat().st_size
    with path.open("rb") as stream:
        fixed = stream.read(256)
        if len(fixed) != 256:
            raise ValueError("The EDF/BDF fixed header is incomplete.")
        def integer(start, end, label):
            raw = fixed[start:end].decode("ascii", "ignore").strip()
            try:
                return int(raw)
            except ValueError as error:
                raise ValueError(f"The {label} field in the EDF/BDF header is invalid.") from error
        header_bytes = integer(184, 192, "header size")
        records = integer(236, 244, "record count")
        record_seconds = float(fixed[244:252].decode("ascii", "ignore").strip() or "nan")
        signal_count = integer(252, 256, "signal count")
        if header_bytes < 256 or signal_count < 1 or header_bytes != 256 + signal_count * 256:
            raise ValueError("The EDF/BDF header size and signal count do not agree.")
        if not math.isfinite(record_seconds) or record_seconds <= 0:
            raise ValueError("The recording duration per data record is missing or invalid.")
        stream.seek(0)
        header = stream.read(header_bytes)
        if len(header) != header_bytes:
            raise ValueError("The EDF/BDF signal metadata is incomplete.")
        cursor = 256
        labels = []
        groups = ((16, "label"), (80, "transducer"), (8, "physical dimension"), (8, "physical minimum"), (8, "physical maximum"), (8, "digital minimum"), (8, "digital maximum"), (80, "prefilter"), (8, "samples per record"), (32, "reserved"))
        fields = {}
        for width, name in groups:
            raw = header[cursor:cursor + width * signal_count]
            if len(raw) != width * signal_count:
                raise ValueError("The EDF/BDF signal metadata is incomplete.")
            fields[name] = [raw[i * width:(i + 1) * width].decode("ascii", "ignore").strip() for i in range(signal_count)]
            cursor += width * signal_count
        labels = [label for label in fields["label"] if label]
        if len(labels) != signal_count:
            raise ValueError("One or more EDF/BDF channels have no channel label.")
        try:
            samples_per_record = [int(item) for item in fields["samples per record"]]
        except ValueError as error:
            raise ValueError("The EDF/BDF sampling metadata is invalid.") from error
        if any(value <= 0 for value in samples_per_record):
            raise ValueError("The EDF/BDF file is missing valid samples-per-record metadata.")
        bytes_per_sample = 3 if is_bdf else 2
        bytes_per_record = sum(samples_per_record) * bytes_per_sample
        payload_bytes = size - header_bytes
        if payload_bytes <= 0 or payload_bytes % bytes_per_record:
            raise ValueError("The EDF/BDF signal data is truncated or does not match the declared channels.")
        actual_records = payload_bytes // bytes_per_record
        if records not in {-1, actual_records}:
            raise ValueError("The EDF/BDF record count does not match the stored signal data.")
        rates = [round(samples / record_seconds, 6) for samples in samples_per_record]
        total_seconds = actual_records * record_seconds
        return {"format": "BDF" if is_bdf else "EDF", "channel_count": signal_count, "channel_labels": labels, "sampling_rates_hz": rates, "duration_seconds": total_seconds, "structural_checks": "passed", "scientific_qc": "not_run", "processing": "not_configured"}


def edf_timeline_preview(path: Path, max_points: int = 700) -> dict:
    """Return a bounded, raw first-channel trace spanning the EDF recording."""
    with path.open("rb") as stream:
        fixed = stream.read(256)
        header_bytes = int(fixed[184:192].decode("ascii").strip())
        records = int(fixed[236:244].decode("ascii").strip())
        record_seconds = float(fixed[244:252].decode("ascii").strip())
        channels = int(fixed[252:256].decode("ascii").strip())
        header = stream.read(header_bytes - 256)
        cursor = 0
        widths = (16, 80, 8, 8, 8, 8, 8, 80, 8, 32)
        fields = []
        for width in widths:
            raw = header[cursor:cursor + width * channels]
            fields.append([raw[index * width:(index + 1) * width].decode("ascii", "ignore").strip() for index in range(channels)])
            cursor += width * channels
        labels, units, physical_min, physical_max, digital_min, digital_max, _, _, samples, _ = fields
        sample_counts = [int(value) for value in samples]
        per_record_bytes = sum(sample_counts) * 2
        file_records = (path.stat().st_size - header_bytes) // per_record_bytes
        total_samples = file_records * sample_counts[0]
        rate = sample_counts[0] / record_seconds
        take = min(total_samples, max_points)
        if take < 2:
            return {"channel": labels[0], "unit": units[0], "sampling_rate_hz": rate, "duration_seconds": 0, "points": []}
        step = max(1, math.ceil(total_samples / take))
        window_count = math.ceil(total_samples / step)
        sums = [0.0] * window_count
        square_sums = [0.0] * window_count
        counts = [0] * window_count
        raw_waveform = []
        raw_sample_count = min(total_samples, max(2, int(rate * 10)))
        raw_step = max(1, math.ceil(raw_sample_count / max_points))
        channel_offset = 0
        for index in range(channels):
            if index == 0:
                break
            channel_offset += sample_counts[index] * 2
        for record_index in range(file_records):
            stream.seek(header_bytes + record_index * per_record_bytes + channel_offset)
            raw = stream.read(sample_counts[0] * 2)
            digital = [item[0] for item in struct.iter_unpack("<h", raw)]
            if not digital:
                continue
            try:
                pmin, pmax = float(physical_min[0]), float(physical_max[0])
                dmin, dmax = float(digital_min[0]), float(digital_max[0])
            except ValueError:
                pmin, pmax, dmin, dmax = -1.0, 1.0, -32768.0, 32767.0
            scale = (pmax - pmin) / (dmax - dmin) if dmax != dmin else 1.0
            base = record_index * sample_counts[0]
            for sample_index, sample in enumerate(digital):
                value = pmin + (sample - dmin) * scale
                global_index = base + sample_index
                if global_index < raw_sample_count and global_index % raw_step == 0:
                    raw_waveform.append({"t": round(global_index / rate, 4), "v": round(value, 6)})
                window = global_index // step
                sums[window] += value
                square_sums[window] += value * value
                counts[window] += 1
        duration = total_samples / rate if rate else 0.0
        points = []
        for window, count in enumerate(counts):
            if not count:
                continue
            mean = sums[window] / count
            rms = math.sqrt(max(0.0, square_sums[window] / count - mean * mean))
            midpoint = min(total_samples, window * step + count / 2)
            points.append({"t": round(midpoint / rate, 4), "v": round(rms, 6)})
        return {"channel": labels[0], "unit": units[0] or "unknown", "sampling_rate_hz": rate, "duration_seconds": duration, "window_seconds": round(step / rate, 4), "display_mode": "windowed_rms_envelope", "points": points[:max_points], "waveform": {"duration_seconds": min(duration, 10.0), "display_mode": "raw_waveform", "points": raw_waveform[:max_points]}}


def matlab_eeg_timeline_preview(path: Path, max_points: int = 700) -> dict | None:
    """Read a bounded first-channel preview from an embedded MATLAB v5 EEG.data matrix."""
    numeric_formats = {
        1: ("b", 1), 2: ("B", 1), 3: ("h", 2), 4: ("H", 2),
        5: ("i", 4), 6: ("I", 4), 7: ("f", 4), 9: ("d", 8),
        12: ("q", 8), 13: ("Q", 8),
    }
    with path.open("rb") as stream:
        header = stream.read(128)
        if b"MATLAB 5.0 MAT-file" not in header[:64]:
            return None
        endian_mark = header[126:128]
        endian = "<" if endian_mark == b"IM" else ">" if endian_mark == b"MI" else None
        if not endian:
            return None

        def read_tag():
            raw = stream.read(8)
            if len(raw) != 8:
                return None
            first, second = struct.unpack(endian + "II", raw)
            small_size = first >> 16
            if small_size:
                if small_size > 4:
                    return None
                return first & 0xFFFF, small_size, raw[4:4 + small_size], True
            return first, second, None, False

        def payload(tag):
            code, size, inline, is_small = tag
            if is_small:
                return inline
            data = stream.read(size)
            stream.seek((8 - size % 8) % 8, 1)
            return data

        rate = None
        channels = None
        data_matrix = None
        while True:
            matrix_start = stream.tell()
            outer = read_tag()
            if not outer:
                break
            outer_type, outer_size, _, outer_small = outer
            matrix_end = stream.tell() + outer_size + ((8 - outer_size % 8) % 8)
            if outer_small or outer_type != 14:
                stream.seek(matrix_end)
                continue
            flags = read_tag()
            if not flags:
                break
            payload(flags)
            dims_tag = read_tag()
            if not dims_tag:
                break
            dims_raw = payload(dims_tag)
            dims = tuple(value for value in struct.unpack(endian + f"{len(dims_raw) // 4}i", dims_raw) if value > 0) if len(dims_raw) >= 8 else ()
            name_tag = read_tag()
            if not name_tag:
                break
            name_raw = payload(name_tag)
            name = name_raw.decode("ascii", "ignore") if name_raw else ""
            value_tag = read_tag()
            if not value_tag:
                break
            value_type, value_size, _, value_small = value_tag
            value_offset = stream.tell()
            if name in {"srate", "sampling_rate", "fs"} and value_type in numeric_formats and value_size <= 8:
                raw_value = payload(value_tag)
                code, width = numeric_formats[value_type]
                if len(raw_value) >= width:
                    rate = float(struct.unpack(endian + code, raw_value[:width])[0])
            elif name in {"nbchan", "nChannels"} and value_type in numeric_formats and value_size <= 8:
                raw_value = payload(value_tag)
                code, width = numeric_formats[value_type]
                if len(raw_value) >= width:
                    channels = int(struct.unpack(endian + code, raw_value[:width])[0])
            elif name == "data" and value_type in numeric_formats and len(dims) >= 2 and not value_small:
                code, width = numeric_formats[value_type]
                data_matrix = {"offset": value_offset, "dims": dims, "code": code, "width": width, "type": value_type, "size": value_size}
                stream.seek(value_size + ((8 - value_size % 8) % 8), 1)
            else:
                payload(value_tag)
            stream.seek(matrix_end)

        if not data_matrix:
            return None
        dims = data_matrix["dims"]
        channel_count = dims[0]
        sample_count = dims[1]
        if channel_count < 1 or sample_count < 2 or data_matrix["size"] < channel_count * sample_count * data_matrix["width"]:
            return None
        if not rate or not math.isfinite(rate) or rate <= 0:
            # EEGLAB files often store a `times` vector in milliseconds. Use it
            # only when its duration and sample count are both available.
            return None
        step = max(1, math.ceil(sample_count / max_points))
        code, width = data_matrix["code"], data_matrix["width"]
        data_offset = data_matrix["offset"]
        points = []
        for start in range(0, sample_count, step):
            count = min(step, sample_count - start)
            byte_count = count * channel_count * width
            stream.seek(data_offset + start * channel_count * width)
            block = stream.read(byte_count)
            if len(block) < byte_count:
                break
            samples = []
            for sample_index in range(count):
                value = float(struct.unpack_from(endian + code, block, sample_index * channel_count * width)[0])
                if math.isfinite(value):
                    samples.append(value)
            if samples:
                mean = sum(samples) / len(samples)
                rms = math.sqrt(sum((value - mean) ** 2 for value in samples) / len(samples))
                points.append({"t": round((start + count / 2) / rate, 4), "v": round(rms, 6)})
            if len(points) >= max_points:
                break
        if len(points) < 2:
            return None
        raw_sample_count = min(sample_count, max(2, int(rate * 10)))
        raw_step = max(1, math.ceil(raw_sample_count / max_points))
        raw_byte_count = raw_sample_count * channel_count * width
        stream.seek(data_offset)
        raw_block = stream.read(raw_byte_count)
        raw_waveform = []
        for index in range(0, raw_sample_count, raw_step):
            offset = index * channel_count * width
            if offset + width > len(raw_block):
                break
            value = float(struct.unpack_from(endian + code, raw_block, offset)[0])
            if math.isfinite(value):
                raw_waveform.append({"t": round(index / rate, 4), "v": round(value, 6)})
        return {"channel": "Channel 1", "unit": "file units", "sampling_rate_hz": rate, "duration_seconds": round(sample_count / rate, 4), "window_seconds": round(step / rate, 4), "display_mode": "windowed_rms_envelope", "points": points, "channel_count": channels or channel_count, "waveform": {"duration_seconds": min(sample_count / rate, 10.0), "display_mode": "raw_waveform", "points": raw_waveform[:max_points]}}


def _nifti(path: Path, compressed: bool) -> dict:
    opener = gzip.open if compressed else open
    with opener(path, "rb") as stream:
        header = stream.read(352)
        if len(header) < 352:
            raise ValueError("The NIfTI image header is incomplete.")
        header_size_le = struct.unpack("<i", header[:4])[0]
        if header_size_le == 348:
            endian = "<"
        elif struct.unpack(">i", header[:4])[0] == 348:
            endian = ">"
        else:
            raise ValueError("The file is not a supported NIfTI-1 single-file image.")
        if header[344:348] != b"n+1\x00":
            raise ValueError("The NIfTI header does not identify a single-file image.")
        dimensions = struct.unpack(endian + "8h", header[40:56])
        dimensionality = dimensions[0]
        shape = dimensions[1:4]
        if dimensionality != 3 or any(item <= 0 for item in shape):
            raise ValueError("The T1-weighted NIfTI image must declare exactly three positive spatial dimensions.")
        pixdim = struct.unpack(endian + "8f", header[76:108])
        spacing = pixdim[1:4]
        if any(not math.isfinite(item) or item <= 0 for item in spacing):
            raise ValueError("The NIfTI voxel spacing metadata is missing or invalid.")
        datatype = struct.unpack(endian + "h", header[70:72])[0]
        bitpix = struct.unpack(endian + "h", header[72:74])[0]
        if NIFTI_BITS_PER_VOXEL.get(datatype) != bitpix:
            raise ValueError("The NIfTI voxel data type and bit depth do not agree.")
        offset = max(352, int(struct.unpack(endian + "f", header[108:112])[0]))
        expected_bytes = offset + math.prod(shape) * bitpix // 8
        qform = struct.unpack(endian + "h", header[252:254])[0]
        sform = struct.unpack(endian + "h", header[254:256])[0]
        if qform <= 0 and sform <= 0:
            raise ValueError("The NIfTI image does not provide qform or sform orientation metadata.")
        total = len(header)
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DECOMPRESSED_BYTES:
                raise ValueError("The decompressed image exceeds the configured structural-check limit.")
        if total < expected_bytes:
            raise ValueError("The NIfTI image data is truncated relative to its declared dimensions.")
        orientation = "qform" if qform > 0 else "sform"
        return {"format": "NIfTI-1", "dimensions": list(shape), "voxel_spacing_mm": list(spacing), "orientation_metadata": orientation, "data_type": datatype, "data_integrity": "passed", "structural_checks": "passed", "scientific_qc": "not_run", "processing": "not_configured"}


def nifti_intensity_preview(path: Path, max_side: int = 72, *, include_stack: bool = False) -> dict:
    """Create bounded grayscale central slices for participant viewing.

    This is a voxel-intensity visualization only. It does not orient, segment,
    normalize anatomically, or interpret the scan.
    """
    formats = {
        2: ("B", 1), 4: ("h", 2), 8: ("i", 4), 16: ("f", 4),
        64: ("d", 8), 256: ("b", 1), 512: ("H", 2), 768: ("I", 4),
        1024: ("q", 8), 1280: ("Q", 8),
    }
    compressed = path.name.lower().endswith(".gz")
    opener = gzip.open if compressed else open
    with opener(path, "rb") as stream:
        header = stream.read(352)
        little_size = struct.unpack("<i", header[:4])[0]
        endian = "<" if little_size == 348 else ">" if struct.unpack(">i", header[:4])[0] == 348 else None
        if not endian:
            raise ValueError("The NIfTI header could not be read for the image preview.")
        shape = struct.unpack(endian + "8h", header[40:56])[1:4]
        datatype = struct.unpack(endian + "h", header[70:72])[0]
        voxel_format = formats.get(datatype)
        if not voxel_format:
            return {"available": False, "reason": "This NIfTI intensity type is not supported for a grayscale preview."}
        code, width = voxel_format
        count = math.prod(shape)
        offset = max(352, int(struct.unpack(endian + "f", header[108:112])[0]))
        data_bytes = count * width
        # Keep processing bounded even when a highly compressed file is uploaded.
        if data_bytes > 128 * 1024 * 1024:
            return {"available": False, "reason": "The scan is larger than the preview processing limit; metadata was saved."}
        stream.seek(offset)
        raw = stream.read(data_bytes)
        if len(raw) < data_bytes:
            return {"available": False, "reason": "The voxel data ended before a complete preview could be created."}
        slope = struct.unpack(endian + "f", header[112:116])[0]
        intercept = struct.unpack(endian + "f", header[116:120])[0]
        slope = slope if math.isfinite(slope) and slope != 0 else 1.0
        intercept = intercept if math.isfinite(intercept) else 0.0
        nx, ny, nz = shape
        axis_lengths = {"axial": nz, "coronal": ny, "sagittal": nx}

        def sample_plane(plane: str, slice_index: int):
            dims = {"axial": (nx, ny), "coronal": (nx, nz), "sagittal": (ny, nz)}[plane]
            out_w = min(max_side, dims[0])
            out_h = min(max_side, dims[1])
            coords = []
            for row in range(out_h):
                for col in range(out_w):
                    a = min(dims[0] - 1, int((col + 0.5) * dims[0] / out_w))
                    b = dims[1] - 1 - min(dims[1] - 1, int((row + 0.5) * dims[1] / out_h))
                    if plane == "axial": x, y, z = a, b, slice_index
                    elif plane == "coronal": x, y, z = a, slice_index, b
                    else: x, y, z = slice_index, a, b
                    coords.append((x + nx * (y + ny * z)) * width)
            values = [struct.unpack_from(endian + code, raw, pos)[0] * slope + intercept for pos in coords]
            finite = sorted(value for value in values if math.isfinite(value))
            if not finite:
                return {"width": out_w, "height": out_h, "pixels": [], "slice_index": slice_index}
            low = finite[int((len(finite) - 1) * 0.02)]
            high = finite[int((len(finite) - 1) * 0.98)]
            span = high - low or 1.0
            pixels = [round(max(0, min(255, (value - low) * 255 / span))) if math.isfinite(value) else 0 for value in values]
            return {"width": out_w, "height": out_h, "pixels": pixels, "slice_index": slice_index}

        centers = {plane: sample_plane(plane, size // 2) for plane, size in axis_lengths.items()}
        result = {
            "available": True,
            "display_note": "Grayscale is scaled independently to each slice’s 2nd–98th percentile. Planes are in voxel coordinates.",
            "windowing": "2nd–98th percentile, independently for each view",
            "views": centers,
        }
        if include_stack:
            result["slice_stacks"] = {
                plane: [centers[plane] if index == size // 2 else sample_plane(plane, index)
                        for index in sorted({size * portion // 6 for portion in range(1, 6)})]
                for plane, size in axis_lengths.items()
            }
        return result



def _matlab_container(path: Path, filename: str) -> dict:
    """Check MATLAB container signature only; this is not signal decoding or QC."""
    with path.open("rb") as stream:
        header = stream.read(128)
    if len(header) < 128:
        raise ValueError("The MATLAB EEG file is too short to contain a valid header.")
    if header.startswith(b"\x89HDF\r\n\x1a\n"):
        version = "MATLAB v7.3/HDF5"
    elif b"MATLAB 5.0 MAT-file" in header[:64]:
        version = "MATLAB v5-v7.2"
    else:
        raise ValueError("The file does not have a supported MATLAB .set/.mat header.")
    return {"format": "EEGLAB .set" if filename.lower().endswith(".set") else "MATLAB .mat", "matlab_version": version, "structural_checks": "header_only", "signal_data_decoded": False, "scientific_qc": "not_run", "processing": "not_configured"}


def validate_research_file(modality: str, path: Path, filename: str) -> dict:
    lower = filename.lower()
    if modality == "eeg" and lower.endswith((".edf", ".bdf")):
        return _edf(path, lower.endswith(".bdf"))
    if modality == "eeg" and lower.endswith((".set", ".mat")):
        return _matlab_container(path, lower)
    if modality == "mri" and lower.endswith((".nii", ".nii.gz")):
        return _nifti(path, lower.endswith(".nii.gz"))
    accepted = "EDF, SET, or MAT" if modality == "eeg" else "NIfTI-1 (.nii or .nii.gz)"
    raise ValueError(f"This workflow can structurally check {accepted} files. This file format is not supported by its current validator.")
