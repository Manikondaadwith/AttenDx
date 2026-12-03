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


def architecture():
    f = Figure("model-architecture", 720, 986, "Exact EEG residual network, MRI score blend, cognitive classifier ensemble, and frozen multimodal fusion and decision logic.")
    f.head(22, "A", "Resting-state EEG · one fitted member", EEG)
    f.box(15, 32, 690, 77, "37 eyes-closed spectral features → 74 model inputs",
          ("Fitted input scaling → median imputation and append 37 missingness indicators",
           "→ fitted output scaling; transformations learned on training data."), EEG)
    f.path("M360 109 V118 H157 V128")
    f.path("M360 118 H515 V128")
    f.box(15, 128, 284, 52, "Linear skip", ("Linear 74 → 1",), EEG)
    f.box(319, 128, 386, 52, "Nonlinear residual", ("Linear 74 → 8 → tanh → dropout 0.40 → linear 8 → 1",), EEG)
    f.path("M157 180 V221 H360 V230")
    f.path("M512 180 V189")
    f.box(319, 189, 386, 28, "Apply tanh to residual output, then × 0.25", scheme=EEG)
    f.path("M512 217 V221 H360", arrow=False)
    f.box(15, 230, 690, 30, "Add skip and scaled residual → sigmoid → mean over 8 EEG members", scheme=EEG)
    f.label(15, 280, "Dropout is active only during training; inference uses the frozen network in evaluation mode.")

    f.head(308, "B", "Structural MRI · one fitted member", MRI)
    f.box(15, 319, 423, 77, "T1-weighted MRI → DeepMRIPrep",
          ("Normalized, modulated gray matter; 8 mm smoothing.",
           "113 × 137 × 113 grid, stride 2 → 224,181 voxels."), MRI)
    f.box(461, 319, 244, 77, "Six covariates",
          ("Age, age², sex, two acquisition", "flags and log intracranial volume"), MRI)
    f.path("M226 396 V413")
    f.path("M582 396 V404 H408 V413")
    f.path("M582 396 V413")
    f.box(15, 413, 423, 87, "Voxel-plus-metadata logistic regression",
          ("Fitted mask, nuisance adjustment and Welch selection.",
           "256 voxels: scale, clip to ±6 and multiply by 0.35.",
           "Join scaled covariates; use frozen fitted transforms."), MRI)
    f.box(461, 413, 244, 87, "Metadata-only model",
          ("Logistic regression on six", "covariates; own fitted scaler."), MRI)
    f.path("M226 500 V509 H360 V518")
    f.path("M582 500 V509 H360", arrow=False)
    f.box(15, 518, 690, 30, "Blend 75% metadata-only + 25% voxel-plus-metadata → mean over 8 MRI members", scheme=MRI)

    f.head(577, "C", "Cognitive performance · one fit per classifier", COG)
    f.box(15, 587, 421, 85, "Original SAAT outcomes and hit reaction times",
          ("Empirical Bayesian shrinkage → five impulsivity features.",
           "Fitted clipping, age normalization and scaling for SAAT.",
           "Use each member’s fitted transforms."), COG)
    f.box(461, 587, 244, 85, "Original NIH measures",
          ("Flanker and Card Sort scores;", "fitted clipping and scaling;", "not browser-task estimates."), COG)
    f.path("M225 672 V680 H177 V687")
    f.path("M225 680 H537 V687")
    f.path("M583 672 V687")
    f.box(15, 687, 327, 56, "Five-input balanced logistic regression", ("SAAT features only → mean of 8 scores",), COG)
    f.box(360, 687, 345, 56, "Regularized discriminant analysis", ("7 inputs: 5 SAAT + 2 NIH → mean of 8 scores",), COG)
    f.path("M178 743 V753 H360 V762")
    f.path("M532 743 V753 H360", arrow=False)
    f.box(15, 762, 690, 30, "Average the two classifier means → one cognitive modality score", scheme=COG)

    f.head(821, "D", "Score-level fusion, calibration and classification")
    f.box(15, 832, 690, 73, "EEG (A) + MRI (B) + cognition (C) → learned shrinkage-weighted late fusion",
          ("Clip scores pᵢ to [10⁻⁵, 1 − 10⁻⁵]; fuse Σwᵢpᵢ, with Σwᵢ = 1 and wᵢ ≥ 0.05.",
           "Frozen head standardization → frozen calibrator normalization → positive-slope sigmoid."))
    f.path("M360 905 V913")
    f.box(15, 913, 690, 33, "Cutoff 0.8233600276082677 → ADHD-associated or NoDX-associated classification")
    f.label(15, 967, "At an exact tie, classify ADHD if the head-standardized score is ≥ −0.5979124618052899.")
    f.save()


def system():
    f = Figure("system-architecture", 720, 730, "AttenDx deployment boundaries and paths for application services, persistence, scientific inference, reports, and external integrations.")
    f.band(14, 14, 524, 153, "Vercel deployment")
    f.band(14, 184, 524, 508, "Private Hugging Face Space")
    f.text(554, 202, "Managed services", 15, True, MUTED)
    f.box(30, 42, 492, 48, "Presentation · React application built with Vite",
          ("Assessment pages, report views, settings and the Amoeba panel",))
    f.path("M276 90 V105")
    f.box(30, 105, 492, 48, "Gateway · Node.js API functions",
          ("Forward authenticated application requests to the private Space.",))
    f.path("M276 153 V213")
    f.box(30, 213, 492, 69, "Application · FastAPI",
          ("Authenticate, validate, authorize, record consent and orchestrate jobs.",
           "Route saved report reads, standalone assessments and general chat."))
    f.path("M176 282 V322")
    f.path("M441 282 V322")
    f.box(30, 322, 292, 92, "Scientific processing",
          ("Report worker: EEG on CPU,", "DeepMRIPrep on ZeroGPU,", "and cognitive feature engineering."), MRI)
    f.box(360, 322, 162, 92, "General chat",
          ("General assistance;", "private reports stay", "inside AttenDx."), COG)
    f.path("M522 366 H554", start=True)
    f.box(554, 341, 151, 51, "Groq API", ("General chat only",), COG)
    f.path("M176 414 V432")
    f.box(30, 432, 292, 69, "Inference · frozen AMFN",
          ("Classifiers → ensemble means → fusion;", "calibrate and apply frozen decision rule."), MRI)
    f.path("M176 501 V519")
    f.box(30, 519, 292, 88, "Reporting",
          ("Construct report, visuals and PDF;", "serve saved views and PDFs;", "answer saved-report questions locally."), EEG)
    f.path("M45 282 V303 H23 V561 H30", start=True)
    f.box(360, 519, 162, 88, "Email worker",
          ("Reads mail jobs;", "updates status; runs", "separate from science."), TEST)
    f.path("M522 565 H554")
    f.box(554, 539, 151, 52, "Gmail API", ("Authorized delivery",), TEST)
    f.box(554, 226, 151, 68, "Turso",
          ("Users, jobs, reports,", "and delivery state"))
    f.path("M522 248 H554", start=True)
    f.path("M343 310 H546 V275 H554", arrow=False, dashed=True)
    f.path("M323 339 H343 V310", arrow=False, dashed=True)
    f.path("M322 534 H343 V339", arrow=False, dashed=True)
    f.path("M441 519 V506 H343", arrow=False, dashed=True)
    f.parts.append('<path d="M441 304V316" stroke="#fff" stroke-width="5" fill="none"/>')
    f.path("M441 303 V317", arrow=False)
    f.box(30, 633, 492, 46, "Persistence · private artifact storage",
          ("Uploads, generated signal and image artifacts",))
    f.path("M322 398 H333 V620 H323 V633", start=True)
    f.path("M176 633 V607")
    f.label(183, 624, "Read")
    f.path("M89 282 V292 H18 V651 H30")
    f.label(15, 716, "Dashed links: bidirectional database I/O. Double arrows: request/reply or read/write.")
    f.save()


if __name__ == "__main__":
    research()
    architecture()
    system()
