"""Read-only presentation of saved AttenDx assessments. No scientific processing."""
from datetime import date, datetime, timezone
from functools import lru_cache
from io import BytesIO
import json
import math
import re
from pathlib import Path
from statistics import median, stdev
from xml.sax.saxutils import escape

import reportlab
from PIL import Image
from reportlab.graphics.shapes import Drawing, Line, PolyLine, String
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT_DIR = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Report Regular", str(FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("Report Bold", str(FONT_DIR / "VeraBd.ttf")))

ORANGE = HexColor("#bf5b24")
DARK = HexColor("#273632")
MUTED = HexColor("#687671")
TEAL = HexColor("#206963")
PALE = HexColor("#eaf5f2")
LINE = HexColor("#d8e4e1")
WARM = HexColor("#fbf2e9")
WHITE = HexColor("#ffffff")
WIDTH = 503
MISSING = {"", "none", "null", "nan", "n/a", "not available", "unavailable", "missing",
           "not measured", "not recorded", "not recorded in source", "-", "—"}
TASKS = {
    "focus": "Focus and Interference Control",
    "flexibility": "Cognitive Flexibility",
}
NOTES = {
    "original": "Imported cognitive summary measurements were used. Additional trial-level measurements for the standardized scores were not supplied.",
    "estimated": "Imported cognitive records were used. Estimated score inputs are experimental and are not original standardized scores.",
    "browser": "Browser assessments were used. Browser estimates are experimental and are not standardized imported scores.",
    "attested": "Cognitive measurements were supplied by the account owner. Original-source verification is unavailable.",
    "historical": "Cognitive records were matched to the participant. The assessment date, age at acquisition and same-visit association were not verified.",
}
TASK_FIELDS = (
    ("Accuracy", "accuracy", 1, 100, "%"),
    ("Median correct reaction time", "median_correct_rt_ms", 0, 1, " ms"),
    ("Scored trials", "scored_trial_count", 0, 1, ""),
    ("Omissions", "omission_count", 0, 1, ""),
    ("Matching flankers", "congruent_accuracy", 1, 100, "%"),
    ("Conflicting flankers", "incongruent_accuracy", 1, 100, "%"),
    ("Interference time difference", "congruency_rt_cost_ms", 0, 1, " ms"),
    ("Accuracy after rule change", "switch_accuracy", 1, 100, "%"),
    ("Repeated rule accuracy", "repeat_accuracy", 1, 100, "%"),
    ("Rule change reaction time difference", "switch_cost_ms", 0, 1, " ms"),
    ("Perseverative responses", "perseverative_error_count", 0, 1, ""),
)


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _numeric(value, digits=1, factor=1, suffix=""):
    return f"{value * factor:.{digits}f}{suffix}" if _number(value) else None


def _present(value):
    if _number(value):
        return str(value)
    if isinstance(value, str) and value.strip().casefold() not in MISSING:
        return value.strip()
    return None


def _present_rows(rows):
    return [(label, text) for label, value in rows if (text := _present(value)) is not None]


def _task_title(task):
    raw = str(task.get("name", "")).strip()
    hint = " ".join((raw, str(task.get("id", "")), str(task.get("task", "")))).casefold()
    if "flanker" in hint or "interference" in hint:
        return TASKS["focus"]
    if "sort" in hint or "flexibility" in hint:
        return TASKS["flexibility"]
    if "saat" in hint or "attention" in hint:
        return "Attention Task"
    return raw or "Task measurements"


def _task_rows(task):
    return _present_rows((label, _numeric(task.get(key), digits, factor, suffix))
                         for label, key, digits, factor, suffix in TASK_FIELDS)


def _time_unit(value):
    units = {"ms": "ms", "browser ms": "ms", "milliseconds": "ms",
             "s": "s", "sec": "s", "second": "s", "seconds": "s"}
    key = value.strip().casefold() if isinstance(value, str) else ""
    return units.get(key)


def _paired_rows(fields, left, right):
    rows = []
    for label, get in fields:
        a, b = get(left), get(right)
        if a is not None or b is not None:
            rows.append((label, a if a is not None else "—", b if b is not None else "—"))
    return rows


def _model_attention(cognition):
    attention = _mapping(cognition.get("attention"))
    unit = _time_unit(cognition.get("time_unit"))
    fields = [
        ("Target Detection Rate", lambda item: _numeric(item.get("hit_rate"), 1, 100, "%")),
        ("False Alarm Rate", lambda item: _numeric(item.get("false_alarm_rate"), 1, 100, "%")),
        ("Median Hit Reaction Time", lambda item: _numeric(item.get("median_reaction_time"), 1, suffix=f" {unit}" if unit else "")),
        ("Recorded Trials", lambda item: _numeric(item.get("trials"), 0)),
    ]
    left, right = (_mapping(attention.get(k)) for k in ("sustained", "impulsive"))
    note = ("Reaction time is shown in source units; the unit was not verified."
            if not unit and any(_number(item.get("median_reaction_time")) for item in (left, right)) else None)
    return _paired_rows(fields, left, right), note


def _standalone_attention(behavior):
    saat = _mapping(behavior.get("saat"))
    conditions = _mapping(saat.get("conditions"))
    left, right = (_mapping(conditions.get(k)) for k in ("sustained_attention", "inhibitory_control"))

    def counts(item):
        hits, targets = _numeric(item.get("hits"), 0), _numeric(item.get("targets"), 0)
        return f"{hits} / {targets}" if hits is not None and targets is not None else hits

    fields = [
        ("Target Detection Rate", lambda item: _numeric(item.get("hitRate"), 1, 100, "%")),
        ("Hits / Targets", counts),
        ("Misses", lambda item: _numeric(item.get("omissions"), 0)),
        ("False Alarms", lambda item: _numeric(item.get("falseAlarms"), 0)),
        ("Correct Rejections", lambda item: _numeric(item.get("correctRejections"), 0)),
        ("Median Hit Reaction Time", lambda item: _numeric(item.get("medianReactionTimeMs"), 0, suffix=" ms")),
        ("Hit-Time Standard Deviation", lambda item: _numeric(item.get("reactionTimeStandardDeviationMs"), 0, suffix=" ms")),
        ("Sensitivity (d-prime)", lambda item: _numeric(_mapping(item.get("signalDetection")).get("dPrime"), 2)),
    ]
    return _paired_rows(fields, left, right)



def _browser_attention(behavior):
    conditions = _mapping(_mapping(behavior.get("saat")).get("conditions"))

    def adapt(value):
        item = _mapping(value)
        return {"hit_rate": item.get("hitRate"), "hits": item.get("hits"), "targets": item.get("targets"),
                "misses": item.get("omissions"), "false_alarms": item.get("falseAlarms"),
                "false_alarm_rate": item.get("falseAlarmRate"), "correct_rejections": item.get("correctRejections"),
                "median_rt": item.get("medianReactionTimeMs"), "rt_sd": item.get("reactionTimeStandardDeviationMs"),
                "d_prime": _mapping(item.get("signalDetection")).get("dPrime"), "trials": item.get("validTrials")}

    return [adapt(conditions.get(key)) for key in ("sustained_attention", "inhibitory_control")]


def _imported_attention(record):
    def adapt(trials):
        if not isinstance(trials, list) or not trials:
            return {}
        outcomes = [trial.get("outcome") for trial in trials]
        hits, misses, false_alarms, correct_rejections = (
            outcomes.count(name) for name in ("hit", "miss", "false alarm", "correct rejection"))
        targets, non_targets = hits + misses, false_alarms + correct_rejections
        # Same positive hit times used by the existing saved-report summary.
        # These descriptive counts/variability are not fed back into the model.
        times = [trial["rt"] for trial in trials if trial.get("outcome") == "hit"
                 and _number(trial.get("rt")) and trial["rt"] > 0]
        return {"hit_rate": hits / targets if targets else None, "hits": hits, "targets": targets,
                "misses": misses, "false_alarms": false_alarms, "correct_rejections": correct_rejections,
                "false_alarm_rate": false_alarms / non_targets if non_targets else None,
                "median_rt": median(times) if times else None,
                "rt_sd": stdev(times) if len(times) > 1 else None, "trials": len(trials)}

    return [adapt(record.get(key)) for key in ("sustained", "impulsive")]


def _cognitive_attention_rows(groups, unit):
    def counts(item):
        hits, targets = _numeric(item.get("hits"), 0), _numeric(item.get("targets"), 0)
        if hits is not None and targets is not None:
            return f"{hits} / {targets}"
        return None

    def timing(item, key):
        return _numeric(item.get(key), 0 if unit == "ms" else 1, suffix=f" {unit}" if unit else "")

    fields = [
        ("Target Detection Rate", lambda item: _numeric(item.get("hit_rate"), 1, 100, "%")),
        ("Hits / Targets", counts),
        ("Missed Targets", lambda item: _numeric(item.get("misses"), 0)),
        ("False Alarms", lambda item: _numeric(item.get("false_alarms"), 0)),
        ("False Alarm Rate", lambda item: _numeric(item.get("false_alarm_rate"), 1, 100, "%")),
        ("Correct Rejections", lambda item: _numeric(item.get("correct_rejections"), 0)),
        ("Median Hit Reaction Time", lambda item: timing(item, "median_rt")),
        ("Reaction-Time Variability (SD)", lambda item: timing(item, "rt_sd")),
        ("Sensitivity (d-prime)", lambda item: _numeric(item.get("d_prime"), 2)),
        ("Recorded Trials", lambda item: _numeric(item.get("trials"), 0)),
    ]
    note = ("Imported reaction times are shown in source units; the unit was not verified."
            if not unit and any(_number(item.get(key)) for item in groups for key in ("median_rt", "rt_sd")) else None)
    return _paired_rows(fields, *groups), note


def _recorded_date(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        if len(value) == 10:
            return date.fromisoformat(value).isoformat()
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is not None:
            parsed = parsed.astimezone(timezone.utc)
        return parsed.date().isoformat()
    except ValueError:
        return None


def _cognitive_story(report, created_at, report_id, style):
    heading, table, note = (style[key] for key in ("heading", "table", "note"))
    presentation = _mapping(report.get("cognitive_presentation"))
    behavior = _mapping(report.get("behavioral"))
    record = _mapping(presentation.get("verified_import"))
    age = presentation.get("age")
    sex = presentation.get("sex_male")
    # New AttenDx accounts use PT-prefixed pseudonyms. Do not print the names
    # or raw dataset identifiers that may exist on older research records.
    participant_id = _present(presentation.get("participant_id"))
    if not participant_id or not re.fullmatch(r"PT-[A-Za-z0-9]{1,32}", participant_id):
        participant_id = None
    assessment_id = report.get("session_id")
    info = _present_rows((
        ("Participant", participant_id), ("Assessment ID", assessment_id),
        ("Report ID", report_id if report_id != assessment_id else None),
        ("Age (completed years)", math.floor(age) if _number(age) and 0 <= age <= 120 else None),
        ("Sex", ("Male" if sex == 1 else "Female") if type(sex) is int and sex in (0, 1) else None),
        ("Report Generation Date", _recorded_date(created_at)),
        ("Cognitive Assessment Date", _recorded_date(presentation.get("assessment_date"))),
    ))
    story = [style["title"]("Cognitive Assessment")]
    if info:
        story.append(table(info))
    if record:
        provenance = _mapping(record.get("score_provenance"))
        kind = provenance.get("kind", "original_hbn_nih7")
        source = ("estimated" if kind == "estimated_from_original_computed_scores"
                  else "original" if kind == "original_hbn_nih7" else None)
        values = _mapping(provenance.get("computed"))
        tasks = {}
        for key, score_key, computed_key in (("focus", "NIH7_Flanker", "flanker"),
                                             ("flexibility", "NIH7_Card", "card_sort")):
            score = record.get(score_key)
            rows = [("Standardized Score", score)] if source == "original" else []
            if source == "estimated":
                rows.extend((("Recorded Computed Score", values.get(computed_key)),
                             ("Experimental Score Estimate", score)))
            tasks[key] = _present_rows(rows)
        groups, unit = _imported_attention(record), None
        notes = [NOTES[source] if source else "Verified imported cognitive measurements were used."]
        if provenance.get("visit_verified") is False:
            notes.append("The cognitive assessment date, age at acquisition, and same-visit association were not verified.")
    else:
        groups, unit = _browser_attention(behavior), "ms"
        tasks = {key: [] for key in TASKS}
        for task in behavior.get("tasks") or ():
            if isinstance(task, dict):
                for key, title in TASKS.items():
                    if _task_title(task) == title:
                        tasks[key] = _task_rows(task)
        estimates = _mapping(presentation.get("browser_estimates"))
        for key, metric in (("focus", "flanker"), ("flexibility", "card_sort")):
            if _number(estimate := estimates.get(metric)):
                tasks[key].append(("Experimental Browser Score Estimate", _numeric(estimate, 2)))
        notes = [NOTES["browser"]]
        quality = _mapping(behavior.get("quality"))
        quality_rows = _present_rows((("Valid Trials", _numeric(quality.get("valid_trials"), 0)),
                                      ("Interrupted Trials", _numeric(quality.get("interrupted_trials"), 0))))
        if quality_rows:
            notes.append("Session timing: " + "; ".join(f"{label.lower()} {value}" for label, value in quality_rows) + ".")
    attention, unit_note = _cognitive_attention_rows(groups, unit)
    if attention:
        story += [heading("Attention Performance"),
                  table([("Measure", "Sustained Attention", "Impulse Control"), *attention], header=True)]
        if unit_note:
            story.append(note(unit_note))
    task_sections = [(title, tasks[key]) for key, title in TASKS.items() if tasks[key]]
    if len(task_sections) == 2:
        column = (WIDTH - 12) / 2
        cells = [[heading(title), table(rows, widths=(column - 58, 58))] for title, rows in task_sections]
        grid = Table([[cells[0], "", cells[1]]], colWidths=[column, 12, column], hAlign="LEFT")
        grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                  ("TOPPADDING", (0, 0), (-1, -1), 8),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        story.append(grid)
    elif task_sections:
        task_title, rows = task_sections[0]
        story += [heading(task_title), table(rows)]
    story += [heading("About This Assessment"), *[note(text) for text in notes],
              note("This cognitive report does not include an ADHD classification and is not a clinical diagnosis.")]
    return story


def render_imported_cognitive_pdf(report_id, analysis_id, record, generated_at, *,
                                  participant_id=None, sex_male=None, assessment_date=None):
    """Present recorded measurements already verified by the delivery layer."""
    return render_pdf({"report_type": "cognitive", "session_id": analysis_id,
                       "cognitive_presentation": {"verified_import": record, "participant_id": participant_id,
                                                   "age": record.get("age"), "sex_male": sex_male,
                                                   "assessment_date": assessment_date}},
                      generated_at, report_id)

def _saved_task_rows(cognition, key, source, provenance):
    metrics = _mapping(cognition.get(key)).get("metrics")
    if not isinstance(metrics, (tuple, list)):
        metrics = ()
    rows = []
    for row in metrics:
        if not isinstance(row, (tuple, list)) or len(row) != 2 or not isinstance(row[0], str):
            continue
        label, value = row
        low = label.casefold().strip()
        if low == "source":
            continue
        if "nih7" in low or "nih toolbox" in low:
            label = ("Standardized Score" if source == "original" else
                     "Reported Score (unverified)" if source == "attested" else "Recorded Score")
        elif low == "standardized feature proxy":
            label = "Experimental Score Estimate"
        rows.append((label, value))
    if source == "browser":
        task = _mapping(_mapping(provenance.get("metrics")).get("flanker" if key == "focus" else "card_sort"))
        labels = {label.casefold() for label, _ in _present_rows(rows)}
        reaction_label = "Median Conflicting-Trial Reaction Time" if key == "focus" else "Median Correct Reaction Time"
        for label, value in (
            ("Accuracy", _numeric(task.get("accuracy"), 1, 100, "%")),
            (reaction_label, _numeric(task.get("median_ms"), 0, suffix=" ms")),
            ("Recorded Trials", _numeric(task.get("trials"), 0)),
        ):
            if label.casefold() in labels or (label == reaction_label and "median correct reaction time" in labels):
                continue
            rows.append((label, value))
    return _present_rows(rows)


def _source(report, cognition):
    kind = _mapping(report.get("behavior_score_provenance")).get("kind")
    provenance = str(cognition.get("provenance") or "").casefold()
    if kind == "owner_attested_unverified" or "owner-attested" in provenance:
        return "attested"
    if kind == "estimated_from_original_computed_scores":
        return "estimated"
    if report.get("experimental_demo") is True or kind in {"experimental_browser_proxy", "browser_task_proxy", "browser_task_proxy_v1"}:
        return "browser"
    if kind == "original_hbn_nih7" or "original hbn" in provenance:
        return "original"
    return None


def _nice_step(delta):
    if not math.isfinite(delta) or delta <= 0:
        return 1
    unit = 10 ** math.floor(math.log10(delta))
    return next((ratio * unit for ratio in (1, 2, 5, 10) if ratio * unit >= delta), unit * 10)


def _spectrum(folder):
    if not folder:
        return None
    try:
        data = json.loads((folder / "eeg.json").read_text())
        freqs = data["frequencies"]
        if not isinstance(freqs, list) or not 2 <= len(freqs) <= 4096:
            return None
        for eye, condition in (("EC", "Eyes closed"), ("EO", "Eyes open")):
            for electrode, values in sorted(_mapping(data["conditions"].get(eye)).items()):
                power = _mapping(values).get("psd")
                if not isinstance(power, list) or len(freqs) != len(power):
                    continue
                pairs = [(f, 10 * math.log10(p)) for f, p in zip(freqs, power)
                         if _number(f) and 0 <= f <= 50 and _number(p) and p > 0]
                if len(pairs) != len(freqs) or len(pairs) < 2 or any(a[0] >= b[0] for a, b in zip(pairs, pairs[1:])):
                    continue
                return _plot_spectrum(pairs), str(electrode), condition, _mapping(values.get("relative"))
    except (OSError, KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return None
    return None


def _plot_spectrum(points):
    # Stored spectra are in µV²/Hz; represent exactly these values in dB.
    graphic = Drawing(WIDTH - 2, 182)
    lx, rx, by, ty = 49, WIDTH - 16, 32, 151
    x_top = math.ceil(points[-1][0] / 5) * 5
    low, high = min(y for _, y in points), max(y for _, y in points)
    step = _nice_step(max(1, (high - low) / 5))
    y_min, y_max = math.floor(low / step) * step, math.ceil(high / step) * step
    if y_min == y_max:
        y_min, y_max = y_min - step, y_max + step
    for t in range(int(round((y_max - y_min) / step)) + 1):
        value = y_min + t * step
        y = by + (value - y_min) / (y_max - y_min) * (ty - by)
        graphic.add(Line(lx, y, rx, y, strokeColor=LINE, strokeWidth=.55))
        graphic.add(String(lx-7, y-3, f"{value:g}", fontName="Report Regular", fontSize=8, textAnchor="end", fillColor=DARK))
    for f in range(0, x_top + 1, 5 if x_top <= 30 else 10):
        x = lx + f / x_top * (rx - lx)
        graphic.add(Line(x, by, x, by-4, strokeColor=MUTED, strokeWidth=.55))
        graphic.add(String(x, by-15, str(f), fontName="Report Regular", fontSize=8, textAnchor="middle", fillColor=DARK))
    graphic.add(Line(lx, by, rx, by, strokeColor=MUTED, strokeWidth=.7))
    graphic.add(Line(lx, by, lx, ty, strokeColor=MUTED, strokeWidth=.7))
    graphic.add(PolyLine([(lx + x / x_top * (rx - lx), by + (y - y_min) / (y_max - y_min) * (ty - by))
                          for x, y in points], strokeColor=TEAL, strokeWidth=1.3))
    graphic.add(String(lx, ty+13, "Power spectral density (dB re 1 µV²/Hz)",
                       fontName="Report Regular", fontSize=9, fillColor=DARK))
    graphic.add(String((lx+rx)/2, 3, "Frequency (Hz)", fontName="Report Regular", fontSize=9, textAnchor="middle", fillColor=DARK))
    return graphic


class _SliceFrame(Flowable):
    """Equal image panels, with each saved image's physical aspect preserved."""
    def __init__(self, image, aspect, width):
        super().__init__()
        self.width, self.height = width, 147
        self.image, self.aspect = image, aspect

    def draw(self):
        c = self.canv
        c.setFillColor(HexColor("#f1f4f3"))
        c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        width, height = min(169, 135 * self.aspect), min(135, 169 / self.aspect)
        c.drawImage(self.image, (self.width-width)/2, (self.height-height)/2, width, height)


def _mri_views(report, folder):
    if not folder:
        return []
    specs = _mapping(_mapping(report.get("visualizations")).get("mri"))
    panels = []
    for mode, label in (("original", "Native T1"), ("gray", "Standardized gray matter")):
        spec = _mapping(specs.get(mode))
        if not spec:
            continue
        try:
            from report_visual_api import slice_image
            image, _ = slice_image(folder, spec, mode, "axial", spec["shape"][2] // 2, points=[])
            width, height = image.size
            spacing = spec["spacing"]
            if not all(_number(s) and s > 0 for s in spacing[:2]):
                continue
            aspect = width * spacing[0] / (height * spacing[1])
            if not math.isfinite(aspect) or aspect <= 0:
                continue
            panels.append((f"{label} | Axial", ImageReader(image), aspect))
        except (ImportError, OSError, ValueError, KeyError, TypeError, IndexError, ZeroDivisionError):
            continue
    return panels


def _completed_at(value):
    if isinstance(value, str):
        try:
            saved = datetime.fromisoformat(value)
            if saved.utcoffset() is not None:
                return "Completed (UTC)", saved.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    return "Completed (recorded)", value


def _participant(report):
    participant = _mapping(report.get("participant"))
    # Only display what the owner-scoped saved report explicitly provides.
    return next((v for value in (report.get("participant_name"), participant.get("display_name"),
                                 participant.get("name"), report.get("participant_id"))
                 if (v := _present(value)) is not None), None)


def _story_for_report(report, created_at, report_id, folder, style):
    heading, subt, table, box, note = (style[k] for k in ("heading", "subt", "table", "box", "note"))
    model = report.get("report_type") == "amfn_model3"
    if report.get("report_type") == "cognitive":
        return _cognitive_story(report, created_at, report_id, style)
    title = "Multimodal Assessment" if model else "Session Report"
    summary = _present_rows((("Report ID", report_id), ("Analysis ID", report.get("session_id")),
                             _completed_at(created_at),
                             ("Participant", _participant(report))))
    story = [style["title"](title)]
    limits = []
    if model:
        pattern = {"ADHD": "ADHD pattern identified", "NoDX": "ADHD pattern not identified"}.get(report.get("decision"), "No classification recorded")
        experimental = report.get("experimental_demo") is True
        story.append(box(("Recorded classification", pattern), style["result"]))
        score_rows = _present_rows((("Experimental model score" if experimental else "Calibrated model score", _numeric(report.get("score"), 4)),
                                    ("Decision threshold", _numeric(report.get("threshold"), 4))))
        qc = _mapping(report.get("scientific_qc"))
        eeg, mri = _mapping(qc.get("eeg")), _mapping(qc.get("mri"))
        cognition = _mapping(report.get("cognition"))
        compatibility = _mapping(report.get("modality_compatibility"))
        vis = _mapping(report.get("visualizations"))
        has_scores = _mapping(report.get("base"))
        modalities = [
            label for key, label, measured in (("eeg", "EEG", bool(eeg or vis.get("eeg") or "EEG_A" in has_scores)),
                                               ("mri", "MRI", bool(mri or vis.get("mri") or "MRI_VBM" in has_scores)),
                                               ("behavior", "Cognitive performance", bool(cognition or "BEH_E" in has_scores or "BEH_F" in has_scores)))
            if measured or compatibility.get(key) in ("compatible", "experimental_proxy")]
        if modalities:
            summary.append(("Modalities analyzed", " · ".join(modalities)))
        if score_rows:
            story += [table(score_rows), Spacer(1, 10)]
        if summary:
            story.append(table(summary))
        if experimental:
            story.extend([Spacer(1, 8), note("Experimental result. Browser-derived inputs are not equivalent to standardized imported measurements.")])
        contrib = _mapping(_mapping(report.get("contributions")).get("values"))
        contribution_rows = _present_rows((label, _numeric(contrib.get(key), 3))
                                          for key, label in (("eeg", "EEG"), ("mri", "MRI"), ("cognition", "Cognitive performance")))
        if contribution_rows:
            summary_text = " · ".join(f"{name}: {value}" for name, value in contribution_rows)
            story.append(KeepTogether([heading("Modality Contributions"), style["p"](summary_text),
                                       note("Calibrated log-odds relative to the recorded development reference. Contributions are not causal evidence.")]))
        spectrum = _spectrum(folder)
        eeg_rows = _present_rows((
            ("Usable Eyes-Closed Recording", _numeric(eeg.get("eyes_closed_clean_seconds"), 1, suffix=" seconds")),
            ("Usable Eyes-Closed Intervals", _numeric(eeg.get("eyes_closed_valid_intervals"), 0)),
        ))
        if _number(eeg.get("finite_features")) and _number(eeg.get("features")):
            eeg_rows.append(("Finite Spectral Features", f"{eeg['finite_features']:.0f} / {eeg['features']:.0f}"))
        if spectrum or eeg_rows:
            group = [heading("EEG Analysis")]
            if spectrum:
                graphic, electrode, condition, bands = spectrum
                group.extend([subt(f"Representative electrode {electrode} | {condition}"), graphic, Spacer(1, 9)])
                terms = [f"{label}: {bands[key] * 100:.1f}%" for key, label in
                         (("delta", "Delta"), ("theta", "Theta"), ("alpha", "Alpha"), ("beta", "Beta"))
                         if _number(bands.get(key)) and 0 <= bands[key] <= 1]
                if terms:
                    group.append(note("Relative power at this electrode: " + " · ".join(terms)))
            if eeg_rows:
                group.append(table(eeg_rows))
            story.append(KeepTogether(group))
        slices = _mri_views(report, folder)
        mri_rows = _present_rows((
            ("Total Intracranial Volume", _numeric(mri.get("tiv_cm3"), 1, suffix=" cm³")),
            ("Registration Affine Loss", _numeric(mri.get("affine_loss"), 4)),
            ("Registration Warp Error (MSE)", _numeric(mri.get("warp_mse"), 4)),
        ))
        source = _source(report, cognition)
        attention, time_note = _model_attention(cognition)
        provenance = _mapping(report.get("behavior_score_provenance"))
        saved_tasks = {key: _saved_task_rows(cognition, key, source, provenance) for key in TASKS}
        has_cognition = bool(attention or any(saved_tasks.values()))
        # Place an ordinary acquisition-rich report into two purposeful pages;
        # partial records can flow onto one page without empty placeholders.
        if spectrum and (slices or mri_rows) and (has_cognition or len(slices) == 2):
            story.append(PageBreak())
        if slices or mri_rows:
            imaging = [heading("MRI Analysis")]
            if slices:
                col_width = WIDTH / len(slices)
                cells = [[subt(label), _SliceFrame(reader, aspect, col_width - 12)] for label, reader, aspect in slices]
                images = Table([cells], colWidths=[col_width] * len(slices), hAlign="LEFT")
                images.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                            ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                            ("RIGHTPADDING", (0, 0), (-1, -1), 12)]))
                imaging.extend([images, Spacer(1, 8)])
            if mri_rows:
                imaging.append(table(mri_rows))
            story.append(KeepTogether(imaging))
        if has_cognition:
            group = [heading("Cognitive Performance")]
            if source:
                group.append(note(NOTES[source]))
            if attention:
                group.append(table([("Measure", "Sustained Attention", "Impulse Control"), *attention], header=True))
                if time_note:
                    group.append(note(time_note))
            if not attention:
                first = next(key for key in TASKS if saved_tasks[key])
                group.extend([subt(TASKS[first]), table(saved_tasks.pop(first))])
            story.append(KeepTogether(group))
            for key, label in TASKS.items():
                if saved_rows := saved_tasks.get(key):
                    story.append(KeepTogether([subt(label), table(saved_rows)]))
        saved_notes = [str(v) for v in (report.get("limitations") or []) if isinstance(v, str)]
        if any("same-visit" in s.casefold() for s in [*saved_notes, str(cognition.get("provenance", ""))]):
            limits.append(NOTES["historical"])
        if mri.get("visual_registration_review") == "not_performed" or any("mri numerical qc" in s.casefold() for s in saved_notes):
            limits.append("MRI processing checks do not constitute a radiological review.")
        if any("acquisition category unknown" in s.casefold() for s in [*saved_notes, str(cognition.get("provenance", ""))]):
            limits.append("An MRI acquisition category was not recorded for this assessment.")
        # Retain other stored material limitations without duplicating internal
        # dataset references, numerical descriptions or the general disclaimer.
        for text in saved_notes:
            low = text.casefold()
            if not low.startswith(("research use only.", "nodx", "behavioral score source:", "experimental demonstration:",
                                   "original hbn", "owner-attested measurements", "mri numerical qc", "mri acquisition category")) and text not in limits:
                limits.append(text)
        limits.append("This model result does not establish or rule out a clinical diagnosis.")
    else:
        if summary:
            story.append(table(summary))
        inp = []
        for key, modality in (("eeg", "EEG"), ("mri", "MRI")):
            data = _mapping(report.get(key))
            inp.extend(((f"{modality} Recording", data.get("filename")), (f"{modality} File Check", data.get("validation_status"))))
        if rows := _present_rows(inp):
            story.append(KeepTogether([heading("Inputs Received"), table(rows)]))
        behavior = _mapping(report.get("behavioral"))
        attention = _standalone_attention(behavior)
        if attention:
            story.append(KeepTogether([heading("Cognitive Performance"),
                                       table([("Measure", "Sustained Attention", "Impulse Control"), *attention], header=True)]))
        quality = _mapping(behavior.get("quality"))
        if rows := _present_rows((("Valid Trials", _numeric(quality.get("valid_trials"), 0)),
                                  ("Interrupted Trials", _numeric(quality.get("interrupted_trials"), 0)))):
            story.append(KeepTogether([subt("Timing Quality"), table(rows)]))
        for task in behavior.get("tasks") or ():
            if isinstance(task, dict) and (rows := _task_rows(task)):
                story.append(KeepTogether([subt(_task_title(task)), table(rows)]))
        limits.append("File checks describe input structure and do not establish scientific quality.")
    story.append(KeepTogether([heading("About This Result"), *[note(s) for s in limits]]))
    return story



@lru_cache(maxsize=2)
def _small_logo(logo):
    """Retain transparency without embedding a 1,300-pixel image at 29 pt."""
    output = BytesIO()
    with Image.open(logo) as original:
        resized = original.convert("RGBA")
        resized.thumbnail((192, 192), Image.Resampling.LANCZOS)
        resized.save(output, format="PNG", optimize=True)
    return output.getvalue(), resized.width, resized.height


def render_pdf(report, created_at, report_id, artifact_dir=None):
    if report.get("report_type") == "verified_behavior_source":
        return _render_signed_source(report, created_at, report_id)
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=(595, 842), leftMargin=40, rightMargin=40,
                            topMargin=76, bottomMargin=50, invariant=1,
                            title="AttenDx assessment report", author="AttenDx")
    def style(name, size, leading, color=DARK, bold=False, **kw):
        return ParagraphStyle(name, fontName="Report Bold" if bold else "Report Regular",
                              fontSize=size, leading=leading, textColor=color, **kw)
    cognitive = report.get("report_type") == "cognitive"
    body = style("body", 9.3, 11.4 if cognitive else 13)
    small = style("note", 8.7, 11 if cognitive else 12, MUTED, spaceAfter=4 if cognitive else 5)
    title = style("title", 23, 28, DARK, True, spaceAfter=11 if cognitive else 14, keepWithNext=True)
    h2 = style("section", 13 if cognitive else 14, 16 if cognitive else 18, TEAL, True,
               spaceBefore=10 if cognitive else 15, spaceAfter=5 if cognitive else 7, keepWithNext=True)
    h3 = style("label", 10, 14, DARK, True, spaceBefore=7, spaceAfter=5, keepWithNext=True)
    result = style("classification", 16, 20, DARK, True)
    label = style("summary label", 8, 10, TEAL, True, spaceAfter=3, keepWithNext=True)
    table_head = style("table head", 9, 13, TEAL, True)

    def paragraph(value, s=body):
        return Paragraph(escape(str(value)), s)

    def table(rows, header=False, widths=None):
        if widths is None:
            widths = (211, 146, 146) if len(rows[0]) == 3 else (175, 328)
        cells = [[paragraph(x, table_head if header and i == 0 else body) for x in row] for i, row in enumerate(rows)]
        t = Table(cells, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [HexColor("#f6f9f8"), WHITE]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 2.4 if cognitive else 3.4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4 if cognitive else 3.4), ("LINEBELOW", (0, -1), (-1, -1), .55, LINE),
        ]))
        if header:
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), PALE), ("LINEBELOW", (0, 0), (-1, 0), .5, LINE)]))
        return t

    def box(parts, s):
        t = Table([[[paragraph(parts[0].upper(), label), paragraph(parts[1], s)]]], colWidths=[WIDTH], hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), WARM),
                               ("LINEBEFORE", (0, 0), (0, -1), 2.5, ORANGE),
                               ("LEFTPADDING", (0, 0), (-1, -1), 13),
                               ("TOPPADDING", (0, 0), (-1, -1), 10),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
        return t

    def frame(pdf, current):
        pdf.saveState()
        folder = Path(__file__).resolve().parent
        relative = Path("public/assets/attendx-logo-symbol.png")
        logo = next((p for p in (folder / relative, folder.parent / relative) if p.is_file()), None)
        if logo:
            if cognitive:
                png, width, height = _small_logo(logo)
                drawn_height = 29 * height / width
                pdf.drawImage(ImageReader(BytesIO(png)), 42, 790 + (29 - drawn_height) / 2,
                              width=29, height=drawn_height, mask="auto")
            else:
                pdf.drawImage(ImageReader(str(logo)), 42, 790, width=29, height=29, mask="auto")
        pdf.setFillColor(DARK)
        pdf.setFont("Report Bold", 18)
        pdf.drawString(80 if logo else 42, 798, "AttenDx")
        pdf.setFillColor(TEAL)
        pdf.setFont("Report Regular", 9)
        pdf.drawRightString(553, 800, "ASSESSMENT REPORT")
        pdf.setStrokeColor(ORANGE)
        pdf.setLineWidth(1.1)
        pdf.line(42, 777, 553, 777)
        pdf.setStrokeColor(LINE)
        pdf.setLineWidth(.6)
        pdf.line(42, 49, 553, 49)
        pdf.setFillColor(MUTED)
        pdf.setFont("Report Regular", 8.5)
        pdf.drawString(42, 34, "AttenDx | Confidential assessment")
        pdf.drawRightString(553, 34, f"Page {current.page}")
        pdf.restoreState()

    styles = dict(p=paragraph, heading=lambda v: paragraph(v, h2), subt=lambda v: paragraph(v, h3),
                  table=table, box=box, note=lambda v: paragraph(v, small),
                  title=lambda v: paragraph(v, title), result=result)
    folder = Path(artifact_dir) if artifact_dir else None
    doc.build(_story_for_report(report, created_at, report_id, folder, styles),
              onFirstPage=frame, onLaterPages=frame)
    return output.getvalue()


def _render_signed_source(report, created_at, report_id):
    # Keep historical signed-source PDF presentation stable.
    cognitive, experimental = True, report.get('experimental_demo') is True
    from xml.sax.saxutils import escape
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
    from reportlab.lib.styles import ParagraphStyle
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=(595, 842), leftMargin=42, rightMargin=42,
                            topMargin=110, bottomMargin=62, invariant=1,
                            title="AttenDx cognitive assessment" if cognitive else "AttenDx analysis report", author="AttenDx")
    body = ParagraphStyle("body", fontName="Report Regular", fontSize=9, leading=14, textColor=DARK)
    heading = ParagraphStyle("heading", parent=body, fontName="Report Bold", fontSize=13, leading=18, textColor=ORANGE, spaceBefore=18, spaceAfter=9)
    def para(value):
        return Paragraph(escape(str(value)), body)
    def table(rows, widths=(155, 356), *, column_headings=False):
        result = Table([[para(cell) for cell in row] for row in rows], colWidths=widths, hAlign="LEFT",
                       repeatRows=1 if column_headings else 0)
        result.setStyle(TableStyle([("BACKGROUND", (0,0),(-1,-1),HexColor("#faf8f5")),
            ("ROWBACKGROUNDS",(0,0),(-1,-1),[HexColor("#faf8f5"),HexColor("#ffffff")]),
            ("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),10),
            ("RIGHTPADDING",(0,0),(-1,-1),10),("TOPPADDING",(0,0),(-1,-1),7),
            ("BOTTOMPADDING",(0,0),(-1,-1),7),("LINEBELOW",(0,-1),(-1,-1),.5,HexColor("#e8e2dc"))]))
        if column_headings:
            result.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), HexColor("#e9f1eb")),
                                        ("LINEBELOW", (0, 0), (-1, 0), .7, HexColor("#b1c7b8"))]))
        return result
    def frame(pdf, document):
        pdf.saveState()
        pdf.setFillColor(HexColor("#fff8f1"));pdf.rect(0,746,595,96,fill=1,stroke=0)
        folder = Path(__file__).resolve().parent
        relative_logo = Path("public/assets/attendx-logo-symbol.png")
        logo = folder / relative_logo
        if not logo.is_file():
            logo = folder.parent / relative_logo
        if logo.exists(): pdf.drawImage(ImageReader(str(logo)),42,775,width=36,height=36,mask="auto")
        pdf.setFillColor(DARK);pdf.setFont("Report Bold",20);pdf.drawString(90,794,"AttenDx")
        pdf.setFillColor(MUTED);pdf.setFont("Report Regular",9);pdf.drawString(90,778,"COGNITIVE ASSESSMENT" if cognitive else "SESSION REPORT  /  EEG · MRI · BEHAVIOR")
        pdf.setStrokeColor(ORANGE);pdf.line(42,756,553,756)
        pdf.setStrokeColor(HexColor("#e8e2dc"));pdf.line(42,47,553,47)
        pdf.setFont("Report Regular",8);pdf.setFillColor(MUTED)
        pdf.drawString(42,32,"Experimental result · Research use only" if experimental else "AttenDx · Research use only")
        pdf.drawRightString(553,32,f"{document.page}");pdf.restoreState()
    if report.get("report_type") == "verified_behavior_source":
        story = [table([("Analysis ID", report["session_id"]), ("Source assessment date", created_at),
                        ("Verified source reference", report_id)]),
                 Paragraph("Verified behavioral source", heading),
                 table([("Protocol", "HBN ACE SAAT"), ("Recorded trials", "40 sustained and 40 impulsive"),
                        ("NIH Toolbox Flanker", report["NIH7_Flanker"]),
                        ("NIH Toolbox Card Sort", report["NIH7_Card"])]),
                 para("The source measurements are maintained in the authorized AttenDx record. This PDF can be imported unchanged for the approved analysis."),
                 para("Research use only. This report does not establish a clinical diagnosis.")]
        doc.build(story,onFirstPage=frame,onLaterPages=frame)
        return output.getvalue()

