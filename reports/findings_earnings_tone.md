# Earnings-release tone: a pre-registered test on the long history

Generated 2027-01-02T13:54:29Z by `code/earnings_tone.py`. Every number below is read from `results/earnings_tone_ic.csv`, `signals/earnings_events.csv` or `signals/earnings_tone.csv`. The design, thresholds and decision rule were written into the module docstring before any of this history was collected.

## Sample

- History: 16,293 Item 2.02 filings on file, 16,293 with scorable text, filed 2019-01-02 to 2026-12-22.
- Backfill: complete for 503 of 503 companies (100%).
- Releases usable as events: 16,007; with an entry bar and prices: 15,763, entry dates 2019-01-02 to 2026-12-23.
- Entry at the same day's open (accepted before 09:00 New York): 8,130 (52%); at the next open: 7,633.
- Releases with a tone surprise (at least 2 earlier releases on file): 14,786.

## The six pre-registered tests

By-date rank IC, dates with at least 8 releases. `t` is the decision statistic: the mean IC over the larger of the plain and the Newey-West standard error. Bonferroni threshold across six tests: |t| >= 2.64.

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | +0.0128 | +1.17 | +1.17 | +1.17 | 547 | 12,738 | +13.7 | +1.49 | null |
| tone | fwd_3d | -0.0032 | -0.27 | -0.28 | -0.27 | 547 | 12,737 | +6.2 | +0.47 | null |
| tone | fwd_5d | -0.0043 | -0.35 | -0.37 | -0.35 | 547 | 12,737 | -5.0 | -0.33 | null |
| tone_surprise | fwd_1d | +0.0116 | +1.06 | +1.06 | +1.06 | 508 | 11,924 | +12.6 | +1.36 | null |
| tone_surprise | fwd_3d | +0.0232 | +2.10 | +2.10 | +2.13 | 508 | 11,923 | +16.6 | +1.25 | null |
| tone_surprise **(primary)** | fwd_5d | +0.0157 | +1.42 | +1.42 | +1.44 | 508 | 11,923 | +8.1 | +0.55 | null |

## Verdict on the primary test

**No effect at the pre-registered threshold.** Tone surprise against the 5-day return: mean IC +0.0157, t +1.42 over 508 entry dates and 11,923 releases.

Resolution: with this many dates the test had 80% power to detect a mean IC of 0.0385 or larger at the Bonferroni threshold. A null is a statement about effects of that size, not about smaller ones.

## Diagnostics (not forecasts)

The gap is the previous close to the entry open, for releases accepted after that close. It happens before anyone could act on the text, so the first two rows only check that tone measures news at all. The third asks whether the opening reaction continues or reverses.

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | gap | +0.0162 | +1.42 | +1.42 | +1.42 | 523 | 11,976 | +33.0 | +2.31 | diagnostic |
| tone_surprise | gap | +0.0648 | +5.46 | +5.46 | +5.46 | 488 | 11,246 | +50.6 | +3.27 | diagnostic |
| gap | fwd_5d | +0.0240 | +1.96 | +1.96 | +2.09 | 523 | 11,976 | +21.3 | +1.22 | diagnostic |

## Sub-samples

The same six tests. `before_2026` is the period nobody had looked at when the design was fixed; the halves split entry dates at the median.

**before_2026**

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | +0.0117 | +1.00 | +1.00 | +1.00 | 479 | 11,075 | +9.5 | +0.99 | null |
| tone | fwd_3d | -0.0040 | -0.31 | -0.33 | -0.31 | 479 | 11,075 | +2.4 | +0.17 | null |
| tone | fwd_5d | -0.0060 | -0.45 | -0.47 | -0.45 | 479 | 11,075 | -7.9 | -0.48 | null |
| tone_surprise | fwd_1d | +0.0138 | +1.22 | +1.22 | +1.22 | 440 | 10,265 | +14.6 | +1.53 | null |
| tone_surprise | fwd_3d | +0.0318 | +2.66 | +2.66 | +2.79 | 440 | 10,265 | +27.4 | +1.99 | positive |
| tone_surprise | fwd_5d | +0.0216 | +1.79 | +1.79 | +1.84 | 440 | 10,265 | +20.9 | +1.38 | null |

**first_half**

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | -0.0034 | -0.21 | -0.21 | -0.21 | 270 | 6,170 | -7.6 | -0.60 | null |
| tone | fwd_3d | -0.0193 | -1.04 | -1.21 | -1.04 | 270 | 6,170 | -28.7 | -1.49 | null |
| tone | fwd_5d | -0.0261 | -1.32 | -1.56 | -1.32 | 270 | 6,170 | -44.5 | -1.90 | null |
| tone_surprise | fwd_1d | +0.0045 | +0.30 | +0.30 | +0.30 | 232 | 5,384 | -0.4 | -0.03 | null |
| tone_surprise | fwd_3d | +0.0231 | +1.40 | +1.40 | +1.54 | 232 | 5,384 | -0.4 | -0.02 | null |
| tone_surprise | fwd_5d | +0.0166 | +0.95 | +0.95 | +1.00 | 232 | 5,384 | +4.7 | +0.22 | null |

**second_half**

| signal | return | mean IC | t | t (plain) | t (NW) | dates | releases | tercile spread, bp | spread t | verdict |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| tone | fwd_1d | +0.0286 | +1.97 | +1.97 | +1.97 | 277 | 6,568 | +34.6 | +2.62 | null |
| tone | fwd_3d | +0.0124 | +0.76 | +0.76 | +0.82 | 277 | 6,567 | +40.3 | +2.20 | null |
| tone | fwd_5d | +0.0170 | +1.04 | +1.04 | +1.27 | 277 | 6,567 | +33.5 | +1.71 | null |
| tone_surprise | fwd_1d | +0.0176 | +1.13 | +1.13 | +1.13 | 276 | 6,540 | +23.5 | +1.79 | null |
| tone_surprise | fwd_3d | +0.0233 | +1.49 | +1.56 | +1.49 | 276 | 6,539 | +30.8 | +1.59 | null |
| tone_surprise | fwd_5d | +0.0150 | +1.02 | +1.06 | +1.02 | 276 | 6,539 | +11.0 | +0.55 | null |

## Limits

- Universe is current index membership applied backwards (survivorship).
- Entry is the adjusted opening print of a daily bar, not a quote that could be hit; there is no cost model, only the spread in basis points for scale.
- No earnings-surprise control: consensus estimates are not public data, so tone may partly proxy for the numbers it accompanies.
- Tone is a word count over the 8-K and all EX-99 exhibits, tables included.
