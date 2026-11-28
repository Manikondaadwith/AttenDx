"""Run the private historical head regression with python -m amfn.verify."""
import time
import pandas as pd
import numpy as np
from .model import ROOT, RAW_THRESHOLD, THRESHOLD, decisions, fusion, load_model


def verify():
    start = time.perf_counter()
    load_model()
    print(f"Frozen model loaded in {time.perf_counter()-start:.3f}s")
    rows = pd.read_csv(ROOT / "parity/model3_head_fixture.csv", float_precision="round_trip")
    _, score, margin, decision = fusion(rows)
    np.testing.assert_equal(len(rows), 80)
    np.testing.assert_array_equal(decision, rows.expected_decision.to_numpy(bool))
    np.testing.assert_array_equal(rows.expected_threshold.to_numpy(), np.full(len(rows), THRESHOLD))
    np.testing.assert_allclose(score, rows.expected_score, atol=2e-14, rtol=0)
    np.testing.assert_allclose(margin, rows.expected_margin, atol=2e-14, rtol=0)
    print("80 decisions matched. Maximum absolute score error:", max(abs(score-rows.expected_score)))
    print("Maximum absolute margin error:", max(abs(margin-rows.expected_margin)))
    tied_raw = np.array([np.nextafter(RAW_THRESHOLD, -np.inf), RAW_THRESHOLD, np.nextafter(RAW_THRESHOLD, np.inf)])
    tie_margins, tie_decisions = decisions(np.full(3, THRESHOLD), tied_raw)
    np.testing.assert_array_equal(tie_decisions, [False, True, True])
    np.testing.assert_array_equal(tie_margins, [-np.finfo(float).eps, 0, 0])
    print("Calibrated threshold ties obey the original raw threshold.")


if __name__ == "__main__":
    verify()
