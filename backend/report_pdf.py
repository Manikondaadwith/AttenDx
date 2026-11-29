"""Print friendly, account scoped session report."""
from io import BytesIO
from pathlib import Path
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import reportlab

FONT_DIR = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Report Regular", str(FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("Report Bold", str(FONT_DIR / "VeraBd.ttf")))

ORANGE = HexColor('#bf5b24')
DARK = HexColor('#273632')
MUTED = HexColor('#687671')


def render_pdf(report, created_at, report_id, artifact_dir=None):
    cognitive = report.get("report_type") in ("cognitive", "verified_behavior_source")
    model3 = report.get("report_type") == "amfn_model3"
    experimental = report.get("experimental_demo") is True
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
    if model3:
        from reportlab.graphics.shapes import Drawing, Line, PolyLine, String
        from reportlab.platypus import Image as ReportImage
        from math import log10
        import json

        def score(value, digits=4):
            return f"{value:.{digits}f}" if isinstance(value, (int, float)) else "Unavailable"

        qc = report.get("scientific_qc", {})
        eeg, mri = qc.get("eeg", {}), qc.get("mri", {})
        pattern = ("ADHD pattern identified" if report["decision"] == "ADHD"
                   else "ADHD pattern not identified" if report["decision"] == "NoDX" else "Classification unavailable")
        story = [
            Paragraph("Analysis results", heading),
            *([para("This experimental model result uses browser-based cognitive estimates that differ from standardized measurements.")] if experimental else []),
            table([("Analysis ID", report["session_id"]), ("Completed (UTC)", created_at[:19].replace("T", " ")),
                   ("Combined result", pattern), ("Experimental model score" if experimental else "Calibrated model score", score(report["score"],6)),
                   ("Decision threshold", str(report["threshold"]))]),
            para("Research use only. This result does not establish or rule out a diagnosis."),
        ]
        if (contrib := report.get("contributions")):
            labels = {"eeg":"EEG","mri":"MRI","cognition":"Cognition"}
            story += [Paragraph("What influenced this result?",heading),
                      table([(labels.get(k,k),score(v,3)) for k,v in contrib["values"].items()]),
                      para("Calibrated log-odds relative to the out-of-fold development mean.")]
        story += [Paragraph("EEG analysis",heading)]
        rendered = False
        if artifact_dir:
            try:
                data=json.loads((artifact_dir/"eeg.json").read_text())
                eye="EC" if data["conditions"].get("EC") else "EO"
                channel, values=next(iter(sorted(data["conditions"][eye].items())))
                freqs, power=data["frequencies"], values["psd"]
                dB=[10*log10(max(v,1e-12)) for v in power]
                lower, upper=min(dB),max(dB)
                graphic=Drawing(480,104)
                graphic.add(Line(30,20,468,20,strokeColor=MUTED))
                graphic.add(Line(30,20,30,94,strokeColor=MUTED))
                graphic.add(PolyLine([(30+x/45*438,20+(y-lower)/max(upper-lower,1e-10)*74)
                                      for x,y in zip(freqs,dB)],strokeColor=HexColor("#315B52"),strokeWidth=1.3))
                for frequency in (0,10,20,30,40):
                    x=30+frequency/45*438
                    graphic.add(Line(x,20,x,16,strokeColor=MUTED))
                    graphic.add(String(x,5,str(frequency),fontSize=8,textAnchor="middle",fillColor=DARK))
                story.extend([para(f"Representative electrode {channel}, {'eyes closed' if eye=='EC' else 'eyes open'}. dB re 1 µV²/Hz. Frequency in Hz."),graphic])
                rendered=True
            except (OSError,KeyError,ValueError,StopIteration):
                pass
        if not rendered:
            story.append(para("No representative EEG spectrum was saved."))
        if eeg.get("eyes_closed_clean_seconds") is not None:
            story.append(para(f"Usable eyes-closed recording: {score(eeg['eyes_closed_clean_seconds'], 1)} seconds."))
        views=[]
        if artifact_dir:
            from report_visual_api import slice_image
            for mode,spec in report.get("visualizations",{}).get("mri",{}).items():
                if mode not in ("original", "gray"):
                    continue
                try:
                    image,_=slice_image(artifact_dir,spec,mode,"axial",spec["shape"][2]//2)
                    stream=BytesIO()
                    image.save(stream,format="PNG")
                    stream.seek(0)
                    aspect=image.width*spec["spacing"][0]/(image.height*spec["spacing"][1])
                    views.append([para(spec["space"]+" · axial (RAS+)"),ReportImage(stream,width=min(144,122*aspect),height=min(122,144/aspect))])
                except (OSError,KeyError,ValueError):
                    continue
        story.append(KeepTogether([Paragraph("MRI analysis",heading),
            Table([views],colWidths=[245]*len(views)) if views else para("No representative MRI slices were saved.")]))
        if mri.get("tiv_cm3") is not None:
            story.append(para(f"Total intracranial volume: {score(mri['tiv_cm3'], 1)} cm³."))
        cog = report.get("cognition", {})
        if cog:
            story.append(Paragraph("Cognitive performance", heading))
        if cog.get("provenance") and not experimental:
            story.append(para(cog["provenance"]))
        for condition,summary in cog.get("attention",{}).items():
            hit,fa=summary.get("hit_rate"),summary.get("false_alarm_rate")
            story.append(para(f"{condition.title()} attention: target hit rate {score(hit*100 if hit is not None else None,1)}%, false-alarm rate {score(fa*100 if fa is not None else None,1)}%, median hit time {score(summary.get('median_reaction_time'),1)} {cog.get('time_unit','source units')}."))
        for task in ("focus","flexibility"):
            if cog.get(task,{}).get("metrics"):
                story.append(table(cog[task]["metrics"]))
        if experimental and (report.get("behavior_score_provenance") or {}).get("mri_acquisition") == "unknown_demo":
            story.append(para("The MRI acquisition category was unavailable. This affects how the experimental result can be interpreted."))
        limits = [note for note in report.get("limitations", [])
                  if not note.startswith(("Research use only.", "NoDX means", "Behavioral score source:"))]
        if limits:
            story += [Paragraph("Research limitations", heading), *[para(note) for note in limits]]
        doc.build(story,onFirstPage=frame,onLaterPages=frame)
        return output.getvalue()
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
    if cognitive:
        story = [Paragraph("Assessment results", heading),
                 table([("Assessment ID", report_id), ("Completed (UTC)", created_at[:19].replace("T", " "))])]
    else:
        story = [table([("REPORT",report_id),("CREATED",created_at[:19].replace("T"," ")),
                        ("PARTICIPANT",report.get("participant_id","Unavailable")),("SESSION",report.get("session_id","Unavailable"))])]
        story += [Paragraph("Inputs received",heading),table([
            ("EEG recording",report.get("eeg",{}).get("filename","Unavailable")),
            ("EEG file check",report.get("eeg",{}).get("validation_status","Unavailable")),
            ("MRI image",report.get("mri",{}).get("filename","Unavailable")),
            ("MRI file check",report.get("mri",{}).get("validation_status","Unavailable")),
            ("Behavioral tasks",report.get("behavioral",{}).get("status","Unavailable"))])]
    behavior = report.get("behavioral", {})
    if cognitive:
        saat = behavior.get("saat")
        if saat:
            story.append(Paragraph("Attention by condition", heading))
            def value(item, key, decimals=0, factor=1, suffix=""):
                n = item.get(key)
                return f"{n*factor:.{decimals}f}{suffix}" if isinstance(n, (int, float)) else "Unavailable"
            conditions = saat.get("conditions", {})
            columns = [conditions.get(key, {}) for key in ("sustained_attention", "inhibitory_control")]
            rows = [("Measure", "Sustained", "Impulsive")]
            for label, key, decimals, scale, unit in (
                ("Target hit rate", "hitRate", 1, 100, "%"),
                ("Hits / targets", "hits", 0, 1, ""),
                ("Misses", "omissions", 0, 1, ""),
                ("False alarms", "falseAlarms", 0, 1, ""),
                ("Correct rejections", "correctRejections", 0, 1, ""),
                ("Median hit time", "medianReactionTimeMs", 0, 1, " ms"),
                ("Hit-time variability", "reactionTimeStandardDeviationMs", 0, 1, " ms SD"),
                ("Descriptive d-prime", "dPrime", 2, 1, ""),
            ):
                cells = [
                    f"{value(item, 'hits')} / {value(item, 'targets')}" if key == "hits"
                    else value(item.get("signalDetection", {}) if key == "dPrime" else item, key, decimals, scale, unit)
                    for item in columns
                ]
                rows.append((label, *cells))
            story.append(table(rows, (205,153,153), column_headings=True))
            quality = behavior.get("quality", {})
            story.append(para(f"Timing quality: {quality.get('valid_trials', 'Unavailable')} valid trials. "
                              f"{quality.get('interrupted_trials', 'Unavailable')} interrupted trials."))
    tasks = behavior.get("tasks", [])
    story.append(Paragraph("Behavioral measurements",heading))
    rows = [("Task", "Accuracy", "Median correct response", "Trials / omissions")]
    for task in tasks:
        def metric(key, multiplier=1, unit=""):
            value=task.get(key)
            return f"{value * multiplier:.0f}{unit}" if isinstance(value,(int,float)) else "Unavailable"
        rows.append((task.get("name","Task"),metric("accuracy",100,"%"),metric("median_correct_rt_ms",1," ms"),metric("scored_trial_count")+" / "+metric("omission_count")))
    story.append(table(rows,(135,85,145,146), column_headings=True) if tasks else para("No task measurements available."))
    if cognitive and behavior.get("saat"):
        costs = []
        for task in tasks:
            for key, label in (("congruency_rt_cost_ms","Flanker interference cost"),
                               ("switch_cost_ms","Card Sort switch cost")):
                if key in task:
                    rt = task[key]
                    costs.append(f"{label}: {rt:.0f} ms" if isinstance(rt, (int,float)) else f"{label}: unavailable")
        if costs:
            story.extend([Spacer(1,6),para(" · ".join(costs))])
    story.append(KeepTogether([Paragraph("Interpretation and limits",heading),
        para("These browser tasks describe performance during this session. Sleep, testing conditions and interruptions can affect the results. This report contains no ADHD classification." if cognitive else "This report describes the available session measurements. File checks cover structure. Scientific quality control remains pending.")]))
    doc.build(story,onFirstPage=frame,onLaterPages=frame)
    return output.getvalue()
