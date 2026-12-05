"""Synthetic renderer layout and recorded-value regressions, no production data."""
import copy
from io import BytesIO
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

from report_pdf import render_pdf

DATE = "2026-01-01T14:22:08+00:00"


def imported():
    return {
        "report_type":"amfn_model3", "session_id":"DEMO-ANALYSIS-01", "participant_id":"DEMO-01",
        "participant_name":"Synthetic Participant Example With a Deliberately Long Display Name Across Several Words",
        "decision":"NoDX", "score":.6194288, "threshold":.8233600276082677,
        "scientific_qc":{"eeg":{"eyes_closed_clean_seconds":66.2,"eyes_closed_valid_intervals":10,
                                 "finite_features":35,"features":37},
                         "mri":{"tiv_cm3":1328.4,"affine_loss":.0032,"warp_mse":.0024,"visual_registration_review":"not_performed"}},
        "modality_compatibility":{"eeg":"compatible","mri":"compatible","behavior":"compatible"},
        "visualizations":{"eeg":True,"mri":{"original":{"shape":[93,117,73],"spacing":[1,1,1]},
                                           "gray":{"shape":[73,87,63],"spacing":[1.5,1.5,1.5]}}},
        "contributions":{"values":{"eeg":.10,"mri":-.13,"cognition":0}},
        "cognition":{"attention":{"sustained":{"hit_rate":.75,"false_alarm_rate":.10,"median_reaction_time":344.0},
                                  "impulsive":{"hit_rate":.62,"false_alarm_rate":0,"median_reaction_time":390.5}},
                     "time_unit":"source units (consistent with ms)",
                     "focus":{"metrics":[["NIH7 Flanker score","87"],["Accuracy","Not recorded in source"],["Source","Original HBN NIH Toolbox"]]},
                     "flexibility":{"metrics":[["NIH7 Card Sort score","104"],["Omissions","Not measured"]]}},
        "behavior_score_provenance":{"kind":"original_hbn_nih7"},
        "limitations":["Research use only. The score is a frozen-model output and does not establish a clinical diagnosis.",
                       "MRI numerical QC does not include visual registration review.",
                       "Original HBN cognitive measurements matched by participant ID. Assessment date, acquisition age and same-visit association are unverified."]
    }


def standalone():
    return {
        "report_type":"cognitive","session_id":"DEMO-COGNITIVE",
        "behavioral":{"quality":{"valid_trials":80,"interrupted_trials":0},
                      "saat":{"conditions":{"sustained_attention":{"hitRate":.92,"hits":23,"targets":25,
                                                                  "omissions":2,"medianReactionTimeMs":408,
                                                                  "signalDetection":{"dPrime":1.93}},
                                            "inhibitory_control":{"hitRate":.84,"hits":21,"targets":25,
                                                                  "falseAlarms":0,"medianReactionTimeMs":379}}},
                      "tasks":[{"name":"Flanker","accuracy":.88,"scored_trial_count":24,"omission_count":0,
                                "median_correct_rt_ms":509,"congruency_rt_cost_ms":0},
                               {"name":"Card Sort","accuracy":1.0,"switch_accuracy":1.0,"perseverative_error_count":0,
                                "median_correct_rt_ms":621}]}}


def fixture_images(folder):
    freq = [i/2 for i in range(1, 91)]
    psd = [10**((-6-17*math.log10(f+1)+8*math.exp(-((f-10)/2.5)**2) + 1.4*math.sin(f*1.8))/10) for f in freq]
    (folder/"eeg.json").write_text(json.dumps({"frequencies":freq,"conditions":{"EC":{"E19":{"psd":psd,
        "relative":{"delta":.31,"theta":.17,"alpha":.36,"beta":.16}}}}}))
    def read_slice(directory, spec, mode, plane, index, points=None):
        # Synthetic demo images only; no attempt to simulate clinical anatomy.
        x, y, z = spec["shape"]
        if directory != folder or plane != "axial" or index != z//2 or points != []:
            raise ValueError("Renderer must use the recorded slice descriptor")
        image = Image.new("L",(x,y))
        values=[]
        for j in range(y):
            for i in range(x):
                dx,dy=(i-x/2)/x,(j-y/2)/y
                rr=(dx/.39)**2+(dy/.42)**2
                value = int(20+max(0, 180*(1-abs(rr-.55)))*(.83+.17*math.cos(i*j/100)))
                values.append(value if rr <= 1 else 5)
        image.putdata(values)
        return image,None
    return SimpleNamespace(slice_image=read_slice)


def pages(pdf):
    return [page.extract_text() for page in PdfReader(BytesIO(pdf)).pages]


class RendererTests(unittest.TestCase):
    def test_imported_full_report_has_two_full_sections_and_saved_measurements(self):
        original=imported()
        copy_before=copy.deepcopy(original)
        with TemporaryDirectory() as d:
            folder=Path(d)
            with patch.dict(sys.modules, {"report_visual_api":fixture_images(folder)}):
                result=render_pdf(original,DATE,"DEMO-REPORT-01",folder)
        p1,p2=pages(result)
        for x in ("ADHD pattern not identified","0.6194","0.8234","Power spectral density",
                  "Frequency (Hz)","E19","Eyes closed","66.2 seconds","Page 1","0.000"):
            self.assertIn(x,p1)
        self.assertRegex(p1,r"(?m)^-[1-9][0-9]$")
        for x in ("MRI Analysis","Native T1","Standardized gray matter","1328.4","Cognitive Performance",
                  "Focus and Interference Control","Cognitive Flexibility","Standardized Score",
                  "87","104","0.0%","source units","same-visit","Page 2"):
            self.assertIn(x,p2)
        self.assertNotIn("Not recorded in source",p2)
        self.assertNotIn("NIH7",p2)
        self.assertNotIn("390.5 ms",p2)
        self.assertEqual(original,copy_before)

    def test_standalone_shows_browser_detail_and_no_unrecorded_placeholders(self):
        result = render_pdf(standalone(),DATE,"DEMO-COGNITIVE-REPORT")
        p1, = pages(result)
        for x in ("Target Detection Rate","Hits / Targets","379 ms","Focus and Interference Control",
                  "Cognitive Flexibility","Interference time difference","0 ms","Omissions",
                  "does not include an ADHD classification"):
            self.assertIn(x,p1)
        self.assertNotIn("Unavailable",p1)
        self.assertNotIn("Standardized Score",p1)

    def test_partial_without_visuals_or_optional_rows_uses_one_page(self):
        report=imported()
        report["score"]=0
        report["scientific_qc"]={}
        report["cognition"]={"focus":{"metrics":[["Accuracy",None],["Experimental score",0]]}}
        report["visualizations"]={}
        report.pop("contributions")
        text,=pages(render_pdf(report,DATE,"DEMO-REPORT-02"))
        self.assertIn("0.0000",text)
        self.assertIn("Experimental score",text)
        self.assertNotIn("Accuracy",text)
        self.assertNotIn("MRI Analysis",text)
        self.assertNotIn("EEG Analysis",text)

    def test_marked_browser_proxy_does_not_become_imported_score(self):
        report=imported()
        report["experimental_demo"]=True
        report["behavior_score_provenance"]={
            "kind":"browser_task_proxy_v1","metrics":{"flanker":{"median_ms":425,"trials":20},"card_sort":{"trials":24}}
        }
        report["cognition"]={"time_unit":"browser ms",
                             "attention":{"impulsive":{"median_reaction_time":0}},
                             "focus":{"metrics":[["Standardized feature proxy",0]]}}
        text="\n".join(pages(render_pdf(report,DATE,"DEMO-REPORT-03")))
        self.assertIn("Experimental Score Estimate",text)
        self.assertIn("Browser assessments were used",text)
        self.assertIn("0.0 ms",text)
        self.assertIn("425 ms",text)
        self.assertIn("Recorded Trials",text)
        self.assertNotIn("Standardized Score",text)

    def test_saved_svg_unreadable_preserves_metrics_without_fake_graph(self):
        report = imported()
        with TemporaryDirectory() as d:
            p=Path(d)
            (p/"eeg.json").write_text('{"malformed":[]}')
            result=render_pdf(report,DATE,"DEMO-REPORT-04",p)
        text="\n".join(pages(result))
        self.assertIn("66.2 seconds",text)
        self.assertIn("1328.4",text)
        self.assertNotIn("Power spectral density",text)
        self.assertNotIn("Standardized gray matter",text)


def make_samples(folder):
    folder.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory() as d:
        source=Path(d)
        with patch.dict(sys.modules,{"report_visual_api":fixture_images(source)}):
            (folder/"multimodal-synthetic.pdf").write_bytes(render_pdf(imported(),DATE,"DEMO-REPORT-01",source))
    (folder/"cognitive-synthetic.pdf").write_bytes(render_pdf(standalone(),DATE,"DEMO-COGNITIVE-REPORT"))


if __name__ == "__main__":
    unittest.main()
