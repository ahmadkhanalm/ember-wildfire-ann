"""Regression checks for model input handling and locked tier boundaries."""
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from backend.inference import Ensemble


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        default = Path(__file__).resolve().parents[1] / "data/demo"
        cls.data = Path(os.environ.get("EMBER_TEST_DATA", default)).resolve()
        cls.model = Ensemble(cls.data)
        source = pq.ParquetFile(cls.data / "features_v2.parquet")
        cls.sample = next(source.iter_batches(batch_size=12)).to_pandas()

    def test_corrupt_lock_fails_before_loading_weights(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "manifest.json").write_bytes((self.data / "manifest.json").read_bytes())
            (folder / "lock.json").write_bytes(b"{}")
            with self.assertRaisesRegex(RuntimeError, "lock.json"):
                Ensemble(folder)

    def test_unknown_embeddings_rejected(self):
        for column in ["state", "cell_id"]:
            with self.subTest(column=column):
                wrong = self.sample.assign(**{column: "unknown"})
                with self.assertRaises(ValueError):
                    self.model.predict(wrong)

    def test_column_order_and_outcomes_cannot_change_predictions(self):
        baseline = self.model.predict(self.sample)
        altered = self.sample.iloc[:, ::-1].assign(target=1, prob=0.5, actual=0)
        np.testing.assert_array_equal(self.model.predict(altered), baseline)

    def test_tiers_use_exact_unrounded_boundaries(self):
        low, high = self.model.band
        self.assertEqual(self.model.tier(np.nextafter(low, 0.0)), "LOW")
        self.assertEqual(self.model.tier(low), "WATCH")
        self.assertEqual(self.model.tier(np.nextafter(high, 0.0)), "WATCH")
        self.assertEqual(self.model.tier(high), "HIGH")
