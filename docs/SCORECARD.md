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

## After Phase 1 (23 December 2026)

Phase 1 changed money, login and safety, not the look. So the speed should stay the same, and it did. This is **one**
Lighthouse round, not the middle of three, because the computer ran out of memory during the longer run.

| Page | Performance | LCP | CLS | Size | Accessibility, best practices, SEO |
| --- | --- | --- | --- | --- | --- |
| Home | 85 | 3.2 s | 0.054 | 929 KB | 100, 100, 100 |
| Prices | 87 | 3.2 s | 0.000 | 620 KB | 100, 100, 100 |
| Timetable | 85 | 3.3 s | 0.004 | 543 KB | 100, 100, 100 |
| Branch page | 92 | 2.7 s | 0.019 | 527 KB | 100, 100, 100 |
| Trainer page | 85 | 3.3 s | 0.002 | 571 KB | 100, 100, 100 |
| Member home | 85 | 3.3 s | 0.000 | 528 KB | 100, 100, 100 |
| Logger | 82 | 3.6 s | 0.001 | 510 KB | 100, 100, 100 |

The home page is heavier than in Phase 0. The real photos and the background video were added in between.
The speed targets are still missed on all seven pages. Phase 2 and the live settings are planned for that.

**axe** on 50 pages (the 40 old ones and 10 new ones), both themes, two sizes: 200 of 200 page views open, none is wider
than the screen, nothing critical. The same five rules as in Phase 0 remain, and no new one. They belong to Phase 2.

| Quality | Result |
| --- | --- |
| Tests | 1,091, and 20 browser tests. All pass |
| Coverage | 99% in total. 25 of 18,086 lines have no test |
| Every link as member, trainer, front desk and admin, phone and desktop | 971 page views, 0 problems |
| Random input in all forms, six roles | about 40,000 times sent, 0 crashes |
