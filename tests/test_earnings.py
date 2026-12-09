"""Offline tests for the earnings-release track. No network, no real data.

Run with:  python -m unittest discover -s tests
"""
from __future__ import annotations

import datetime as dt
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "code"))

import config  # noqa: E402
import earnings_history as H  # noqa: E402
import earnings_tone as T  # noqa: E402


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _block(rows):
    """Columnar EDGAR block from (form, date, accepted, accession, items) rows."""
    return {"form": [r[0] for r in rows], "filingDate": [r[1] for r in rows],
            "acceptanceDateTime": [r[2] for r in rows],
            "accessionNumber": [r[3] for r in rows], "items": [r[4] for r in rows]}


def _weekdays(start: dt.date, n: int) -> list[dt.date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


class Listing(unittest.TestCase):
    def test_has_item_is_exact(self):
        self.assertTrue(H.has_item("2.02,9.01"))
        self.assertTrue(H.has_item("7.01, 2.02"))
        self.assertFalse(H.has_item("12.02,9.01"))
        self.assertFalse(H.has_item("5.02"))
        self.assertFalse(H.has_item(""))

    def test_block_filter(self):
        block = _block([
            ("8-K", "2024-04-12", "2024-04-12T10:45:00.000Z", "a-1", "2.02,9.01"),
            ("8-K/A", "2024-04-15", "2024-04-15T20:00:00.000Z", "a-2", "2.02"),
            ("8-K", "2024-05-01", "2024-05-01T20:00:00.000Z", "a-3", "5.02"),
            ("8-K", "2018-10-12", "2018-10-12T10:45:00.000Z", "a-4", "2.02"),
            ("424B2", "2024-04-12", "2024-04-12T10:00:00.000Z", "a-5", ""),
        ])
        got = H.earnings_filings(block, dt.date(2019, 1, 1))
        self.assertEqual([g["accession"] for g in got], ["a-1"])
        self.assertEqual(got[0]["accepted_utc"], "2024-04-12T10:45:00.000Z")

    def test_older_pages_are_read_only_when_needed(self):
        recent = _block([
            ("8-K", "2026-10-13", "2026-10-13T10:30:38.000Z", "r-1", "2.02,9.01"),
            ("424B2", "2025-12-09", "2025-12-09T10:00:00.000Z", "r-0", ""),
        ])
        pages = {
            "p-001.json": _block([
                ("8-K", "2025-10-14", "2025-10-14T10:30:00.000Z", "p-1", "2.02,9.01"),
                ("8-K", "2026-10-13", "2026-10-13T10:30:38.000Z", "r-1", "2.02,9.01")]),
            "p-002.json": _block([
                ("8-K", "2019-04-12", "2019-04-12T10:45:00.000Z", "p-2", "2.02")]),
            "p-003.json": _block([
                ("8-K", "2017-04-13", "2017-04-13T10:45:00.000Z", "p-3", "2.02")]),
        }
        files = [{"name": "p-001.json", "filingFrom": "2025-01-02", "filingTo": "2025-12-08"},
                 {"name": "p-002.json", "filingFrom": "2019-01-02", "filingTo": "2024-12-31"},
                 {"name": "p-003.json", "filingFrom": "2010-01-04", "filingTo": "2018-12-31"}]
        asked = []

        def get(session, url, **kw):
            asked.append(url.rsplit("/", 1)[-1])
            if url.endswith("CIK0000000001.json"):
                return _Resp({"filings": {"recent": recent, "files": files}})
            return _Resp(pages[url.rsplit("/", 1)[-1]])

        rows, n_pages = H.list_filings(None, "0000000001", dt.date(2019, 1, 1), get=get)
        self.assertEqual([r["accession"] for r in rows], ["p-2", "p-1", "r-1"])
        self.assertEqual(n_pages, 2)
        self.assertNotIn("p-003.json", asked)

        asked.clear()
        rows, n_pages = H.list_filings(None, "0000000001", dt.date(2026, 6, 1), get=get)
        self.assertEqual([r["accession"] for r in rows], ["r-1"])
        self.assertEqual((n_pages, asked), (0, ["CIK0000000001.json"]))


class Timing(unittest.TestCase):
    def test_edgar_stamp_is_utc(self):
        # The two filings checked by hand against EDGAR's index pages.
        summer = T.to_eastern("2026-07-14T10:30:38.000Z")
        winter = T.to_eastern("2026-12-07T21:16:23.000Z")
        self.assertEqual(summer.strftime("%Y-%m-%d %H:%M:%S"), "2026-07-14 06:30:38")
        self.assertEqual(winter.strftime("%Y-%m-%d %H:%M:%S"), "2026-12-07 16:16:23")
        late = T.to_eastern("2026-03-03T01:05:00.000Z")
        self.assertEqual(late.strftime("%Y-%m-%d %H:%M"), "2026-03-02 20:05")
        self.assertIsNone(T.to_eastern(""))
        self.assertIsNone(T.to_eastern("not a time"))

    def test_entry_bar(self):
        # Mon 2024-07-01 .. Fri 2024-07-12 without Thu 2024-07-04 (holiday)
        dates = [d for d in _weekdays(dt.date(2024, 7, 1), 10) if d != dt.date(2024, 7, 4)]

        def at(y, m, d, hh, mm):
            return dt.datetime(y, m, d, hh, mm, tzinfo=T.NY)

        idx = {d: i for i, d in enumerate(dates)}
        self.assertEqual(T.entry_index(dates, at(2024, 7, 2, 6, 45)), idx[dt.date(2024, 7, 2)])
        self.assertEqual(T.entry_index(dates, at(2024, 7, 2, 9, 0)), idx[dt.date(2024, 7, 3)])
        self.assertEqual(T.entry_index(dates, at(2024, 7, 2, 11, 0)), idx[dt.date(2024, 7, 3)])
        self.assertEqual(T.entry_index(dates, at(2024, 7, 2, 16, 5)), idx[dt.date(2024, 7, 3)])
        # holiday morning and the weekend both wait for the next session
        self.assertEqual(T.entry_index(dates, at(2024, 7, 4, 7, 0)), idx[dt.date(2024, 7, 5)])
        self.assertEqual(T.entry_index(dates, at(2024, 7, 6, 10, 0)), idx[dt.date(2024, 7, 8)])
        # nothing after the last bar, and no bar within a week
        self.assertIsNone(T.entry_index(dates, at(2024, 7, 12, 17, 0)))
        self.assertIsNone(T.entry_index(dates, at(2024, 6, 20, 17, 0)))

    def test_returns_start_at_the_entry_open(self):
        dates = _weekdays(dt.date(2024, 7, 8), 8)
        opens = [100.0, 102.0, 110.0, 111.0, 112.0, 113.0, 114.0, 115.0]
        closes = [101.0, 103.0, 121.0, 122.0, 123.0, 124.0, 125.0, 126.0]

        def loader(tk):
            return dates, opens, closes

        def rel(acc, when):
            return {"ticker": "AAA", "accession": acc, "accepted_et": when,
                    "tone": 0.1, "tone_surprise": None}

        after_close = rel("x", dt.datetime(2024, 7, 9, 16, 30, tzinfo=T.NY))
        pre_open = rel("y", dt.datetime(2024, 7, 10, 7, 0, tzinfo=T.NY))
        intraday = rel("z", dt.datetime(2024, 7, 9, 12, 0, tzinfo=T.NY))
        ev = {e["accession"]: e for e in T.build_events([after_close, pre_open, intraday],
                                                         loader)}
        for key in ("x", "y", "z"):
            self.assertEqual(ev[key]["entry_date"], dt.date(2024, 7, 10))
            self.assertAlmostEqual(ev[key]["fwd_1d"], 121.0 / 110.0 - 1)
            self.assertAlmostEqual(ev[key]["fwd_3d"], 123.0 / 110.0 - 1)
            self.assertAlmostEqual(ev[key]["fwd_5d"], 125.0 / 110.0 - 1)
        self.assertAlmostEqual(ev["x"]["gap"], 110.0 / 103.0 - 1)
        self.assertAlmostEqual(ev["y"]["gap"], 110.0 / 103.0 - 1)
        self.assertIsNone(ev["z"]["gap"])        # the previous close came after it
        self.assertTrue(ev["y"]["same_day"])
        self.assertFalse(ev["x"]["same_day"])

        late = rel("w", dt.datetime(2024, 7, 16, 7, 0, tzinfo=T.NY))
        got = T.build_events([late], loader)[0]
        self.assertAlmostEqual(got["fwd_1d"], 125.0 / 114.0 - 1)
        self.assertIsNone(got["fwd_3d"])         # runs past the data: never guessed


class Surprise(unittest.TestCase):
    def _row(self, acc, stamp, tone, n_pos=30, n_neg=10, status="ok", tk="AAA"):
        return {"ticker": tk, "accession": acc, "accepted_utc": stamp, "status": status,
                "n_pos": n_pos, "n_neg": n_neg, "tone": tone}

    def test_uses_only_earlier_releases(self):
        tones = [0.10, 0.20, 0.60, 0.00, 0.40, 0.80]
        rows = [self._row(f"a{i}", f"202{i}-02-01T12:00:00.000Z", t)
                for i, t in enumerate(tones)]
        rel = T.usable_releases(list(reversed(rows)))
        got = [r["tone_surprise"] for r in rel]
        self.assertIsNone(got[0])
        self.assertIsNone(got[1])
        self.assertAlmostEqual(got[2], 0.60 - 0.15)
        self.assertAlmostEqual(got[4], 0.40 - (0.10 + 0.20 + 0.60 + 0.00) / 4)
        self.assertAlmostEqual(got[5], 0.80 - (0.20 + 0.60 + 0.00 + 0.40) / 4)

    def test_filters(self):
        rows = [
            self._row("a", "2024-01-30T21:05:00.000Z", 0.5),
            self._row("b", "2024-01-30T21:30:00.000Z", -0.5),        # same NY day
            self._row("c", "2024-04-30T20:05:00.000Z", 0.2, n_pos=5, n_neg=4),
            self._row("d", "2024-07-30T20:05:00.000Z", "", status="no_text"),
            self._row("e", "", 0.3),
        ]
        self.assertEqual([r["accession"] for r in T.usable_releases(rows)], ["a"])


class Statistics(unittest.TestCase):
    def test_newey_west(self):
        rng = random.Random(3)
        iid = [rng.gauss(0, 1) for _ in range(400)]
        a = T.mean_test(iid, 0)
        self.assertAlmostEqual(a["se"] / a["se_nw"], (400 / 399) ** 0.5, places=6)
        ar, x = [], 0.0
        for _ in range(400):
            x = 0.7 * x + rng.gauss(0, 1)
            ar.append(x)
        b = T.mean_test(ar, 4)
        self.assertGreater(b["se_nw"], 1.3 * b["se"])
        # the decision statistic always rests on the larger standard error
        self.assertEqual(a["se_dec"], a["se"])
        self.assertEqual(b["se_dec"], b["se_nw"])
        self.assertAlmostEqual(b["t_dec"], b["mean"] / b["se_nw"])
        self.assertIsNone(T.mean_test([1.0, 2.0], 0)["t"])

    def test_tercile_spread(self):
        pairs = [(i, 0.01 * i) for i in range(9)]
        self.assertAlmostEqual(T.tercile_spread(pairs), 0.07 - 0.01)
        self.assertIsNone(T.tercile_spread([(1, 1), (2, 2)]))

    def _events(self, beta, n_dates=160, names=12, seed=5):
        rng = random.Random(seed)
        events = []
        for d in _weekdays(dt.date(2021, 1, 4), n_dates):
            market = rng.gauss(0, 0.02)          # common shock: must wash out
            for k in range(names):
                s = rng.gauss(0, 1)
                r = market + beta * 0.01 * s + rng.gauss(0, 0.02)
                ev = {"ticker": f"T{k}", "accession": f"{d}-{k}", "entry_date": d,
                      "accepted_et": dt.datetime.combine(d, dt.time(7, 0), tzinfo=T.NY),
                      "same_day": True, "tone": s, "tone_surprise": s, "gap": 0.0}
                for h in T.HORIZONS:
                    ev[f"fwd_{h}d"] = r
                events.append(ev)
        return events

    def test_planted_signal_is_found_and_noise_is_not(self):
        rows, _ = T.run_tests(self._events(beta=0.3), coverage=1.0)
        primary = next(r for r in rows if r["role"] == "primary")
        self.assertEqual(primary["verdict"], "positive")
        self.assertTrue(0.08 < primary["mean_ic"] < 0.22)
        self.assertGreater(primary["spread_bp"], 0)
        self.assertEqual(primary["n_dates"], 160)
        self.assertEqual(primary["nw_lags"], config.PRIMARY_HORIZON - 1)

        rows, _ = T.run_tests(self._events(beta=0.0), coverage=1.0)
        primary = next(r for r in rows if r["role"] == "primary")
        self.assertEqual(primary["verdict"], "null")
        self.assertLess(abs(primary["t_dec"]), T.critical_t())

    def test_an_implausibly_large_ic_is_flagged_not_celebrated(self):
        rows, _ = T.run_tests(self._events(beta=2.0), coverage=1.0)
        primary = next(r for r in rows if r["role"] == "primary")
        self.assertGreater(primary["mean_ic"], config.IC_LOOKAHEAD_THRESHOLD)
        self.assertEqual(primary["verdict"], "POSSIBLE_LOOKAHEAD")
        saved = config.RUN_LOG_CSV
        config.RUN_LOG_CSV = Path(tempfile.mkdtemp()) / "run_log.csv"
        try:
            text = T.build_report(rows, [], {
                "run_time": "t", "n_tone_rows": 0, "n_scored": 0, "first_filing": "n/a",
                "last_filing": "n/a", "n_complete": 0, "n_universe": 1, "coverage": 1.0,
                "n_releases": 0, "first_entry": "n/a", "last_entry": "n/a"})
        finally:
            config.RUN_LOG_CSV = saved
        self.assertIn("POSSIBLE LOOKAHEAD", text)
        self.assertIn("No verdict", text)

    def test_no_verdict_before_the_rules_allow_one(self):
        events = self._events(beta=0.3)
        rows, _ = T.run_tests(events, coverage=0.50)
        self.assertEqual(next(r for r in rows if r["role"] == "primary")["verdict"],
                         "interim")
        few = [e for e in events if e["entry_date"] < dt.date(2021, 2, 1)]
        rows, _ = T.run_tests(few, coverage=1.0)
        self.assertEqual(next(r for r in rows if r["role"] == "primary")["verdict"],
                         "insufficient data")
        thin = [e for e in events if e["ticker"] in ("T0", "T1", "T2")]
        rows, _ = T.run_tests(thin, coverage=1.0)
        self.assertEqual(next(r for r in rows if r["role"] == "primary")["n_dates"], 0)

    def test_threshold(self):
        self.assertAlmostEqual(T.critical_t(), 2.638, places=3)

    def test_report_is_built_from_the_rows(self):
        events = self._events(beta=0.0)
        rows, _ = T.run_tests(events, coverage=1.0)
        meta = {"run_time": "2026-12-09T00:00:00Z", "n_tone_rows": len(events),
                "n_scored": len(events), "first_filing": "2021-01-04",
                "last_filing": "2021-08-13", "n_complete": 500, "n_universe": 503,
                "coverage": 500 / 503, "n_releases": len(events),
                "first_entry": "2021-01-04", "last_entry": "2021-08-13"}
        saved = config.RUN_LOG_CSV
        config.RUN_LOG_CSV = Path(tempfile.mkdtemp()) / "run_log.csv"
        try:
            text = T.build_report(rows, events, meta)
        finally:
            config.RUN_LOG_CSV = saved
        self.assertIn("No effect at the pre-registered threshold", text)
        self.assertIn("|t| >= 2.64", text)
        self.assertNotIn("ATTENTION", text)


class Collection(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._saved = (H.TONE_CSV, H.STATE_CSV, config.RUN_LOG_CSV, H.time.sleep)
        H.TONE_CSV = self.tmp / "earnings_tone.csv"
        H.STATE_CSV = self.tmp / "earnings_backfill.csv"
        config.RUN_LOG_CSV = self.tmp / "run_log.csv"
        self.universe = [{"ticker": "AAA", "cik": "0000000001"},
                         {"ticker": "BBB", "cik": "0000000002"}]
        self.filings = {
            "0000000001": [{"accession": "a-1", "filing_date": "2020-01-20",
                            "accepted_utc": "2020-01-20T21:05:00.000Z", "items": "2.02"},
                           {"accession": "a-2", "filing_date": "2020-04-20",
                            "accepted_utc": "2020-04-20T20:05:00.000Z", "items": "2.02"}],
            "0000000002": [{"accession": "b-1", "filing_date": "2020-02-03",
                            "accepted_utc": "2020-02-03T12:00:00.000Z", "items": "2.02"}],
        }
        self.asked = []

    def tearDown(self):
        H.TONE_CSV, H.STATE_CSV, config.RUN_LOG_CSV, H.time.sleep = self._saved

    def _lister(self, session, cik, need_from):
        self.asked.append((cik, need_from))
        return [f for f in self.filings[cik]
                if f["filing_date"] >= need_from.isoformat()], 0

    @staticmethod
    def _scorer(session, cik, acc, pos, neg):
        return {"status": "ok", "doc_types": "8-K|EX-99.1", "n_pos": 30, "n_neg": 10,
                "n_words": 4000, "tone": 0.5}

    def _collect(self, scorer=None, **kw):
        return H.collect(None, self.universe, lister=self._lister,
                         scorer=scorer or self._scorer, lexicon=({"good"}, {"bad"}), **kw)

    def test_backfill_then_incremental(self):
        res = self._collect(today=dt.date(2026, 12, 9))
        self.assertEqual((res["new"], res["complete"], res["stopped"]), (3, 2, ""))
        self.assertEqual([r["accession"] for r in H.load_tone_rows()],
                         ["a-1", "a-2", "b-1"])
        self.asked.clear()
        self.filings["0000000002"].append(
            {"accession": "b-2", "filing_date": "2026-12-10",
             "accepted_utc": "2026-12-10T12:00:00.000Z", "items": "2.02"})
        res = self._collect(today=dt.date(2026, 12, 16))
        self.assertEqual(res["new"], 1)
        # completed tickers are only re-read from shortly before the last visit
        self.assertEqual({a[1] for a in self.asked}, {dt.date(2026, 11, 25)})
        self.assertEqual(len(H.load_tone_rows()), 4)

    def test_failed_filing_is_retried_and_ticker_stays_open(self):
        def flaky(session, cik, acc, pos, neg):
            if acc == "a-2":
                raise RuntimeError("HTTP 503")
            return self._scorer(session, cik, acc, pos, neg)

        res = self._collect(scorer=flaky, today=dt.date(2026, 12, 9))
        self.assertEqual((res["new"], res["failed"], res["complete"]), (2, 1, 1))
        self.assertEqual(H.load_state()["AAA"]["complete"], "0")
        res = self._collect(today=dt.date(2026, 12, 10))
        self.assertEqual((res["new"], res["complete"]), (1, 2))
        accs = [r["accession"] for r in H.load_tone_rows()]
        self.assertEqual(sorted(accs), ["a-1", "a-2", "b-1"])
        self.assertEqual(len(accs), len(set(accs)))

    def test_time_budget_and_blocked_source(self):
        res = self._collect(max_minutes=0.0, today=dt.date(2026, 12, 9))
        self.assertEqual(res["new"], 0)
        self.assertIn("time budget", res["stopped"])

        def blocked(session, cik, acc, pos, neg):
            raise RuntimeError("HTTP 403")

        saved = H.MAX_CONSECUTIVE_FAILURES
        H.MAX_CONSECUTIVE_FAILURES = 2
        try:
            res = self._collect(scorer=blocked, today=dt.date(2026, 12, 9))
        finally:
            H.MAX_CONSECUTIVE_FAILURES = saved
        self.assertEqual(res["new"], 0)
        self.assertIn("consecutive request failures", res["stopped"])
        self.assertEqual(res["complete"], 0)

    def test_no_request_when_text_is_on_disk_and_empty_text_is_recorded(self):
        calls = []

        def fetch(session, url):
            calls.append(url)
            return "<DOCUMENT>\n<TYPE>EX-101.INS\n<TEXT>x</TEXT>\n</DOCUMENT>"

        got = H.score_filing(None, "0000000001", "0000000001-20-000001",
                             {"good"}, {"bad"}, fetch=fetch)
        self.assertEqual(got["status"], "no_text")
        self.assertEqual(len(calls), 1)
        self.assertIn("/1/000000000120000001/0000000001-20-000001.txt", calls[0])

        def fetch_ok(session, url):
            return ("<DOCUMENT>\n<TYPE>8-K\n<TEXT>good good bad results</TEXT>\n</DOCUMENT>"
                    "<DOCUMENT>\n<TYPE>EX-99.1\n<TEXT><p>good</p></TEXT>\n</DOCUMENT>")

        got = H.score_filing(None, "0000000001", "0000000001-20-000002",
                             {"good"}, {"bad"}, fetch=fetch_ok)
        self.assertEqual((got["status"], got["n_pos"], got["n_neg"]), ("ok", 3, 1))
        self.assertEqual(got["tone"], 0.5)
        self.assertEqual(got["doc_types"], "8-K|EX-99.1")


if __name__ == "__main__":
    unittest.main()
