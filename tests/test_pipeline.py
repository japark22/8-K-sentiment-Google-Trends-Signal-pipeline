"""Offline tests for the daily pipeline's failure handling. No network.

Run with:  python -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import csv
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "code"))

import config  # noqa: E402
import utils  # noqa: E402
import compute_ic  # noqa: E402
import fetch_prices  # noqa: E402
import run_pipeline  # noqa: E402

PATHS = ("DATA_DIR", "PRICES_DIR", "FILINGS_DIR", "TRENDS_DIR", "SIGNALS_DIR", "RESULTS_DIR",
         "REPORTS_DIR", "RUN_LOG_CSV", "IC_HISTORY_CSV", "SEC_CONTACT_EMAIL")


class Sandbox(unittest.TestCase):
    """Point every path in config at a temporary folder for the test."""

    def setUp(self):
        self._saved = {k: getattr(config, k) for k in PATHS}
        self._sleep, self._argv = fetch_prices.time.sleep, sys.argv
        root = Path(tempfile.mkdtemp())
        config.DATA_DIR = root / "data"
        config.PRICES_DIR = config.DATA_DIR / "prices"
        config.FILINGS_DIR = config.DATA_DIR / "filings_8k"
        config.TRENDS_DIR = config.DATA_DIR / "trends"
        config.SIGNALS_DIR = root / "signals"
        config.RESULTS_DIR = root / "results"
        config.REPORTS_DIR = root / "reports"
        config.RUN_LOG_CSV = config.RESULTS_DIR / "run_log.csv"
        config.IC_HISTORY_CSV = config.RESULTS_DIR / "ic_history.csv"
        fetch_prices.time.sleep = lambda s: None
        utils.ensure_dirs()

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(config, k, v)
        fetch_prices.time.sleep, sys.argv = self._sleep, self._argv
        sys.modules.pop("yfinance", None)

    def log(self):
        with open(config.RUN_LOG_CSV, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))


def fake_yfinance(answer):
    """A stand-in for yfinance: `answer(batch)` returns (frame, errors)."""
    mod = types.ModuleType("yfinance")
    mod.shared = types.SimpleNamespace(_ERRORS={})
    mod.calls = []

    def download(batch, **kw):
        mod.calls.append(list(batch))
        frame, errors = answer(batch)
        mod.shared._ERRORS = errors
        return frame

    mod.download = download
    sys.modules["yfinance"] = mod
    return mod


def bars(tickers):
    idx = pd.to_datetime(["2026-12-07", "2026-12-08"])
    cols = pd.MultiIndex.from_product([tickers, ["Open", "High", "Low", "Close", "Volume"]])
    return pd.DataFrame([[10, 11, 9, 10.5, 100] * len(tickers),
                         [10.5, 12, 10, 11.5, 120] * len(tickers)], index=idx, columns=cols)


class Prices(Sandbox):
    def test_a_refusal_is_not_called_missing_data(self):
        self.assertTrue(fetch_prices.refused({"AAPL": "YFRateLimitError('Too Many Requests. Rate limited.')"}))
        self.assertTrue(fetch_prices.refused({"x": "HTTP 429"}))
        self.assertFalse(fetch_prices.refused({"ZZZZ": "possibly delisted; no price data found"}))
        self.assertFalse(fetch_prices.refused({}))

    def test_refused_source_stops_the_stage_and_says_why(self):
        tickers = [f"T{i:03d}" for i in range(230)]           # five batches
        yf = fake_yfinance(lambda b: (pd.DataFrame(), {t: "Too Many Requests. Rate limited." for t in b}))
        n_ok, n_rows = fetch_prices.run(None, tickers)
        self.assertEqual((n_ok, n_rows), (0, 0))
        # two batches, each tried MAX_RETRIES times, then no more asking
        self.assertEqual(len(yf.calls), 2 * config.MAX_RETRIES)
        rows = self.log()
        batch_rows = [r for r in rows if r["stage"] == "fetch_prices_batch"]
        self.assertEqual(len(batch_rows), 2)
        self.assertTrue(all("rate limited" in r["error_summary"] for r in batch_rows))
        self.assertFalse(any("insufficient data" in r["error_summary"] for r in rows))
        final = rows[-1]
        self.assertEqual((final["stage"], final["status"]), ("fetch_prices", "failed"))
        self.assertIn("stopped after batch 1", final["error_summary"])
        self.assertIn("130 tickers not attempted", final["error_summary"])
        self.assertIn("230 failed", final["error_summary"])

    def test_a_transient_failure_is_retried_and_missing_names_are_reported(self):
        state = {"n": 0}

        def answer(batch):
            state["n"] += 1
            if state["n"] == 1:
                return pd.DataFrame(), {}                      # empty once, then fine
            return bars([t for t in batch if t != "GONE"]), {"GONE": "no price data found"}

        yf = fake_yfinance(answer)
        n_ok, n_rows = fetch_prices.run(None, ["AAA", "BBB", "GONE"])
        self.assertEqual((n_ok, n_rows, len(yf.calls)), (2, 4, 2))
        self.assertTrue((config.PRICES_DIR / "AAA.csv").exists())
        rows = self.log()
        gone = [r for r in rows if r["stage"] == "fetch_prices_ticker"]
        self.assertEqual(len(gone), 1)
        self.assertIn("GONE: insufficient data (no rows)", gone[0]["error_summary"])
        self.assertEqual(rows[-1]["status"], "partial")
        self.assertNotIn("stopped", rows[-1]["error_summary"])


class RunState(Sandbox):
    def test_first_run_is_read_from_the_data_folders(self):
        utils.log_run("run_start", "success", 0, "someone else's history")
        self.assertTrue(utils.run_log_has_real_data())
        self.assertFalse(utils.raw_data_on_disk())             # the log does not count
        (config.PRICES_DIR / "AAPL.csv").write_text("date,close\n", encoding="utf-8")
        self.assertTrue(utils.raw_data_on_disk())

    def test_this_runs_failures_reach_the_closing_summary(self):
        utils.log_run("fetch_prices", "failed", 0, "old failure from an earlier run")
        rows = self.log()
        rows[0]["run_time"] = "2026-01-01T00:00:00Z"
        with open(config.RUN_LOG_CSV, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        start = utils.utcnow_iso()
        self.assertEqual(utils.failures_since(start), [])
        self.assertFalse(any("This run" in w for w in run_pipeline.self_checks(start)))
        utils.log_run("fetch_prices_batch", "failed", 0, "batch 0: " + fetch_prices.REFUSED)
        utils.log_run("fetch_prices", "failed", 0, "0/503 tickers")
        warnings = [w for w in run_pipeline.self_checks(start) if "This run" in w]
        self.assertEqual(len(warnings), 2)
        self.assertIn("rate limited", warnings[0])

    def _main(self, *argv):
        sys.argv = ["run_pipeline.py", *argv]
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                run_pipeline.main()
        return cm.exception.code, err.getvalue()

    def test_a_misspelt_stage_stops_the_run(self):
        code, err = self._main("--only", "sentimnet")
        self.assertEqual(code, 2)
        self.assertIn("unknown stage 'sentimnet'", err)
        self.assertFalse(config.RUN_LOG_CSV.exists())          # nothing ran, nothing logged

    def test_missing_sec_contact_is_named_before_anything_is_fetched(self):
        config.SEC_CONTACT_EMAIL = ""
        code, _ = self._main()
        self.assertIn("SEC_CONTACT_EMAIL is not set", str(code))
        self.assertIn("403", str(code))
        self.assertFalse(config.RUN_LOG_CSV.exists())


class History(Sandbox):
    def test_no_observations_means_no_history_rows(self):
        with open(config.SIGNALS_DIR / "sentiment.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ticker", "accession", "accepted_datetime", "filing_date", "tone",
                        "n_pos", "n_neg", "n_words"])
            w.writerow(["AAPL", "0000320193-26-000001", "2026-10-29T20:30:00.000Z", "2026-10-29",
                        "0.2", 30, 20, 4000])
        with contextlib.redirect_stdout(io.StringIO()):
            results = compute_ic.run()                          # no price files at all
        self.assertEqual({h: results[h]["n"] for h in results}, {1: 0, 3: 0, 5: 0})
        with open(config.IC_HISTORY_CSV, newline="", encoding="utf-8") as f:
            self.assertEqual(list(csv.DictReader(f)), [])
        last = self.log()[-1]
        self.assertEqual((last["stage"], last["status"]), ("compute_ic", "failed"))
        self.assertIn("nothing written to ic_history.csv", last["error_summary"])


if __name__ == "__main__":
    unittest.main()
