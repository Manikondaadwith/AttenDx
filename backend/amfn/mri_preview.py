"""Prepare a loopback-only development fixture from installed reference templates."""
import base64
import json
import os
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import nibabel as nib
import numpy as np

from .mri_assets import blob_matches
from .mri_report import volume_artifact
from report_mri import structural_summary


def main():
    package = find_spec("deepmriprep")
    if package is None:
        raise SystemExit("DeepMRIPrep templates are not installed")
    data = Path(package.origin).parent / "data"
    pins = json.loads(Path(__file__).with_name("deepmriprep-assets.json").read_text())["files"]
    names = ("templates/Template_05mm_bet.nii.gz", "templates/Template_4_GS.nii.gz")
    for name in names:
        size, digest = pins[name]
        if not blob_matches(data / name, size, digest):
            raise ValueError("Installed reference template does not match the pinned asset")

    with TemporaryDirectory() as temp:
        folder = Path(temp)
        spec = volume_artifact(data / names[0], folder, "original")
        anatomy = (folder / "original.bin").read_bytes()
        template = nib.as_closest_canonical(nib.load(data / names[1]))
        if list(template.shape[:3]) != spec["shape"] or not np.allclose(template.affine, spec["affine"]):
            raise ValueError("Development reference template grids do not match")
        tissues = template.get_fdata(dtype=np.float32, caching="unchanged")
        foreground = (np.frombuffer(anatomy, dtype=np.uint8).reshape(spec["shape"]) > 0) & (tissues.max(axis=3) >= .15)
        labels = np.where(foreground, tissues.argmax(axis=3) + 1, 0).astype(np.uint8)
        scales = nib.affines.voxel_sizes(template.affine)
        amounts = (tissues[foreground].sum(axis=0, dtype=np.float64) * scales.prod() / 1000).tolist()

    # These positions are for UI interaction only. The overlays contain
    # illustrative values drawn at discrete voxels on the shared template grid.
    anchors = [(38, 93, 58, .048), (72, 71, 58, -.029), (38, 69, 73, .021), (56, 43, 58, -.014)]
    points = {tuple(point[:3]): point[3] for point in anchors}
    for x, y, z, value in anchors:
        for dx in range(-5, 6):
            for dy in range(-6, 7):
                for dz in range(-5, 6):
                    distance = (dx / 5)**2 + (dy / 6)**2 + (dz / 5)**2
                    index = (x + dx, y + dy, z + dz)
                    if distance < 1 and (dx == 0 or dy == 0 or dz == 0) and labels[index]:
                        points.setdefault(index, value * .27 * (1 - distance))
    overlay = [[*index, value] for index, value in points.items()]
    payload = {"spec": spec, "anatomy": base64.b64encode(anatomy).decode(),
               "tissue": base64.b64encode(labels.tobytes()).decode(), "effects": overlay,
               "summary": structural_summary(overlay, spec),
               "composition": {"tiv_cm3": sum(amounts), "volumes_cm3": dict(zip(("gm", "wm", "csf"), amounts)),
                               "provenance": "Template tissue probabilities for development preview"}}
    state = Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "attendx"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = state / "mri-development-preview.json"
    path.write_text(json.dumps(payload, separators=(",", ":")))
    path.chmod(0o600)
    print("Prepared local MRI development fixture.")


if __name__ == "__main__":
    main()
