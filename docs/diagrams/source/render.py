#!/usr/bin/env python3
"""Draw the three official AttenDx figures. SVG output requires only Python."""
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]
FG = "#172337"
MUTED = "#435165"
STROKE = "#9BA7B6"
EDGE = "#46566A"
NEUTRAL = ("#F5F7FA", "#536277")
EEG = ("#ECF6F5", "#216567")
MRI = ("#EEF3FA", "#355A8A")
COG = ("#F4F0F8", "#685284")
TEST = ("#FAF4EA", "#795526")


class Figure:
    def __init__(self, name, width, height, description):
        self.name, self.width, self.height = name, width, height
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(name.replace("-", " ").capitalize())}</title><desc id="desc">{escape(description)}</desc>',
            '<defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M0 0L7 3.5L0 7z" fill="#46566A"/></marker></defs>',
        ]
        self.rect(0, 0, width, height, "#FFFFFF", "none")

    def rect(self, x, y, w, h, fill, color, dash=""):
        pattern = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="2" fill="{fill}" stroke="{color}" stroke-width="0.85"{pattern}/>')

    def text(self, x, y, s, size=14, bold=False, color=FG, anchor="start"):
        weight = 700 if bold else 400
        self.parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="DejaVu Sans, sans-serif" font-size="{size}" font-weight="{weight}" fill="{color}">{escape(s)}</text>')

    def path(self, d, arrow=True, start=False, dashed=False):
        a = ' marker-end="url(#arrow)"' if arrow else ""
        b = ' marker-start="url(#arrow)"' if start else ""
        c = ' stroke-dasharray="4 3"' if dashed else ""
        self.parts.append(f'<path d="{d}" fill="none" stroke="{EDGE}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"{a}{b}{c}/>')

    def box(self, x, y, w, h, title, body=(), scheme=NEUTRAL, *, left=False):
        fill, stroke = scheme
        self.rect(x, y, w, h, fill, stroke)
        tx, anchor = (x + 10, "start") if left else (x + w / 2, "middle")
        if body:
            self.text(tx, y + 19, title, 14, True, stroke, anchor)
            for i, line in enumerate(body):
                self.text(tx, y + 38 + 17 * i, line, 13.5, color=FG, anchor=anchor)
        else:
            self.text(tx, y + h / 2 + 5, title, 14, True, stroke, anchor)

    def label(self, x, y, s, anchor="start"):
        self.text(x, y, s, 13.2, color=MUTED, anchor=anchor)

    def head(self, y, letter, title, scheme=NEUTRAL):
        self.text(15, y, letter, 17, True, scheme[1])
        self.text(39, y, title, 16, True, scheme[1])

    def band(self, x, y, w, h, title, color=STROKE):
        self.rect(x, y, w, h, "none", color, "4 3")
        self.text(x + 10, y + 18, title, 13.5, True, MUTED)

    def save(self):
        (OUT / f"{self.name}.svg").write_text("\n".join([*self.parts, "</svg>", ""]), encoding="utf-8")


def research():
    f = Figure("research-workflow", 720, 819, "Healthy Brain Network cohort selection, nested development fitting, and retrospective evaluation of the frozen ensemble.")
    f.head(24, "A", "Cohort assembly and feature extraction")
    f.box(15, 38, 690, 58, "Healthy Brain Network → match participants across EEG, MRI and cognition",
          ("Check eligibility and EEG quality; exclude 13 development cases for severe feature missingness.",))
    f.path("M360 96 V110")
    f.box(15, 110, 690, 37, "Final matched cohort: 390 participants  |  335 ADHD, 55 NoDX")
    f.path("M360 147 V155 H238 V163")
    f.path("M360 155 H592 V163")
    f.box(15, 163, 447, 56, "Development: 310", ("266 ADHD, 44 NoDX",))
    f.box(478, 163, 227, 56, "Historical evaluation: 80", ("69 ADHD, 11 NoDX",), TEST)
    # Both partitions undergo extraction; fitted operations below are development only.
    f.path("M238 219 V231 H360 V243")
    f.path("M591 219 V231 H360", arrow=False, dashed=True)
    f.box(15, 243, 690, 38, "Extract original-source inputs in each partition")
    for x in (127.5, 359.5, 591.5):
        f.path(f"M360 281 V290 H{x} V300")
    f.box(15, 300, 225, 86, "EEG", ("Channel screening, ICA;", "eyes-closed Welch spectra;", "37 spectral features"), EEG)
    f.box(247, 300, 225, 86, "MRI", ("DeepMRIPrep gray matter;", "normalize and smooth;", "stride-two voxel sampling"), MRI)
    f.box(479, 300, 225, 86, "Cognition", ("Validate original task outcomes", "and hit reaction times; extract", "inputs for psychometric fitting"), COG)
    for x in (127.5, 359.5, 591.5):
        f.path(f"M{x} 386 V396 H360", arrow=False)
    f.path("M360 396 V406")
    f.box(15, 406, 690, 38, "Keep development and historical feature records separate")
    f.head(475, "B", "Development fitting and retrospective evaluation")
    f.path("M220 444 V452 H9 V512 H15")
    f.path("M537 444 V499", dashed=True)
    f.box(15, 499, 398, 58, "Development stages", ("6 outer-training subsets + final full development stage",), left=True)
    f.box(433, 499, 272, 58, "Historical feature records", ("No fitting during final evaluation",), TEST)
    f.path("M214 557 V568")
    f.box(15, 568, 398, 94, "Nested training inside each stage",
          ("Fit transforms and classifiers within training folds.",
           "Base out-of-fold scores → fit shrinkage fusion.",
           "Score each of 4 held-out calibration folds with 8 fits.",
           "Fit sigmoid and cutoff on held-out ensemble scores."), left=True)
    f.path("M214 662 V675")
    f.box(15, 675, 398, 60, "Refit the stage ensemble",
          ("8 fits: 2 repeats × 4 folds; each trains on ¾ of stage.",), left=True)
    f.path("M413 703 H423 V601 H433")
    f.box(433, 568, 272, 73, "Outer held-out development",
          ("2 repeats × 3 outer folds;", "average participant score and margin."))
    f.path("M413 718 H433")
    f.box(433, 674, 272, 61, "Freeze final stage parameters", ("One fitted ensemble and cutoff",), EEG)
    f.path("M705 528 H711 V776 H705", dashed=True)
    f.path("M568 735 V748")
    f.box(433, 748, 272, 38, "Score historical cohort as-is", scheme=TEST)
    f.path("M498 735 V741 H214 V748")
    f.box(15, 748, 398, 38, "Deploy the frozen model (no refitting)", scheme=EEG)
    f.label(15, 808, "Historical results informed model selection; this is not independent external validation.")
    f.save()


def block(f,x,y,w,h,title,lines=(),style=NEUTRAL):
    fill, edge=style
    f.rect(x,y,w,h,fill,edge)
    tx=x+w/2
    step=18
    ty=y+h/2-(len(lines)*step)/2+5
    f.text(tx,ty,title,14,True,edge,"middle")
    for i,t in enumerate(lines,1):
        f.text(tx,ty+step*i,t,14,False,FG,"middle")


def wire(f,x,y,a,b=None,**options):
    f.path(f"M{x} {y} H{a}" if b is None else f"M{x} {y} H{a} V{b}",**options)


def node(f,x,y,r,label,style):
    fill, edge=style
    f.parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{edge}" stroke-width="1.15"/>')
    f.text(x,y+4.5,label,14,True,edge,"middle")


def layer(f,x,y,label):
    # A stack of representative units, not a count of visible dots.
    f.rect(x-15,y-22,30,44,EEG[0],EEG[1])
    for dy in (-10,0,10):
        f.parts.append(f'<circle cx="{x}" cy="{y+dy}" r="2.4" fill="{EEG[1]}"/>')
    f.text(x,y+39,label,13.5,True,EEG[1],"middle")


def architecture():
    f=Figure("model-architecture",1000,710,"Three parallel feature-based modality branches with the exact frozen classifiers, eight-member aggregation, and common multimodal fusion and decision logic.")
    f.text(18,27,"AMFN Model 3 — Multimodal Classification Architecture",23,True)
    for x,t in ((18,"MODALITY INPUT"),(190,"FITTED REPRESENTATION"),(393,"PER-MEMBER CLASSIFIER"),(741,"ENSEMBLE"),(857,"SCORE")):
        f.text(x,53,t,13,True,MUTED)

    # EEG lane.
    f.rect(12,64,934,137,"#FAFDFC",EEG[1])
    block(f,20,94,153,62,"Resting-state EEG",("37 eyes-closed","spectral features"),EEG)
    wire(f,173,125,186)
    block(f,186,79,191,93,"Fitted initial scaling",("Median impute + 37 flags", "Fitted final scaling → 74"),EEG)
    wire(f,377,125,392)
    layer(f,407,125,"74")
    f.path("M422 125 H433 V91 H630 V125 H648")
    f.text(529,82,"Linear skip (74 → 1)",14,True,EEG[1],"middle")
    f.path("M433 125 H445 V149 H454")
    layer(f,469,149,"8")
    wire(f,484,149,492)
    block(f,492,126,100,46,"Tanh",("Dropout 0.40",),EEG)
    wire(f,592,149,600)
    block(f,600,131,35,36,"1",style=EEG)
    wire(f,635,149,641)
    f.path("M641 149 V171 H662 V139")
    f.text(662,190,"Tanh × 0.25",13.5,True,EEG[1],"middle")
    node(f,662,125,14,"+",EEG)
    wire(f,676,125,710)
    block(f,710,100,119,50,"Sigmoid score",("mean of 8",),EEG)
    wire(f,829,125,846)
    block(f,846,103,89,44,"EEG score",style=EEG)
    f.text(498,111,"Dropout: training only",13,False,MUTED)

    # MRI lane with separate metadata inputs to the two classifiers.
    f.rect(12,210,934,166,"#FCFDFF",MRI[1])
    block(f,20,231,153,63,"T1-weighted MRI",("DeepMRIPrep",),MRI)
    wire(f,173,262,186)
    block(f,186,225,190,75,"Modulated gray matter",("Normalize · smooth 8 mm","113 × 137 × 113 grid"),MRI)
    wire(f,376,262,389)
    block(f,389,222,230,82,"Stride 2 → 224,181 voxels",("Fit mask, adjust, select 256","Scale · clip ±6 · weight ×0.35"),MRI)
    wire(f,619,262,631)
    block(f,631,229,100,65,"Joint LR",("262 inputs",),MRI)
    block(f,20,314,153,48,"6 covariates",("Fitted scaling",),MRI)
    f.path("M173 338 H625 V281 H631")
    f.path("M625 338 H631")
    f.path("M478 338 V304",dashed=True)
    f.text(490,327,"Nuisance",13,False,MUTED)
    block(f,631,312,100,53,"Meta. LR",("6 inputs",),MRI)
    f.path("M731 262 H750 V282 H755")
    f.path("M731 338 H750 V316 H755")
    f.text(760,251,"25%",13,True,MRI[1],"middle")
    f.text(760,357,"75%",13,True,MRI[1],"middle")
    block(f,755,270,74,62,"Blend",("mean of 8",),MRI)
    wire(f,829,301,846)
    block(f,846,279,89,44,"MRI score",style=MRI)

    # Cognitive lane with the two scores ensembled independently before pooling.
    f.rect(12,385,934,150,"#FDFCFF",COG[1])
    block(f,20,401,153,58,"Original ACE_SAAT",("Outcomes + hit RT",),COG)
    wire(f,173,430,186)
    block(f,186,395,224,70,"5 impulsivity features",("Empirical Bayes shrinkage","Fitted age norm. + scaling"),COG)
    block(f,20,479,153,47,"NIH Toolbox",("Flanker + Card Sort",),COG)
    wire(f,173,502,186)
    block(f,186,479,224,47,"2 original scores",("Fitted clipping + scaling",),COG)
    wire(f,410,430,455)
    f.path("M426 430 V485 H455")
    f.path("M410 502 H455")
    block(f,455,401,161,58,"Regularized LR",("5 SAAT inputs",),COG)
    block(f,455,473,161,52,"Regularized DA",("5 SAAT + 2 NIH inputs",),COG)
    wire(f,616,430,632)
    wire(f,616,499,632)
    block(f,632,411,98,38,"Mean of 8",style=COG)
    block(f,632,480,98,38,"Mean of 8",style=COG)
    f.path("M730 430 H747 V447 H757")
    f.path("M730 499 H747 V476 H757")
    block(f,757,436,72,54,"Mean",("of two",),COG)
    wire(f,829,462,846)
    block(f,846,440,89,44,"Cog. score",style=COG)

    # The rail transports the scores without aggregating them.
    f.path("M935 125 H969 V554 H89 V574")
    f.path("M935 301 H969",arrow=False)
    f.path("M935 462 H969",arrow=False)
    for y in (301,462):
        f.parts.append(f'<circle cx="969" cy="{y}" r="2.4" fill="{EDGE}"/>')
    f.text(115,568,"COMMON FUSION AND DECISION",13,True,MUTED)
    f.text(795,549,"Three modality scores",13,False,MUTED)
    block(f,20,574,142,57,"Clip 3 scores",("[10⁻⁵, 1 − 10⁻⁵]",))
    wire(f,162,602,178)
    block(f,178,574,235,57,"Shrinkage-weighted fusion",("Σwᵢpᵢ; Σwᵢ = 1; wᵢ ≥ 0.05",))
    wire(f,413,602,429)
    block(f,429,574,140,57,"Standardize",("Fusion head",))
    wire(f,569,602,585)
    block(f,585,574,165,57,"Frozen calibrator",("Normalize → sigmoid",))
    wire(f,750,602,766)
    block(f,766,574,169,57,"Frozen decision rule",("ADHD or NoDX",))
    f.text(20,658,"Metadata: age, age², sex, two acquisition indicators, log intracranial volume; fitted scaling is branch-specific.",13.5,False,MUTED)
    f.text(20,678,"SAAT: sensitivity (d′), criterion, mean log RT, log SD of log RT, slow-response fraction. LR: logistic regression; DA: discriminant analysis.",13.5,False,MUTED)
    f.text(20,698,"All fitted transforms use training data. Layer dots are schematic; labels show the actual dimensions.",13.5,False,MUTED)
    f.save()


def system():
    f=Figure("system-architecture",1000,652,"The browser, Vercel gateway, private Hugging Face application, separate science and reporting paths, persistence, and managed email and chatbot services.")
    f.text(18,27,"AttenDx — Layered System Architecture",23,True)

    # Browser and Vercel are separate execution / hosting boundaries.
    f.band(18,48,470,102,"Browser · presentation")
    block(f,28,76,450,61,"React frontend · Vite build",
          ("Sign-in, consent, assessments, EEG/MRI uploads","Cognitive tasks, reports, Analysis History, Amoeba"))
    f.band(514,48,468,102,"Vercel")
    block(f,524,76,448,61,"Static hosting + Node.js serverless API",
          ("HTTPS · authorized application requests","Server-side gateway to the private Space"))
    f.path("M478 106 H524",start=True)

    f.band(18,162,754,421,"Private Hugging Face Space")
    f.text(802,180,"Managed services",15,True,MUTED)
    block(f,30,198,728,53,"FastAPI · application",
          ("Authenticate and authorize · consent · check inputs · manage uploads, jobs and report access",))
    f.path("M657 137 V198",start=True)

    block(f,30,286,226,90,"Scientific report worker",
          ("EEG preprocessing on CPU","DeepMRIPrep on ZeroGPU","Behavioral feature engineering"),MRI)
    block(f,30,396,226,56,"Frozen AMFN inference",
          ("Classify inputs · see Figure 1",),MRI)
    block(f,30,470,226,76,"Participant reporting",
          ("EEG/MRI visuals · cognition","Contributions · PDF generation"),EEG)
    f.path("M143 376 V396")
    f.path("M143 452 V470")
    f.path("M143 251 V286")
    f.text(154,264,"New job",13,False,MUTED)

    block(f,278,286,218,90,"Saved-report access",
          ("Existing measures and PDF","Local Amoeba explanations","No new inference"),EEG)
    f.path("M385 251 V286",start=True)

    block(f,526,286,232,76,"Amoeba general chat",
          ("Separate assistant route","No saved-report measurements"),COG)
    f.path("M644 251 V286",start=True)
    block(f,802,296,180,53,"Groq API",("General chat only",),COG)
    f.path("M758 323 H802",start=True)

    block(f,526,470,232,76,"Independent email worker",
          ("Reads delivery queue","Independent of science"),TEST)
    block(f,802,481,180,54,"Gmail API",("Authorized delivery",),TEST)
    f.path("M758 509 H802")

    block(f,802,198,180,70,"Turso database",
          ("Accounts and consent", "Reports and job state",))
    f.path("M758 225 H802",start=True)

    block(f,278,470,218,76,"Private file storage",
          ("Recordings, visual/PDF data","Frozen model artifact"),NEUTRAL)
    f.path("M387 470 V376")
    f.text(398,432,"Read files",13,False,MUTED)
    f.path("M256 509 H278",start=True)
    f.path("M302 470 V423 H256")
    f.path("M256 351 H267 V492 H278",start=True)
    f.text(308,453,"Load model",13,False,MUTED)
    f.path("M504 251 V456 H481 V470")
    f.text(469,445,"Upload",13,False,MUTED)

    # Worker database traffic joins an explicitly bidirectional shared bus.
    f.path("M892 268 V272 H781 V567 H166 V546",arrow=False,dashed=True)
    f.path("M781 531 H758",arrow=False,dashed=True)
    f.path("M526 532 H510 V272 H142 V286",arrow=False,dashed=True)
    f.path("M510 272 H781",arrow=False,dashed=True)
    f.path("M459 286 V272",arrow=False,dashed=True)
    f.parts.append('<path d="M143 266V280 M385 266V280 M504 266V280 M644 266V280" stroke="#fff" stroke-width="5" fill="none"/>')
    f.path("M143 264 V282 M385 264 V282 M504 264 V282 M644 264 V282",arrow=False)

    f.text(18,608,"Solid: requests or artifact access (follow arrowheads). Dashed: shared database reads/writes.",14,False,MUTED)
    f.text(18,633,"The app queues science only for new jobs. Saved reports and local explanations read existing records and artifacts.",14,False,MUTED)
    f.save()


if __name__=="__main__":
    research()
    architecture()
    system()

