"""Standalone, printable report attachment. Images are embedded, with no external dependencies."""
from base64 import b64encode
from html import escape
import struct
import zlib


def _image(slice_data):
    width = slice_data["width"]
    height = slice_data["height"]
    pixels = slice_data["pixels"]
    scanlines = b"".join(b"\0" + bytes(pixels[row*width:(row+1)*width]) for row in range(height))

    def chunk(name, data):
        body = name + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(scanlines)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + b64encode(png).decode("ascii")


def _task_html(task):
    rows = []
    fields = (("Accuracy", "accuracy", 100, "%"), ("Median correct reaction time", "median_correct_rt_ms", 1, " ms"),
              ("Scored trials", "scored_trial_count", 1, ""), ("Omissions", "omission_count", 1, ""),
              ("Matching flankers", "congruent_accuracy", 100, "%"), ("Conflicting flankers", "incongruent_accuracy", 100, "%"),
              ("Flanker reaction time difference", "congruency_rt_cost_ms", 1, " ms"),
              ("Accuracy after rule change", "switch_accuracy", 100, "%"), ("Repeated rule accuracy", "repeat_accuracy", 100, "%"),
              ("Rule change reaction time difference", "switch_cost_ms", 1, " ms"),
              ("Perseverative responses", "perseverative_error_count", 1, ""))
    for label, key, scale, unit in fields:
        if key not in task:
            continue
        value = task[key]
        text = f"{value * scale:.0f}{unit}" if isinstance(value, (int, float)) else "Unavailable"
        rows.append(f"<tr><th>{label}</th><td>{text}</td></tr>")
    return f"<h3>{escape(task['name'])}</h3><table><tbody>{''.join(rows)}</tbody></table>"


def render_report(report, created_at):
    visual = report["illustrations"]
    timeline = visual["timeline"]
    points = " ".join(f"{12+p['seconds']*576/timeline[-1]['seconds']:.1f},{108-p['probability']*96:.1f}" for p in timeline)
    sites = []
    for e in visual["electrodes"]:
        x, y, v = 10+e["x"]*140, 10+e["y"]*140, e["intensity"]
        sites.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="rgb({int(45+175*v)}, {int(155-40*v)}, {int(155-84*v)})"/>'
                     f'<text x="{x:.1f}" y="{y+2.3:.1f}" text-anchor="middle" font-size="6" fill="white">{escape(e["label"])}</text>')
    slices = "".join(f'<figure><img src="{_image(s)}" alt="Illustrative {escape(plane)} slice"><figcaption>{escape(plane.title())}</figcaption></figure>'
                     for plane,s in visual["slices"].items())
    tasks = "".join(_task_html(t) for t in report["behavioral"]["tasks"])
    inputs = "".join(f"<tr><th>{mod.upper()}</th><td>{escape(report[mod]['filename'])}</td><td>{report[mod]['size_bytes']:,} bytes</td></tr>"
                     for mod in ("eeg","mri"))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AttenDx session report</title><style>
*{{box-sizing:border-box}}body{{font:16px/1.5 system-ui,sans-serif;margin:auto;padding:32px;max-width:820px;color:#183d40;background:white}}
header{{border-bottom:3px solid #126e67}}p,time,figcaption{{color:#486265}}h1,h2,h3{{line-height:1.18}}
section{{padding:14px 0;border-bottom:1px solid #d8e5e2}}figure{{display:inline-block;margin:0 8px 8px 0}}
img{{width:130px;border-radius:8px}}svg{{max-width:100%;height:auto}}table{{width:100%;border-collapse:collapse}}th,td{{padding:6px;text-align:left;border-bottom:1px solid #e8edeb;overflow-wrap:anywhere}}
@media print{{body{{padding:0}}figure,table,svg{{break-inside:avoid}}}}</style></head><body>
<header><strong>AttenDx</strong><h1>Session report</h1><p>{escape(report['participant_id'])} · {escape(report['session_id'])}<br><time>{escape(created_at)}</time></p></header>
<section><h2>Assessment inputs</h2><table>{inputs}</table><p>{escape(report['interpretation'])}</p></section>
<section><h2>Illustrative model timeline</h2><svg width="600" height="120" viewBox="0 0 600 120" role="img" aria-label="Reference probability over 120 seconds"><path d="M12 12V108H588" stroke="#abc6c2" fill="none"/>
<polyline points="{points}" fill="none" stroke="#197970" stroke-width="3"/></svg><p>0–120 seconds · Synthetic probability scale 0–1</p>
<h3>Illustrative electrode activity</h3><svg width="185" height="185" viewBox="0 0 160 160" role="img" aria-label="Reference electrode map">
<circle cx="80" cy="80" r="76" stroke="#a7c5c2" fill="#eef6f4"/>{''.join(sites)}</svg></section>
<section><h2>Illustrative MRI views</h2>{slices}</section><section><h2>Recorded task results</h2>{tasks}</section>
<p>{escape(report['adhd_interpretation'])}</p></body></html>"""
