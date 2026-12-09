# Earnings-release tone: a pre-registered test on the long history

Generated 2026-12-09T09:40:59Z by `code/earnings_tone.py`. Every number below is read from `results/earnings_tone_ic.csv`, `signals/earnings_events.csv` or `signals/earnings_tone.csv`. The design, thresholds and decision rule were written into the module docstring before any of this history was collected.

## Sample

- History: 16,275 Item 2.02 filings on file, 16,275 with scorable text, filed 2019-01-02 to 2026-12-08.
- Backfill: complete for 503 of 503 companies (100%).
- Releases usable as events: 15,989; with an entry bar and prices: 15,776, entry dates 2019-01-02 to 2026-12-08.
- Entry at the same day's open (accepted before 09:00 New York): 8,124 (51%); at the next open: 7,652.
- Releases with a tone surprise (at least 2 earlier releases on file): 14,797.

## The six pre-registered tests

By-date rank IC, dates with at least 8 releases. `t` is the decision statistic: the mean IC over the larger of the plain and the Newey-West standard error. Bonferroni threshold across six tests: |t| >= 2.64.

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | +0.0127 | +1.16 | +1.16 | +1.16 | 548 | 12,777 | +13.7 | +1.50 | null |
| tone | fwd_3d | -0.0029 | -0.24 | -0.25 | -0.24 | 548 | 12,776 | +5.9 | +0.44 | null |
| tone | fwd_5d | -0.0042 | -0.35 | -0.36 | -0.35 | 548 | 12,776 | -5.3 | -0.35 | null |
| tone_surprise | fwd_1d | +0.0120 | +1.10 | +1.10 | +1.10 | 509 | 11,961 | +13.0 | +1.40 | null |
| tone_surprise | fwd_3d | +0.0239 | +2.15 | +2.15 | +2.23 | 509 | 11,960 | +17.4 | +1.32 | null |
| tone_surprise **(primary)** | fwd_5d | +0.0161 | +1.46 | +1.46 | +1.49 | 509 | 11,960 | +7.5 | +0.52 | null |

## Verdict on the primary test

**No effect at the pre-registered threshold.** Tone surprise against the 5-day return: mean IC +0.0161, t +1.46 over 509 entry dates and 11,960 releases.

Resolution: with this many dates the test had 80% power to detect a mean IC of 0.0384 or larger at the Bonferroni threshold. A null is a statement about effects of that size, not about smaller ones.

## Diagnostics (not forecasts)

The gap is the previous close to the entry open, for releases accepted after that close. It happens before anyone could act on the text, so the first two rows only check that tone measures news at all. The third asks whether the opening reaction continues or reverses.

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | gap | +0.0151 | +1.34 | +1.34 | +1.34 | 526 | 12,029 | +30.1 | +2.07 | diagnostic |
| tone_surprise | gap | +0.0645 | +5.49 | +5.49 | +5.50 | 491 | 11,297 | +50.9 | +3.23 | diagnostic |
| gap | fwd_5d | +0.0245 | +1.99 | +1.99 | +2.10 | 526 | 12,029 | +22.7 | +1.29 | diagnostic |

## Sub-samples

The same six tests. `before_2026` is the period nobody had looked at when the design was fixed; the halves split entry dates at the median.

**before_2026**

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | +0.0119 | +1.02 | +1.02 | +1.02 | 479 | 11,102 | +9.4 | +0.98 | null |
| tone | fwd_3d | -0.0033 | -0.26 | -0.27 | -0.26 | 479 | 11,102 | +2.2 | +0.15 | null |
| tone | fwd_5d | -0.0052 | -0.39 | -0.41 | -0.39 | 479 | 11,102 | -7.7 | -0.47 | null |
| tone_surprise | fwd_1d | +0.0131 | +1.16 | +1.16 | +1.16 | 440 | 10,290 | +14.0 | +1.47 | null |
| tone_surprise | fwd_3d | +0.0313 | +2.62 | +2.62 | +2.77 | 440 | 10,290 | +27.0 | +1.96 | null |
| tone_surprise | fwd_5d | +0.0211 | +1.76 | +1.76 | +1.82 | 440 | 10,290 | +19.4 | +1.28 | null |

**first_half**

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | -0.0029 | -0.17 | -0.17 | -0.17 | 270 | 6,185 | -7.4 | -0.59 | null |
| tone | fwd_3d | -0.0181 | -0.98 | -1.14 | -0.98 | 270 | 6,185 | -29.0 | -1.50 | null |
| tone | fwd_5d | -0.0248 | -1.26 | -1.49 | -1.26 | 270 | 6,185 | -44.2 | -1.90 | null |
| tone_surprise | fwd_1d | +0.0034 | +0.23 | +0.23 | +0.23 | 232 | 5,397 | -0.9 | -0.07 | null |
| tone_surprise | fwd_3d | +0.0224 | +1.36 | +1.36 | +1.52 | 232 | 5,397 | -0.5 | -0.03 | null |
| tone_surprise | fwd_5d | +0.0160 | +0.92 | +0.92 | +0.98 | 232 | 5,397 | +2.8 | +0.13 | null |

**second_half**

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | +0.0278 | +1.92 | +1.92 | +1.92 | 278 | 6,592 | +34.3 | +2.61 | null |
| tone | fwd_3d | +0.0120 | +0.74 | +0.74 | +0.79 | 278 | 6,591 | +39.9 | +2.19 | null |
| tone | fwd_5d | +0.0157 | +0.97 | +0.97 | +1.18 | 278 | 6,591 | +32.6 | +1.66 | null |
| tone_surprise | fwd_1d | +0.0192 | +1.23 | +1.23 | +1.24 | 277 | 6,564 | +24.6 | +1.86 | null |
| tone_surprise | fwd_3d | +0.0251 | +1.64 | +1.68 | +1.64 | 277 | 6,563 | +32.4 | +1.70 | null |
| tone_surprise | fwd_5d | +0.0161 | +1.10 | +1.14 | +1.10 | 277 | 6,563 | +11.5 | +0.57 | null |

## Limits

- Universe is current index membership applied backwards (survivorship).
- Entry is the adjusted opening print of a daily bar, not a quote that could be hit; there is no cost model, only the spread in basis points for scale.
- No earnings-surprise control: consensus estimates are not public data, so tone may partly proxy for the numbers it accompanies.
- Tone is a word count over the 8-K and all EX-99 exhibits, tables included.
