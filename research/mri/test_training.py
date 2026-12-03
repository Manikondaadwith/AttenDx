"""Synthetic-only checks; no HBN data, downloads or GPU required."""
import unittest

import numpy as np

import training


class TestFinalMRI(unittest.TestCase):
    def test_member_uses_selected_features_and_original_probability_blend(self):
        rng = np.random.default_rng(24)
        X = rng.uniform(.02, .65, size=(26, 340))
        Z = rng.normal(size=(26, 6))
        y = np.repeat([0, 1], 12)
        member=training._fit_member_numeric(X[:24], Z[:24], y)
        self.assertEqual(member["vb"]["sel"].shape, (256,))
        self.assertEqual(member["vb"]["model"].n_features_in_, 262)
        self.assertEqual(member["vm"].n_features_in_, 6)
        p = training.vbm_predict(member["vb"], X[24:], Z[24:])
        q = member["vm"].predict_proba(member["vs"].transform(Z[24:]))[:, 1]
        self.assertTrue(np.isfinite(p).all() and ((0 <= p) & (p <= 1)).all())
        self.assertTrue(np.isfinite(q).all() and ((0 <= q) & (q <= 1)).all())
        self.assertTrue(np.logical_and(.75*q+.25*p>=0,.75*q+.25*p<=1).all())

    def test_training_guard_rejects_holdout_exclusion_and_duplicate(self):
        # Synthetically generated, never read from any participant manifest.
        ids = ["NDAR"+f"{s:08d}" for s in range(1, 5)]
        split = training.FrozenSplit(frozenset([ids[0]]),frozenset([ids[1]]),frozenset([ids[2]]),
                                     frozenset([ids[1],ids[3]]),{ids[0]:1,ids[1]:0})
        self.assertEqual(split.validate_training([ids[0]], [1]),frozenset([ids[0]]))
        for candidate in (([ids[0]],[0]),([ids[1]],[0]),([ids[2]],[0]),([ids[3]],[0]),([ids[0],ids[0]],[1,1])):
            with self.assertRaises(ValueError):
                split.validate_training(*candidate)


if __name__ == "__main__":
    unittest.main()
