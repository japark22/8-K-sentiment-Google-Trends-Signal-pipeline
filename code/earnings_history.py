"""
Earnings-release history: every Item 2.02 8-K since a fixed start date.

WHY A SEPARATE TRACK
--------------------
The daily pipeline keeps a rolling six-month window of 8-Ks. That is the right
shape for monitoring and the wrong shape for a test: the window slides, the
sample never grows, and the standard error never shrinks. The findings report
puts the resolution for earnings filings at |IC| ~ 0.11, several times the
effect sizes in the literature. No amount of re-running fixes that.

This module builds the sample that can. It is append-only: one row per
Item 2.02 filing, written once and never rewritten, back to START_DATE.

WHAT IT READS
-------------
1) The submissions JSON. `filings.recent` holds only the newest ~1,000 filings
   of a company; for a bank that files structured-note supplements every day,
   that is less than a year. Older filings are in the pages listed under
   `filings.files`, each with a `filingFrom`/`filingTo` range. Only pages that
   overlap the dates still needed are requested.

2) The complete submission text of each filing, streamed and cut at the first
   XBRL/graphic marker exactly as fetch_8k.py does. The text is scored in
   memory and NOT stored: the history needs word counts, not megabytes of
   press releases, and one request per filing is the minimum footprint on
   EDGAR. If the daily pipeline already has the text on disk it is reused and
   no request is made.

TIME
----
`acceptanceDateTime` in the submissions JSON is UTC. Checked against EDGAR's
own filing index: accession 0001628280-26-048078 is "2026-07-14T10:30:38.000Z"
in the JSON and "Accepted 2026-07-14 06:30:38" on the index page (EDT), and
0000019617-26-000424 is 21:16:23Z against 16:16:23 (EST). The value is stored
here exactly as EDGAR returns it, in a column named `accepted_utc`, and is
converted to New York time only where a trading decision depends on it
(earnings_tone.py).

RESUMING
--------
The run has a time budget. A ticker is marked complete only after every one
of its filings was scored without a request failure; an interrupted or failed
ticker is simply visited again. Completed tickers are afterwards checked for
new filings only. A run of consecutive request failures is treated as the
source asking us to stop: partial results are kept and the run ends.

Output:
  signals/earnings_tone.csv      one row per Item 2.02 8-K (append-only)
  signals/earnings_backfill.csv  per-ticker progress
"""
from __future__ import annotations

import csv
import datetime as dt
import time

import config
import utils
import fetch_8k
import sentiment

START_DATE = dt.date(2019, 1, 1)
ITEM = "2.02"                       # Results of Operations and Financial Condition
RECHECK_OVERLAP_DAYS = 14           # re-read this far back on incremental visits
MAX_CONSECUTIVE_FAILURES = 10       # then assume the source is refusing us

TONE_CSV = config.SIGNALS_DIR / "earnings_tone.csv"
STATE_CSV = config.SIGNALS_DIR / "earnings_backfill.csv"
PAGE_URL = "https://data.sec.gov/submissions/{name}"

TONE_FIELDS = ["ticker", "cik", "accession", "filing_date", "accepted_utc",
               "items", "status", "doc_types", "n_pos", "n_neg", "n_words", "tone"]
STATE_FIELDS = ["ticker", "cik", "history_from", "complete", "n_filings", "checked"]


# --------------------------------------------------------------------------
# listing
# --------------------------------------------------------------------------
def has_item(items: str, item: str = ITEM) -> bool:
    """True if the comma-separated EDGAR item list contains `item` exactly."""
    return item in {p.strip() for p in (items or "").split(",")}


def earnings_filings(block: dict, since: dt.date) -> list[dict]:
    """Item 2.02 8-Ks filed on or after `since` in one columnar block.

    `block` is either `filings.recent` or one of the older pages; both have
    the same layout (parallel arrays keyed by field name). Amendments (8-K/A)
    are excluded: they restate a release the market has already seen.
    """
    forms = block.get("form", []) or []
    n = len(forms)

    def col(name: str) -> list:
        v = block.get(name, []) or []
        return list(v) + [""] * (n - len(v))

    dates, accepted = col("filingDate"), col("acceptanceDateTime")
    accnos, items = col("accessionNumber"), col("items")
    lo = since.isoformat()
    out = []
    for i in range(n):
        if forms[i] != "8-K" or not has_item(items[i]):
            continue
        if not dates[i] or dates[i] < lo or not accnos[i]:
            continue
        out.append({"accession": accnos[i], "filing_date": dates[i],
                    "accepted_utc": accepted[i], "items": items[i]})
    return out


def pages_needed(files: list[dict], need_from: dt.date) -> list[str]:
    """Names of the older pages whose date range reaches `need_from` or later."""
    lo = need_from.isoformat()
    return [f["name"] for f in files or []
            if f.get("name") and (f.get("filingTo") or "") >= lo]


def list_filings(session, cik: str, need_from: dt.date,
                 get=utils.get_with_retry) -> tuple[list[dict], int]:
    """All Item 2.02 8-Ks of one company filed on or after `need_from`.

    Returns (filings oldest first, number of older pages read).
    """
    headers = {"User-Agent": config.SEC_USER_AGENT}
    data = get(session, config.SEC_SUBMISSIONS_URL.format(cik10=cik),
               headers=headers, key="sec").json()
    filings = data.get("filings", {}) or {}
    recent = filings.get("recent", {}) or {}
    rows = earnings_filings(recent, need_from)

    dates = [d for d in recent.get("filingDate", []) or [] if d]
    oldest = min(dates) if dates else None
    n_pages = 0
    if oldest is None or oldest >= need_from.isoformat():
        for name in pages_needed(filings.get("files", []), need_from):
            page = get(session, PAGE_URL.format(name=name),
                       headers=headers, key="sec").json()
            rows += earnings_filings(page, need_from)
            n_pages += 1

    seen, unique = set(), []
    for r in sorted(rows, key=lambda r: (r["accepted_utc"], r["accession"])):
        if r["accession"] not in seen:
            seen.add(r["accession"])
            unique.append(r)
    return unique, n_pages


# --------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------
def _submission_text(session, url: str) -> str:
    """The streamed submission, with the project's retry-and-backoff rule."""
    last = None
    for attempt in range(config.MAX_RETRIES):
        try:
            raw, _, _ = fetch_8k._fetch_submission(session, url)
            return raw
        except Exception as exc:  # noqa: BLE001 - every transient error is retried
            last = exc
            time.sleep(config.BACKOFF_BASE_SEC ** (attempt + 1))
    raise last if last else RuntimeError(f"failed GET {url}")


def score_filing(session, cik: str, accession: str, pos: set, neg: set,
                 fetch=_submission_text) -> dict:
    """Tone of one filing's 8-K body plus EX-99 exhibits. One request at most."""
    acc_nodash = accession.replace("-", "")
    cached = fetch_8k.TEXT_DIR / f"{acc_nodash}.txt"
    if cached.exists():
        text, kept = cached.read_text(encoding="utf-8", errors="ignore"), ["cached"]
    else:
        url = fetch_8k.SUBMISSION_TXT_URL.format(
            cik_int=int(cik), acc_nodash=acc_nodash, acc=accession)
        text, kept = fetch_8k.extract_text(fetch(session, url))
    if not text:
        return {"status": "no_text", "doc_types": "", "n_pos": "", "n_neg": "",
                "n_words": "", "tone": ""}
    tone, n_pos, n_neg, n_words = sentiment.score_text(text, pos, neg)
    return {"status": "ok", "doc_types": "|".join(kept), "n_pos": n_pos,
            "n_neg": n_neg, "n_words": n_words, "tone": round(tone, 6)}


# --------------------------------------------------------------------------
# state
# --------------------------------------------------------------------------
def load_tone_rows() -> list[dict]:
    if not TONE_CSV.exists():
        return []
    with open(TONE_CSV, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append_tone(rows: list[dict]) -> None:
    if not rows:
        return
    TONE_CSV.parent.mkdir(parents=True, exist_ok=True)
    new_file = not TONE_CSV.exists()
    with open(TONE_CSV, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=TONE_FIELDS)
        if new_file:
            w.writeheader()
        w.writerows(rows)


def load_state() -> dict[str, dict]:
    if not STATE_CSV.exists():
        return {}
    with open(STATE_CSV, newline="", encoding="utf-8") as f:
        return {r["ticker"]: r for r in csv.DictReader(f)}


def _save_state(state: dict[str, dict]) -> None:
    STATE_CSV.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=STATE_FIELDS)
        w.writeheader()
        for tk in sorted(state):
            w.writerow({k: state[tk].get(k, "") for k in STATE_FIELDS})
    tmp.replace(STATE_CSV)


def _is_complete(st: dict | None, start: dt.date) -> bool:
    return bool(st) and st.get("complete") == "1" \
        and st.get("history_from") == start.isoformat() and bool(st.get("checked"))


# --------------------------------------------------------------------------
# collection
# --------------------------------------------------------------------------
def collect(session, universe: list[dict], max_minutes: float = 240.0,
            start: dt.date = START_DATE, today: dt.date | None = None,
            lister=list_filings, scorer=score_filing, lexicon=None) -> dict:
    """Extend the history within a time budget. Returns a summary dict."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if lexicon is None:
        pos, neg, used_full = sentiment.load_lexicon()
        if not used_full:
            # A history scored partly with a toy word list is worse than none.
            utils.log_run("earnings_history", "failed", 0,
                          "full Loughran-McDonald lexicon required; nothing collected")
            return {"new": 0, "stopped": "no lexicon", "complete": 0}
    else:
        pos, neg = lexicon

    done = {r["accession"] for r in load_tone_rows()}
    state = load_state()
    t0 = time.monotonic()
    budget = max_minutes * 60.0
    n_new = n_failed = consecutive = visited = 0
    stopped = ""

    for row in universe:
        tk, cik = row["ticker"], row.get("cik", "")
        if not cik:
            continue
        if time.monotonic() - t0 > budget:
            stopped = f"time budget reached before {tk}"
            break
        if consecutive >= MAX_CONSECUTIVE_FAILURES:
            stopped = f"{consecutive} consecutive request failures before {tk}"
            break
        st = state.get(tk)
        complete = _is_complete(st, start)
        if complete:
            last = dt.date.fromisoformat(st["checked"])
            need_from = max(start, last - dt.timedelta(days=RECHECK_OVERLAP_DAYS))
        else:
            need_from = start
        visited += 1
        try:
            filings, _ = lister(session, cik, need_from)
            consecutive = 0
        except Exception as exc:  # noqa: BLE001
            n_failed += 1
            consecutive += 1
            utils.log_run("earnings_list", "failed", 0, f"{tk}: {exc}")
            continue

        out, bad, cut = [], 0, False
        for f in filings:
            if f["accession"] in done:
                continue
            if time.monotonic() - t0 > budget:
                cut = True
                break
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                cut = True
                break
            try:
                s = scorer(session, cik, f["accession"], pos, neg)
                consecutive = 0
            except Exception as exc:  # noqa: BLE001
                bad += 1
                n_failed += 1
                consecutive += 1
                utils.log_run("earnings_text", "failed", 0,
                              f"{tk} {f['accession']}: {exc}")
                continue
            out.append({"ticker": tk, "cik": cik, **f, **s})
            done.add(f["accession"])
        _append_tone(out)
        n_new += len(out)

        clean = not cut and bad == 0
        n_have = int((st or {}).get("n_filings") or 0) + len(out)
        state[tk] = {
            "ticker": tk, "cik": cik, "history_from": start.isoformat(),
            # Once complete, a later failed visit does not undo the history; it
            # only leaves `checked` where it was so the same span is re-read.
            "complete": "1" if (clean or complete) else "0",
            "n_filings": n_have,
            "checked": today.isoformat() if clean else (st or {}).get("checked", ""),
        }
        _save_state(state)
        if cut:
            stopped = (f"time budget reached inside {tk}"
                       if consecutive < MAX_CONSECUTIVE_FAILURES
                       else f"{consecutive} consecutive request failures inside {tk}")
            break

    n_complete = sum(1 for tk in state if _is_complete(state[tk], start))
    status = "success" if not stopped and n_failed == 0 else \
        ("partial" if (n_new or n_complete) else "failed")
    note = (f"{n_new} new Item {ITEM} filings scored, {n_failed} request failures, "
            f"{n_complete}/{len(universe)} tickers complete since {start.isoformat()}")
    if stopped:
        note += f"; stopped: {stopped}"
    utils.log_run("earnings_history", status, n_new, note)
    print(f"  earnings_history: {note}")
    return {"new": n_new, "failed": n_failed, "complete": n_complete,
            "visited": visited, "stopped": stopped}
