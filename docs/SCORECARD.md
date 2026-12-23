# Scorecard

The targets are in Part 12 of `UPGRADE_PROMPT.md`. A number without a measurement is not reached.

## Before the upgrade (23 December 2026, Phase 0)

**Tool:** Lighthouse 13.9.1, mobile, simulated slow phone and network, middle value of three runs.
**Settings:** development server on Samir's computer, demo data, no compression. The targets are for the live
settings, so a part of the gain will come from the server alone. Later measurements use five runs.

| Page | Performance | Target | LCP | Target | CLS (0.05) | Size | Accessibility, best practices, SEO |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Home | 86 | 95 | 3.3 s | 2.2 s | 0.052 | 655 KB | 100, 100, 100 |
| Prices | 88 | 97 | 3.1 s | 1.8 s | 0.001 | 587 KB | 100, 100, 100 |
| Timetable | 86 | 96 | 3.2 s | 2.0 s | 0.004 | 507 KB | 100, 100, 100 |
| Branch page | 93 | 95 | 2.6 s | 2.3 s | 0.019 | 497 KB | 100, 100, 100 |
| Trainer page | 83 | 96 | 3.5 s | 2.0 s | 0.001 | 565 KB | 100, 100, 100 |
| Member home | 85 | 95 | 3.3 s | 1.8 s | 0.000 | 501 KB | 100, 100, 100 |
| Logger | 82 | 95 | 3.6 s | 1.8 s | 0.001 | 503 KB | 100, 100, 100 |

LCP is the time until the largest part of the page is visible. CLS says how much the page jumps while it loads.

**Database queries per page** (target: 15 at most): member home 32, staff dashboard 19, timetable 14, leads 13,
progress 12, food diary 9.

**axe 4.14.1** on 40 pages in both themes at 390 and 1440 pixels (160 page views):

| Rule | Weight | Pages |
| --- | --- | --- |
| `label-content-name-mismatch` | Serious | 10 |
| `scrollable-region-focusable` (weight table on `/progress/`) | Serious | 1 |
| `region` (the floating "Ask us" button) | Moderate | 21 |
| `heading-order` | Moderate | 2 |
| `landmark-unique` | Moderate | 1 |

No contrast finding in either theme. The overlapping map pins on `/branches/` need the extra rule for the size of
touch targets, which this run did not switch on.

| Quality | Result | Target |
| --- | --- | --- |
| Tests | 808, and 20 browser tests | 808 old ones and at least 500 new ones |
| Coverage | 99% in total, 100% of services | 80% and 90% |
| Old colours (search of section 4.6) | 66 lines in 33 files, plus `tokens.css` | 0 |
| Wider than the screen | 0 of 160 page views | 0 |

Not measured yet: reaction to a tap (INP), server time under load, the tests with real people (section 12.3).
