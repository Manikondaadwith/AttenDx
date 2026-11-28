"""Private MRI slices and EEG summaries for completed reports only."""
import base64
import io
import json
import mmap
import math
import os
import re
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException, Query, Response
from PIL import Image

from auth import db
from participants import current_user
from report_eeg import eeg_payload
from report_mri import effect_location, structural_summary

router = APIRouter()
PLANES = {"axial":2,"coronal":1,"sagittal":0}
TISSUE_COLORS = ((0, 0, 0, 0), (66, 127, 104, 255), (174, 213, 178, 255), (223, 198, 156, 255))
OPPOSITE = dict(zip("LRAPSI", "RLPAIS"))


def slice_directions(spec, axis):
    h, v = [(1, 2), (0, 2), (0, 1)][axis]
    # Legacy display files were also saved in closest-canonical RAS order.
    codes = spec.get("axis_codes", ("R", "A", "S"))
    return [OPPOSITE[codes[h]], codes[h], codes[v], OPPOSITE[codes[v]]]


def influence_points(directory, spec):
    if not spec.get("influence"):
        return []
    try:
        points = json.loads((directory / "influence.json").read_text())
    except FileNotFoundError:
        return []
    return [point for point in points if len(point) == 4 and math.isfinite(point[3]) and point[3]
            and all(type(n) is int and 0 <= n < dim for n, dim in zip(point[:3], spec["shape"]))]




def artifact_folder(conn, row, report):
    spec = report.get("_visuals", {})
    folder = spec.get("folder","")
    if not re.fullmatch(r"report-[a-f0-9]{32}",folder):
        return None
    asset=conn.execute("SELECT storage_path FROM uploaded_assets WHERE asset_id=? AND session_id=? AND owner_user_id=? AND modality='mri'",
                       (spec.get("asset_id"),row["session_id"],row["owner_user_id"])).fetchone()
    if asset:
        root=Path(os.getenv("ATTENDX_UPLOAD_DIR",str(Path(__file__).with_name("uploads")))).resolve()
        path=((root/asset["storage_path"]).parent/folder).resolve()
        if path.is_relative_to(root) and path.is_dir():
            return path
    return None


def slice_image(directory, spec, mode, plane, index, *, points=None, tissue=0):
    dims = spec["shape"]
    axis = PLANES[plane]
    h, v = [(1, 2), (0, 2), (0, 1)][axis]
    width, height = dims[h], dims[v]
    stride = [dims[1]*dims[2],dims[2],1]
    with (directory / (mode + ".bin")).open("rb") as stream:
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as raw:
            if len(raw) != math.prod(dims):
                raise ValueError("Invalid display volume")
            offsets = (index*stride[axis] + y*stride[v] + x*stride[h]
                       for y in range(height-1,-1,-1) for x in range(width))
            pixels = bytes(raw[offset] for offset in offsets)
    if mode == "tissue":
        return Image.frombytes("RGBA", (width, height), b"".join(
            bytes(TISSUE_COLORS[p] if not tissue or p == tissue else TISSUE_COLORS[0]) for p in pixels
        )), None
    image = Image.frombytes("L", (width, height), pixels)
    overlay = None
    if mode == "gray":
        pixels = influence_points(directory, spec) if points is None else points
        maximum = max((abs(p[3]) for p in pixels), default=0)
        if maximum:
            overlay = Image.new("RGBA", (width, height))
            for point in pixels:
                if point[axis] == index:
                    value = point[3]
                    color = (231, 154, 97) if value > 0 else (118, 210, 180)
                    overlay.putpixel((point[h], height-1-point[v]), (*color, round(255*(abs(value)/maximum)**.55)))
    return image, overlay


def mri_slice_payload(directory, spec, mode, plane, index, *, tissue=0):
    axis = PLANES[plane]
    points = influence_points(directory, spec) if mode == "gray" else []
    image, overlay = slice_image(directory, spec, mode, plane, index, points=points, tissue=tissue)
    h, v = [i for i in range(3) if i != axis]
    return {"image": png(image), "overlay": png(overlay) if overlay else None,
            "aspect": image.width * spec["spacing"][h] / (image.height * spec["spacing"][v]),
            "directions": slice_directions(spec, axis),
            "effects": [effect_location(point, spec) for point in points if point[axis] == index],
            "index": index}


def png(image):
    output=io.BytesIO()
    image.save(output,format="PNG")
    return base64.b64encode(output.getvalue()).decode()


@router.get("/api/reports/{report_id}/visuals")
def visuals(report_id: str, kind: str, response: Response, condition: str = "EC", electrode: str = "",
            mode: str = "original", plane: str = "axial", index: int = Query(0,ge=0), tissue: int = Query(0, ge=0, le=3),
            authorization: str | None = Header(default=None)):
    owner=current_user(authorization)["user_id"]
    response.headers["Cache-Control"] = "private, no-store"
    with closing(db()) as conn:
        row=conn.execute("""SELECT r.* FROM classification_reports r JOIN analysis_runs a ON a.run_id=r.run_id
            WHERE r.report_id=? AND r.owner_user_id=? AND a.status='completed'""",(report_id,owner)).fetchone()
        if not row:
            raise HTTPException(404,"Report not found")
        report=json.loads(row["report_json"])
        directory=artifact_folder(conn,row,report)
    if not directory:
        raise HTTPException(404,"Visual data unavailable")
    try:
        if kind in ("eeg","spectrum"):
            data=json.loads((directory/"eeg.json").read_text())
            if kind=="spectrum":
                values=data["conditions"].get(condition,{}).get(electrode)
                if values is not None:
                    return {**values,"frequencies":data["frequencies"]}
            else:
                return eeg_payload(data)
        if kind == "mri-summary":
            spec = report.get("visualizations", {}).get("mri", {}).get("gray")
            if spec:
                return structural_summary(influence_points(directory, spec), spec)
        if kind == "mri" and mode in ("original", "gray", "tissue") and plane in PLANES:
            spec = report["visualizations"]["mri"].get(mode)
            if spec and index < spec["shape"][PLANES[plane]]:
                return mri_slice_payload(directory, spec, mode, plane, index, tissue=tissue)
    except (ValueError, KeyError, OSError, TypeError, IndexError):
        pass
    raise HTTPException(404,"Requested measurement unavailable")
