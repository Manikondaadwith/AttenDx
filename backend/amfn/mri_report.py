"""Build compact MRI display volumes without changing the inference arrays."""
import json

import nibabel as nib
import numpy as np


def display_grid(image, *, native):
    canonical = nib.as_closest_canonical(image)
    strides = np.maximum(1, np.ceil(np.asarray(canonical.shape) / 150)).astype(int) if native else np.ones(3, dtype=int)
    affine = canonical.affine @ np.diag([*strides, 1])
    spec = {
        "shape": [int(n) for n in (np.asarray(canonical.shape) + strides - 1) // strides],
        "spacing": nib.affines.voxel_sizes(affine).tolist(),
        "affine": affine.tolist(),
        "source_shape": list(image.shape),
        "source_affine": image.affine.tolist(),
        "sampling_stride": strides.tolist(),
        "axis_codes": list(nib.aff2axcodes(affine)),
        "orientation": "Oblique RAS-oriented voxel axes" if np.max(nib.affines.obliquity(affine)) > .01 else "RAS+",
        "space": "Native T1" if native else "Standardized gray matter",
    }
    return canonical, tuple(slice(None, None, int(step)) for step in strides), spec


def volume_artifact(source, destination, mode):
    canonical, sampling, spec = display_grid(nib.load(str(source)), native=mode == "original")
    data = np.asarray(canonical.dataobj[sampling], dtype=np.float32)
    valid = np.isfinite(data) & (data > 0)
    if not valid.any():
        raise ValueError("Empty MRI display volume")
    low, high = np.percentile(data[valid], [1, 99.5])
    data = np.clip((np.where(valid, data, low) - low) * (255 / max(high - low, 1e-12)), 0, 255)
    (destination / f"{mode}.bin").write_bytes(data.astype(np.uint8).tobytes(order="C"))
    return spec


def tissue_artifact(paths, destination, original):
    """Retain the winning tissue class for inspection, independently of volume estimates."""
    best = np.zeros(original["shape"], dtype=np.float32)
    labels = np.zeros(original["shape"], dtype=np.uint8)
    for code, source in enumerate(paths, start=1):
        canonical, sampling, spec = display_grid(nib.load(str(source)), native=True)
        if spec["shape"] != original["shape"] or not np.allclose(spec["affine"], original["affine"], atol=1e-4, rtol=0):
            raise ValueError("Tissue and native MRI display grids are misaligned")
        probabilities = canonical.dataobj[sampling]
        if not np.isfinite(probabilities).all() or probabilities.min() < -1e-5 or probabilities.max() > 1.00001:
            raise ValueError("Invalid native tissue probabilities")
        wins = probabilities > best
        labels[wins] = code
        best[wins] = probabilities[wins]
    if not labels.any():
        raise ValueError("Empty tissue segmentation")
    (destination / "tissue.bin").write_bytes(labels.tobytes(order="C"))
    return {**original, "space": "Native tissue segmentation"}


def save_influence(source, destination, spec, overlay):
    image = nib.load(str(source))
    transform = np.linalg.solve(np.asarray(spec["affine"]), image.affine)
    points = np.asarray(overlay, dtype=float).reshape(-1, 4)
    if not len(points):
        return
    mapped = nib.affines.apply_affine(transform, points[:, :3])
    indices = np.rint(mapped).astype(int)
    if (not np.isfinite(points).all() or not np.allclose(mapped, indices, atol=1e-5, rtol=0)
            or np.any(indices < 0) or np.any(indices >= np.asarray(spec["shape"]))):
        raise ValueError("MRI effects do not align with the display grid")
    if not np.allclose(nib.affines.apply_affine(spec["affine"], indices),
                       nib.affines.apply_affine(image.affine, points[:, :3]), atol=1e-4, rtol=0):
        raise ValueError("MRI effect world locations changed")
    rows = [[*index.tolist(), float(value)] for index, value in zip(indices, points[:, 3]) if value]
    if rows:
        (destination / "influence.json").write_text(json.dumps(rows))
        spec["influence"] = True
