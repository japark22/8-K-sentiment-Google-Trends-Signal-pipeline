"""
Does the tone of an earnings release predict the return that follows it?

PRE-REGISTRATION
----------------
Everything in this section was fixed in the commit that added this file, before
any of the history it runs on had been collected. That commit contains no
results. Changing a number below after seeing an outcome would turn a test into
a search, so later edits to this section must say what changed and why.

Sample
    Every Item 2.02 8-K ("Results of Operations and Financial Condition")
    filed since 2019-01-01 by the companies in data/universe.csv, collected by
    earnings_history.py. A filing is used if its text was found and contains
    at least MIN_SENT_WORDS Loughran-McDonald sentiment words. Two releases by
    one company on the same New York calendar day count once (the earlier).

Signals (both known at the EDGAR acceptance time)
    tone           (positive - negative) / (positive + negative) LM words in
                   the 8-K body and its EX-99 exhibits.
    tone_surprise  tone minus the mean tone of the same company's previous
                   releases (up to SURPRISE_LOOKBACK of them, at least
                   SURPRISE_MIN_PRIOR). A company's habitual register is not
                   news; a departure from it might be.

Entry: the first price a daily bar can honestly give after the release
    The acceptance time is converted from UTC to New York time.
      accepted before 09:00 on a trading day  -> that day's open
      anything else                           -> the next trading day's open
    A release accepted during the session waits for the next open rather than
    taking that day's close. This costs a few hours of an uncommon case and
    removes a real trap: on an early-close day "16:00" is after the close, so
    a same-day close could predate the release. The 09:00 cutoff, half an hour
    before the bell, keeps a filing that lands seconds before the open from
    being credited with the opening print. If the next bar is more than
    MAX_ENTRY_GAP_DAYS calendar days away the filing is dropped.

Returns
    fwd_{h}d   open of the entry day to the h-th closing print after it, so
               1d is the entry session itself, 5d ends four sessions later.
    gap        previous close to the entry open. Used only as a diagnostic and
               only when the release was accepted after that previous close.
               It is the reaction, not a forecast: nobody could trade it.

Estimator
    Within each entry date with at least MIN_NAMES releases, the Spearman rank
    correlation between signal and return across companies. Every company in
    the cross-section shares the same clock and the same market move, so no
    benchmark is needed. The series of daily ICs is then tested against zero.
    Returns for h > 1 overlap across neighbouring entry dates, so a Newey-West
    standard error with h - 1 lags is computed beside the plain one. The
    decision uses whichever of the two is LARGER: Newey-West protects against
    positive serial correlation, but on a few hundred dates it can also come
    out below the plain error by chance, and a correction should never make a
    test easier to pass.

Hypotheses and threshold
    Six tests: two signals at 1, 3 and 5 days. The primary test is
    tone_surprise at 5 days; the expected sign is positive. With a Bonferroni
    correction across the six, a test counts only if |t| >= 2.64 (two-sided
    5%). A verdict is issued only when at least MIN_DATES entry dates qualify
    and the history is complete for at least COVERAGE_MIN of the universe;
    before that the table is labelled interim.

What gets reported whatever the outcome
    The six tests, the smallest IC the sample could have detected with 80%
    power at that threshold, the top-minus-bottom tercile return spread in
    basis points, the diagnostics, and the same six tests on three sub-samples:
    entry dates before 2026-01-01 (the rolling pipeline had already looked at
    filings from 2026 when this design was written, so only the earlier period
    is untouched), and the first and second half of entry dates.

Known limits, stated before the fact
    The universe is today's index membership applied backwards. Companies that
    were delisted or dropped are missing and late joiners are included for
    years in which they were smaller. Prices are adjusted daily bars, so the
    entry is the opening auction, not an executable quote, and there is no
    earnings-surprise control because consensus estimates are not public data.

Output
    signals/earnings_events.csv          one row per release with its returns
    results/earnings_tone_ic.csv         every test, every sample
    results/earnings_tone_by_date.csv    the daily IC series behind the tests
    reports/findings_earnings_tone.md    the report, regenerated each run
"""
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import math
import os
import statistics
import sys
import time
from zoneinfo import ZoneInfo

import config
import utils
import compute_ic
import earnings_history

NY = ZoneInfo("America/New_York")

PREOPEN_CUTOFF = dt.time(9, 0)
CLOSE_TIME = dt.time(16, 0)
MAX_ENTRY_GAP_DAYS = 7
MIN_SENT_WORDS = 10
SURPRISE_LOOKBACK = 4
SURPRISE_MIN_PRIOR = 2
MIN_NAMES = 8
MIN_DATES = 60
COVERAGE_MIN = 0.95
ALPHA = 0.05
POWER = 0.80
SEEN_FROM = dt.date(2026, 1, 1)

HORIZONS = list(config.FORWARD_HORIZONS)
SIGNALS = ["tone", "tone_surprise"]
FAMILY = [(s, f"fwd_{h}d") for s in SIGNALS for h in HORIZONS]
PRIMARY = ("tone_surprise", f"fwd_{config.PRIMARY_HORIZON}d")
DIAGNOSTICS = [("tone", "gap"), ("tone_surprise", "gap"),
               ("gap", f"fwd_{config.PRIMARY_HORIZON}d")]

PRICES_LONG_DIR = config.DATA_DIR / "prices_long"
EVENTS_CSV = config.SIGNALS_DIR / "earnings_events.csv"
IC_CSV = config.RESULTS_DIR / "earnings_tone_ic.csv"
BY_DATE_CSV = config.RESULTS_DIR / "earnings_tone_by_date.csv"
REPORT_MD = config.REPORTS_DIR / "findings_earnings_tone.md"

_NORMAL = statistics.NormalDist()


def critical_t(n_tests: int = len(FAMILY), alpha: float = ALPHA) -> float:
    return _NORMAL.inv_cdf(1.0 - alpha / (2.0 * n_tests))


# --------------------------------------------------------------------------
# time
# --------------------------------------------------------------------------
def to_eastern(accepted_utc: str) -> dt.datetime | None:
    """EDGAR's UTC acceptance stamp as a New York wall-clock time."""
    s = (accepted_utc or "").strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            t = dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
        return t.replace(tzinfo=dt.timezone.utc).astimezone(NY)
    return None


def entry_index(dates: list[dt.date], accepted_et: dt.datetime) -> int | None:
    """Index of the bar whose OPEN is the first tradable print after acceptance."""
    d = accepted_et.date()
    i = bisect.bisect_left(dates, d)
    if i < len(dates) and dates[i] == d and accepted_et.time() < PREOPEN_CUTOFF:
        return i
    j = bisect.bisect_right(dates, d)
    if j >= len(dates) or (dates[j] - d).days > MAX_ENTRY_GAP_DAYS:
        return None
    return j


# --------------------------------------------------------------------------
# prices
# --------------------------------------------------------------------------
def load_long_prices(ticker: str) -> tuple[list[dt.date], list[float], list[float]]:
    """(dates, opens, closes), date ascending; bars without both are dropped."""
    path = PRICES_LONG_DIR / f"{ticker}.csv"
    if not path.exists():
        return [], [], []
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                o, c = float(r["open"]), float(r["close"])
                d = dt.date.fromisoformat(r["date"])
            except (TypeError, ValueError, KeyError):
                continue
            if o > 0 and c > 0:
                rows.append((d, o, c))
    rows.sort()
    return [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]


def fetch_long_prices(tickers: list[str], start: dt.date, batch_size: int = 50) -> int:
    """Adjusted daily bars back to `start` for the whole universe (yfinance)."""
    import pandas as pd
    import yfinance as yf
    import fetch_prices

    PRICES_LONG_DIR.mkdir(parents=True, exist_ok=True)
    end = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    n_ok = failures = 0
    for i in range(0, len(tickers), batch_size):
        batch = tickers[i:i + batch_size]
        df = None
        for attempt in range(config.MAX_RETRIES):
            try:
                df = yf.download(batch, start=start.isoformat(), end=end, interval="1d",
                                 auto_adjust=True, group_by="ticker", threads=True,
                                 progress=False)
                if df is not None and len(df):
                    break
            except Exception as exc:  # noqa: BLE001
                utils.log_run("earnings_prices_batch", "failed", 0,
                              f"batch {i // batch_size} try {attempt + 1}: {exc}")
            time.sleep(config.BACKOFF_BASE_SEC ** (attempt + 1))
        if df is None or not len(df):
            failures += len(batch)
            continue
        multi = isinstance(df.columns, pd.MultiIndex)
        for tk in batch:
            try:
                records = fetch_prices._extract(df, tk, multi)
            except Exception:  # noqa: BLE001
                records = []
            if not records:
                failures += 1
                continue
            with open(PRICES_LONG_DIR / f"{tk}.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(records[0].keys()))
                w.writeheader()
                w.writerows(records)
            n_ok += 1
    status = "success" if n_ok and not failures else ("partial" if n_ok else "failed")
    utils.log_run("earnings_prices", status, n_ok,
                  f"{n_ok}/{len(tickers)} tickers since {start.isoformat()}, {failures} failed")
    return n_ok


# --------------------------------------------------------------------------
# events
# --------------------------------------------------------------------------
def usable_releases(tone_rows: list[dict]) -> list[dict]:
    """Scored releases with enough sentiment words, one per company per NY day,
    each carrying its tone surprise. Independent of price availability."""
    by_ticker: dict[str, list[dict]] = {}
    for r in tone_rows:
        if r.get("status") != "ok":
            continue
        try:
            n_pos, n_neg, tone = int(r["n_pos"]), int(r["n_neg"]), float(r["tone"])
        except (TypeError, ValueError, KeyError):
            continue
        if n_pos + n_neg < MIN_SENT_WORDS:
            continue
        et = to_eastern(r.get("accepted_utc", ""))
        if et is None:
            continue            # cannot be placed in time -> never guessed
        by_ticker.setdefault(r["ticker"], []).append(
            {"ticker": r["ticker"], "accession": r["accession"],
             "accepted_et": et, "tone": tone})

    out = []
    for tk in sorted(by_ticker):
        seq = sorted(by_ticker[tk], key=lambda e: (e["accepted_et"], e["accession"]))
        kept, last_day = [], None
        for e in seq:
            if e["accepted_et"].date() == last_day:
                continue
            last_day = e["accepted_et"].date()
            kept.append(e)
        for k, e in enumerate(kept):
            prior = [p["tone"] for p in kept[max(0, k - SURPRISE_LOOKBACK):k]]
            e["tone_surprise"] = (e["tone"] - sum(prior) / len(prior)
                                  if len(prior) >= SURPRISE_MIN_PRIOR else None)
        out += kept
    return out


def build_events(releases: list[dict], loader=load_long_prices) -> list[dict]:
    """Attach the entry date and the returns. Releases without a bar are dropped."""
    cache: dict[str, tuple] = {}
    events = []
    for e in releases:
        tk = e["ticker"]
        if tk not in cache:
            cache[tk] = loader(tk)
        dates, opens, closes = cache[tk]
        if not dates:
            continue
        ei = entry_index(dates, e["accepted_et"])
        if ei is None:
            continue
        ev = dict(e)
        ev["entry_date"] = dates[ei]
        ev["same_day"] = dates[ei] == e["accepted_et"].date()
        entry = opens[ei]
        for h in HORIZONS:
            j = ei + h - 1
            ev[f"fwd_{h}d"] = closes[j] / entry - 1.0 if j < len(closes) else None
        ev["gap"] = None
        if ei >= 1:
            prev_close_at = dt.datetime.combine(dates[ei - 1], CLOSE_TIME)
            if e["accepted_et"].replace(tzinfo=None) > prev_close_at:
                ev["gap"] = entry / closes[ei - 1] - 1.0
        events.append(ev)
    return events


# --------------------------------------------------------------------------
# statistics
# --------------------------------------------------------------------------
def tercile_spread(pairs: list[tuple[float, float]]) -> float | None:
    """Mean return of the top third by signal minus the bottom third."""
    k = len(pairs) // 3
    if k < 1:
        return None
    ordered = sorted(pairs, key=lambda p: p[0])
    lo = sum(p[1] for p in ordered[:k]) / k
    hi = sum(p[1] for p in ordered[-k:]) / k
    return hi - lo


def by_date(events: list[dict], signal: str, target: str) -> list[dict]:
    groups: dict[dt.date, list[tuple[float, float]]] = {}
    for ev in events:
        s, r = ev.get(signal), ev.get(target)
        if s is None or r is None:
            continue
        groups.setdefault(ev["entry_date"], []).append((s, r))
    out = []
    for d in sorted(groups):
        pairs = groups[d]
        if len(pairs) < MIN_NAMES:
            continue
        ic = compute_ic._spearman([p[0] for p in pairs], [p[1] for p in pairs])
        if ic is None:
            continue
        out.append({"date": d, "n": len(pairs), "ic": ic,
                    "spread": tercile_spread(pairs)})
    return out


def mean_test(xs: list[float], lags: int) -> dict:
    """Mean of a series with a plain and a Newey-West standard error."""
    k = len(xs)
    if k < 3:
        return {"mean": None, "se": None, "t": None, "se_nw": None, "t_nw": None,
                "se_dec": None, "t_dec": None, "k": k}
    m = sum(xs) / k
    dev = [x - m for x in xs]
    se = math.sqrt(sum(d * d for d in dev) / (k - 1) / k)
    lrv = sum(d * d for d in dev) / k
    for j in range(1, min(lags, k - 1) + 1):
        gamma = sum(dev[t] * dev[t - j] for t in range(j, k)) / k
        lrv += 2.0 * (1.0 - j / (lags + 1.0)) * gamma
    if lrv <= 0:                      # a negative estimate carries no information
        lrv = sum(d * d for d in dev) / k
    se_nw = math.sqrt(lrv / k)
    se_dec = max(se, se_nw)           # the decision never uses the smaller one
    return {"mean": m, "se": se, "t": m / se if se else None,
            "se_nw": se_nw, "t_nw": m / se_nw if se_nw else None,
            "se_dec": se_dec, "t_dec": m / se_dec if se_dec else None, "k": k}


def horizon_of(target: str) -> int:
    return int(target[4:-1]) if target.startswith("fwd_") else 1


def run_test(events: list[dict], signal: str, target: str, sample: str, role: str,
             coverage: float) -> tuple[dict, list[dict]]:
    series = by_date(events, signal, target)
    lags = horizon_of(target) - 1
    ic = mean_test([s["ic"] for s in series], lags)
    sp = mean_test([s["spread"] for s in series if s["spread"] is not None], lags)
    crit = critical_t()
    forecast = target != "gap" and signal != "gap"
    if ic["k"] < MIN_DATES or ic["t_dec"] is None:
        verdict = "insufficient data"
    elif coverage < COVERAGE_MIN:
        verdict = "interim"
    elif role == "diagnostic":
        verdict = "diagnostic"
    elif ic["t_dec"] >= crit:
        verdict = "positive"
    elif ic["t_dec"] <= -crit:
        verdict = "negative"
    else:
        verdict = "null"
    if forecast and ic["k"] >= MIN_DATES \
            and abs(ic["mean"]) > config.IC_LOOKAHEAD_THRESHOLD:
        verdict = "POSSIBLE_LOOKAHEAD"
    mde = (crit + _NORMAL.inv_cdf(POWER)) * ic["se_dec"] if ic["se_dec"] else None
    names = sorted(s["n"] for s in series)
    row = {
        "sample": sample, "signal": signal, "target": target, "role": role,
        "mean_ic": ic["mean"], "se": ic["se"], "t": ic["t"],
        "se_nw": ic["se_nw"], "t_nw": ic["t_nw"], "nw_lags": lags,
        "t_dec": ic["t_dec"],
        "n_dates": ic["k"], "n_obs": sum(names),
        "median_names": names[len(names) // 2] if names else None,
        "spread_bp": sp["mean"] * 1e4 if sp["mean"] is not None else None,
        "spread_t": sp["t_dec"], "mde_ic": mde, "crit_t": crit, "verdict": verdict,
    }
    return row, series


def samples(events: list[dict]) -> dict[str, list[dict]]:
    dates = sorted({ev["entry_date"] for ev in events})
    out = {"full": events,
           "before_2026": [ev for ev in events if ev["entry_date"] < SEEN_FROM]}
    if dates:
        mid = dates[len(dates) // 2]
        out["first_half"] = [ev for ev in events if ev["entry_date"] < mid]
        out["second_half"] = [ev for ev in events if ev["entry_date"] >= mid]
    return out


def run_tests(events: list[dict], coverage: float) -> tuple[list[dict], dict]:
    rows, series_full = [], {}
    for name, evs in samples(events).items():
        for signal, target in FAMILY:
            role = "primary" if (signal, target) == PRIMARY else "family"
            if name != "full":
                role = "robustness"
            row, series = run_test(evs, signal, target, name, role, coverage)
            rows.append(row)
            if name == "full":
                series_full[(signal, target)] = series
    for signal, target in DIAGNOSTICS:
        row, series = run_test(events, signal, target, "full", "diagnostic", coverage)
        rows.append(row)
        series_full[(signal, target)] = series
    return rows, series_full


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------
IC_FIELDS = ["run_time", "sample", "signal", "target", "role", "mean_ic", "t_dec",
             "se", "t", "se_nw", "t_nw", "nw_lags", "n_dates", "n_obs", "median_names",
             "spread_bp", "spread_t", "mde_ic", "crit_t", "verdict"]


def _num(v, nd=6):
    return "" if v is None else (round(v, nd) if isinstance(v, float) else v)


def write_events(events: list[dict]) -> None:
    fields = ["ticker", "accession", "accepted_et", "entry_date", "same_day_open",
              "tone", "tone_surprise", "gap"] + [f"fwd_{h}d" for h in HORIZONS]
    EVENTS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(EVENTS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for ev in sorted(events, key=lambda e: (e["entry_date"], e["ticker"])):
            row = {"ticker": ev["ticker"], "accession": ev["accession"],
                   "accepted_et": ev["accepted_et"].isoformat(timespec="seconds"),
                   "entry_date": ev["entry_date"].isoformat(),
                   "same_day_open": int(ev["same_day"]),
                   "tone": _num(ev["tone"]), "tone_surprise": _num(ev["tone_surprise"]),
                   "gap": _num(ev["gap"])}
            for h in HORIZONS:
                row[f"fwd_{h}d"] = _num(ev[f"fwd_{h}d"])
            w.writerow(row)


def write_results(rows: list[dict], series_full: dict, run_time: str) -> None:
    IC_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(IC_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=IC_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({"run_time": run_time,
                        **{k: _num(r[k]) for k in IC_FIELDS if k != "run_time"}})
    with open(BY_DATE_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["signal", "target", "entry_date", "n_names", "ic", "tercile_spread"])
        for (signal, target), series in series_full.items():
            for s in series:
                w.writerow([signal, target, s["date"].isoformat(), s["n"],
                            _num(s["ic"]), _num(s["spread"])])


def _fmt(v, spec="+.4f"):
    return "n/a" if v is None or v == "" else format(float(v), spec)


def _table(rows: list[dict]) -> list[str]:
    out = ["| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | "
           "tercile spread, bp | spread t | verdict |",
           "|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|"]
    for r in rows:
        mark = " **(primary)**" if r["role"] == "primary" else ""
        out.append(
            f"| {r['signal']}{mark} | {r['target']} | {_fmt(r['mean_ic'])} | "
            f"{_fmt(r['t_dec'], '+.2f')} | {_fmt(r['t'], '+.2f')} | "
            f"{_fmt(r['t_nw'], '+.2f')} | {r['n_dates']} | "
            f"{r['n_obs']:,} | {_fmt(r['spread_bp'], '+.1f')} | "
            f"{_fmt(r['spread_t'], '+.2f')} | {r['verdict']} |")
    return out


def attention_lines() -> list[str]:
    """Repeated failures of this track among the last rows of the run log."""
    if not config.RUN_LOG_CSV.exists():
        return []
    with open(config.RUN_LOG_CSV, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("stage", "").startswith("earnings")]
    counts: dict[str, int] = {}
    for r in rows[-5:]:
        if r.get("status") == "failed":
            counts[r["stage"]] = counts.get(r["stage"], 0) + 1
    return [f"Stage `{s}` failed {c} times in its last five log rows."
            for s, c in sorted(counts.items()) if c >= 2]


def build_report(rows: list[dict], events: list[dict], meta: dict) -> str:
    full = [r for r in rows if r["sample"] == "full"]
    family = [r for r in full if r["role"] in ("primary", "family")]
    primary = next(r for r in full if r["role"] == "primary")
    diag = [r for r in full if r["role"] == "diagnostic"]
    crit = critical_t()
    L = ["# Earnings-release tone: a pre-registered test on the long history", ""]
    L.append(f"Generated {meta['run_time']} by `code/earnings_tone.py`. Every number "
             "below is read from `results/earnings_tone_ic.csv`, "
             "`signals/earnings_events.csv` or `signals/earnings_tone.csv`. The design, "
             "thresholds and decision rule were written into the module docstring "
             "before any of this history was collected.")
    L.append("")
    flags = attention_lines()
    look = [r for r in rows if r["verdict"] == "POSSIBLE_LOOKAHEAD"]
    if flags or look:
        L += ["## ⚠️ ATTENTION", ""]
        L += [f"- {x}" for x in flags]
        L += [f"- ⚠️ POSSIBLE LOOKAHEAD: {r['signal']} vs {r['target']} ({r['sample']}) "
              f"has mean IC {_fmt(r['mean_ic'])}. At that size it is a bug until "
              "proven otherwise." for r in look]
        L.append("")

    L += ["## Sample", ""]
    L.append(f"- History: {meta['n_tone_rows']:,} Item 2.02 filings on file, "
             f"{meta['n_scored']:,} with scorable text, filed "
             f"{meta['first_filing']} to {meta['last_filing']}.")
    L.append(f"- Backfill: complete for {meta['n_complete']} of {meta['n_universe']} "
             f"companies ({meta['coverage']:.0%}).")
    L.append(f"- Releases usable as events: {meta['n_releases']:,}; with an entry bar "
             f"and prices: {len(events):,}"
             + (f", entry dates {meta['first_entry']} to {meta['last_entry']}."
                if events else "."))
    if events:
        same = sum(1 for e in events if e["same_day"])
        L.append(f"- Entry at the same day's open (accepted before 09:00 New York): "
                 f"{same:,} ({same / len(events):.0%}); at the next open: "
                 f"{len(events) - same:,}.")
        L.append(f"- Releases with a tone surprise (at least {SURPRISE_MIN_PRIOR} "
                 f"earlier releases on file): "
                 f"{sum(1 for e in events if e['tone_surprise'] is not None):,}.")
    L.append("")

    L += ["## The six pre-registered tests", ""]
    L.append(f"By-date rank IC, dates with at least {MIN_NAMES} releases. `t` is the "
             "decision statistic: the mean IC over the larger of the plain and the "
             f"Newey-West standard error. Bonferroni threshold across six tests: "
             f"|t| >= {crit:.2f}.")
    L.append("")
    L += _table(family)
    L.append("")

    L += ["## Verdict on the primary test", ""]
    v = primary["verdict"]
    if v == "insufficient data":
        L.append(f"**Insufficient data.** {primary['n_dates']} entry dates qualify; "
                 f"the test needs {MIN_DATES}. No conclusion is drawn.")
    elif v == "interim":
        L.append(f"**Interim, not a result.** The history covers "
                 f"{meta['coverage']:.0%} of the universe and the rule requires "
                 f"{COVERAGE_MIN:.0%} before a verdict. The table above will change as "
                 "the backfill completes.")
    elif v == "POSSIBLE_LOOKAHEAD":
        L.append("**No verdict.** The estimate is too large to be believed; see the "
                 "attention section.")
    else:
        word = {"positive": "The pre-registered effect is there",
                "negative": "The effect is significant with the opposite sign to the "
                            "one predicted",
                "null": "No effect at the pre-registered threshold"}[v]
        L.append(f"**{word}.** Tone surprise against the {config.PRIMARY_HORIZON}-day "
                 f"return: mean IC {_fmt(primary['mean_ic'])}, t "
                 f"{_fmt(primary['t_dec'], '+.2f')} over {primary['n_dates']} entry dates "
                 f"and {primary['n_obs']:,} releases.")
    if primary["mde_ic"] is not None:
        L.append("")
        L.append(f"Resolution: with this many dates the test had {POWER:.0%} power to "
                 f"detect a mean IC of {_fmt(primary['mde_ic'], '.4f')} or larger at "
                 "the Bonferroni threshold. A null is a statement about effects of "
                 "that size, not about smaller ones.")
    L.append("")

    L += ["## Diagnostics (not forecasts)", ""]
    L.append("The gap is the previous close to the entry open, for releases accepted "
             "after that close. It happens before anyone could act on the text, so "
             "the first two rows only check that tone measures news at all. The third "
             "asks whether the opening reaction continues or reverses.")
    L.append("")
    L += _table(diag)
    L.append("")

    L += ["## Sub-samples", ""]
    L.append("The same six tests. `before_2026` is the period nobody had looked at "
             "when the design was fixed; the halves split entry dates at the median.")
    L.append("")
    for name in ("before_2026", "first_half", "second_half"):
        sub = [r for r in rows if r["sample"] == name]
        if sub:
            L += [f"**{name}**", ""] + _table(sub) + [""]

    L += ["## Limits", ""]
    L += ["- Universe is current index membership applied backwards (survivorship).",
          "- Entry is the adjusted opening print of a daily bar, not a quote that "
          "could be hit; there is no cost model, only the spread in basis points for "
          "scale.",
          "- No earnings-surprise control: consensus estimates are not public data, "
          "so tone may partly proxy for the numbers it accompanies.",
          "- Tone is a word count over the 8-K and all EX-99 exhibits, tables "
          "included."]
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def analyse() -> dict:
    tone_rows = earnings_history.load_tone_rows()
    state = earnings_history.load_state()
    import build_universe
    universe = build_universe.load_universe()
    n_complete = sum(1 for r in universe
                     if earnings_history._is_complete(state.get(r["ticker"]),
                                                      earnings_history.START_DATE))
    coverage = n_complete / len(universe) if universe else 0.0
    releases = usable_releases(tone_rows)
    events = build_events(releases)
    run_time = utils.utcnow_iso()
    rows, series_full = run_tests(events, coverage)
    filing_dates = sorted(r["filing_date"] for r in tone_rows if r.get("filing_date"))
    entry_dates = sorted(e["entry_date"] for e in events)
    meta = {
        "run_time": run_time, "n_tone_rows": len(tone_rows),
        "n_scored": sum(1 for r in tone_rows if r.get("status") == "ok"),
        "first_filing": filing_dates[0] if filing_dates else "n/a",
        "last_filing": filing_dates[-1] if filing_dates else "n/a",
        "n_complete": n_complete, "n_universe": len(universe), "coverage": coverage,
        "n_releases": len(releases),
        "first_entry": entry_dates[0].isoformat() if entry_dates else "n/a",
        "last_entry": entry_dates[-1].isoformat() if entry_dates else "n/a",
    }
    write_events(events)
    write_results(rows, series_full, run_time)
    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_MD.write_text(build_report(rows, events, meta), encoding="utf-8")

    primary = next(r for r in rows if r["sample"] == "full" and r["role"] == "primary")
    note = (f"{len(events)} events, coverage {n_complete}/{len(universe)}; primary "
            f"{PRIMARY[0]} vs {PRIMARY[1]}: IC {_fmt(primary['mean_ic'])} "
            f"t {_fmt(primary['t_dec'], '+.2f')} dates {primary['n_dates']} "
            f"-> {primary['verdict']}")
    status = "success" if primary["verdict"] not in ("insufficient data",) else "partial"
    utils.log_run("earnings_tone", status, len(events), note)
    print(f"  earnings_tone: {note}")
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::notice title=earnings_tone::{note}")
        for r in rows:              # six lines: Actions shows ten notices a step
            if r["sample"] == "full" and r["role"] in ("primary", "family"):
                print(f"::notice title={r['signal']} vs {r['target']}::"
                      f"IC {_fmt(r['mean_ic'])} t {_fmt(r['t_dec'], '+.2f')} "
                      f"dates {r['n_dates']} obs {r['n_obs']} "
                      f"spread_bp {_fmt(r['spread_bp'], '+.1f')} {r['verdict']}")
    return {"rows": rows, "events": len(events), "meta": meta}


def _stage(name: str, fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - one stage failing must not lose the rest
        utils.log_run(name, "failed", 0, str(exc))
        print(f"[stage failed] {name}: {exc}", file=sys.stderr)
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--max-minutes", type=float, default=240.0,
                    help="time budget for collecting filings (default 240)")
    ap.add_argument("--no-collect", action="store_true", help="skip EDGAR collection")
    ap.add_argument("--no-prices", action="store_true", help="use price files on disk")
    args = ap.parse_args()

    import requests
    import build_universe

    utils.ensure_dirs()
    universe = build_universe.load_universe()
    if not args.no_collect:
        session = requests.Session()
        session.headers.update({"User-Agent": config.SEC_USER_AGENT})
        res = _stage("earnings_history", earnings_history.collect, session, universe,
                     max_minutes=args.max_minutes)
        if res and os.environ.get("GITHUB_ACTIONS"):
            print(f"::notice title=earnings_history::new {res.get('new')} failed "
                  f"{res.get('failed')} complete {res.get('complete')}/{len(universe)} "
                  f"{res.get('stopped') or 'finished'}")
    if not args.no_prices:
        start = earnings_history.START_DATE - dt.timedelta(days=30)
        _stage("earnings_prices", fetch_long_prices, [r["ticker"] for r in universe], start)
    _stage("earnings_tone", analyse)


if __name__ == "__main__":
    main()
