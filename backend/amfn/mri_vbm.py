# New single-image adapter, based on original load_s8 and pilot. Not yet parity-tested.
import numpy as np
import nibabel as nib

def extract_s8_vector(path, reference_affine):
    img=nib.load(str(path))
    if (img.shape != (113, 137, 113)
            or not np.allclose(img.affine, reference_affine, atol=1e-4, rtol=0)
            or not np.allclose(img.header.get_zooms(), (1.5, 1.5, 1.5), atol=1e-4, rtol=0)):
        raise ValueError('MRI geometry mismatch')
    a=img.get_fdata(dtype=np.float32,caching='unchanged')
    if not np.isfinite(a).all() or a.min() < -1e-5 or a.sum() <= 0:
        raise ValueError('Invalid VBM tissue map')
    v=np.maximum(a[::2,::2,::2],0).ravel()
    assert v.shape==(224181,)
    return v

def metadata_vector(age, sex, site_acquisition, tiv):
    age=float(age); tiv=float(tiv); sex=str(sex).upper()
    if sex not in ('MALE','FEMALE','M','F') or site_acquisition not in ('HBNsiteCBIC|VNavNorm','HBNsiteRU|HCP') or not np.isfinite([age,tiv]).all() or age <= 0 or tiv <= 0:
        raise ValueError('Unsupported or missing MRI metadata')
    return np.array([age,age*age,float(sex in ('MALE','M')),float(site_acquisition=='HBNsiteCBIC|VNavNorm'),float(site_acquisition=='HBNsiteRU|HCP'),np.log(tiv)])


# Recovered from the archived ATLAS_ON_MAP_GRID.nii.gz, which was aligned to
# the original training-map grid. This does not establish registration QC.
REFERENCE_AFFINE = np.array([
    [-1.5, 0, 0, 84],
    [0, 1.5, 0, -120],
    [0, 0, 1.5, -72],
    [0, 0, 0, 1],
])
DEEPMRIPREP_VERSION = "0.3.0"


def preprocess_t1(source, output, device, *, include_map=False, include_tissue=False):
    from csv import DictReader
    from nibabel.filebasedimages import ImageFileError
    from importlib.metadata import version

    import torch
    from deepmriprep import run_preprocess

    if version("deepmriprep") != DEEPMRIPREP_VERSION:
        raise RuntimeError("DeepMRIPrep version mismatch")
    if device not in {"cpu", "cuda"}:
        raise RuntimeError("Set ATTENDX_MRI_DEVICE to cpu or cuda")
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    output.mkdir()
    outputs = ["s8mwp1", "tiv", "affine_loss", "warp_mse"]
    if include_tissue:
        outputs += ["p1", "p2", "p3", "gmv", "wmv", "csfv"]
    run_preprocess(
        [str(source)], output_dir=str(output),
        outputs=outputs,
        dir_format="flat", no_gpu=device == "cpu", skip_broken=False,
    )
    maps = [p for p in output.rglob("s8mwp1*") if p.name.endswith((".nii", ".nii.gz"))]
    reports = list(output.rglob("deepmriprep_outputs.csv"))
    if len(maps) != 1 or len(reports) != 1:
        raise ValueError("Expected one s8mwp1 map and one DeepMRIPrep QC summary")
    with reports[0].open(newline="") as stream:
        rows = list(DictReader(stream))
    if len(rows) != 1:
        raise ValueError("Expected a single DeepMRIPrep QC row")
    tiv, affine_loss, warp_mse = (float(rows[0][name + "_value"]) for name in ("tiv", "affine_loss", "warp_mse"))
    if not np.isfinite([tiv, affine_loss, warp_mse]).all() or not 300 < tiv < 3000:
        raise ValueError("Invalid MRI tissue volume or registration measurements")
    result = extract_s8_vector(maps[0], REFERENCE_AFFINE), {
        "tiv_cm3": tiv, "affine_loss": affine_loss, "warp_mse": warp_mse,
        "device": device, "visual_registration_review": "not_performed",
    }
    if include_tissue:
        try:
            composition = tissue_volumes(rows[0], tiv, nib.load(str(source)))
        except (KeyError, ValueError, TypeError, OSError, ImageFileError):
            composition = None
        paths = tuple(output / f"{tissue}{source.name.split('.')[0]}.nii.gz"
                      for tissue in ("p1", "p2", "p3"))
        return *result, maps[0], paths, composition
    return (*result, maps[0]) if include_map else result


def tissue_volumes(row, tiv, native):
    values = [float(row[name + "_value"]) for name in ("gmv", "wmv", "csfv")]
    if not np.isfinite([tiv, *values]).all() or tiv <= 0 or min(values) < 0 or not np.isclose(sum(values), tiv, atol=0.01, rtol=0):
        raise ValueError("Inconsistent native-space tissue volumes")
    if native.header.get_xyzt_units()[0] != "mm":
        raise ValueError("Native tissue volume requires confirmed millimeter coordinates")
    # The upstream scalar uses the product of zooms. Correct the report's
    # physical volumes for a sheared native grid, leaving model TIV unchanged.
    upstream_voxel_mm3 = np.prod(native.header.get_zooms()[:3])
    voxel_mm3 = abs(np.linalg.det(native.affine[:3, :3]))
    if not np.isfinite([upstream_voxel_mm3, voxel_mm3]).all() or min(upstream_voxel_mm3, voxel_mm3) <= 0:
        raise ValueError("Invalid native voxel geometry")
    scale = float(voxel_mm3 / upstream_voxel_mm3)
    return {
        "tiv_cm3": tiv * scale,
        "volumes_cm3": dict(zip(("gm", "wm", "csf"), (value * scale for value in values))),
        "provenance": "DeepMRIPrep 0.3.0 native tissue probability sums",
    }
