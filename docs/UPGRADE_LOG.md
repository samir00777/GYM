# Upgrade log

The plan is `UPGRADE_PROMPT.md`. The work is on the branch `upgrade`. This file says what each
phase changed, which findings are closed, what is open and what was decided on the way.

**Next step:** Phase 1 (money, access and safety), after Samir says yes to Phase 0.

## Phase 0. Safety net (23 December 2026)

### What changed

- Branch `upgrade`, made from `main` at `d51fde5`.
- `.gitattributes`: every text file has Unix line endings on every computer.
- `browser_tests/`: the ten main tasks in a real browser, on a phone (390 px) and on a desktop
  (1440 px). They find buttons and fields by role and name, so a new design does not break them.
- `docs/before/`: 40 pages before any change, on phone and desktop, dark and light. The 24 public
  pages are in Git. The 16 member, trainer and staff pages stay on Samir's computer only, in
  `docs/before/private/`.
- `docs/QUESTIONS.md`: the questions only Samir can answer. `docs/SCORECARD.md`: the measurements.
- `requirements-dev.txt`: Playwright added, all versions pinned.
- README: how to run the browser tests and how to share the project without private files.

### Numbers before the upgrade

| Check | Result |
| --- | --- |
| Tests | 808 of 808 pass, plus 20 new browser tests (10 tasks on 2 screens) |
| Coverage | 99% in total, 100% of the `services.py` files |
| Ruff, Black, `check`, missing migrations | Clean |
| `check --deploy` with live settings | 2 notes: HSTS for subdomains and HSTS preload |
| 40 pages, 2 themes, 2 sizes | 160 of 160 open, none is wider than the screen |

Speed and accessibility numbers are in `docs/SCORECARD.md`.

### The audit, finding by finding

I read the named files, opened the pages and ran small checks. **Every finding that I could check
is true.** Two could not be checked: D1 (whether the old report opened the 26 websites) and B20.

The critical ones were tried for real on a copy of the site:

- B1, B2: after ten wrong passwords for other accounts, the admin could not log in with the right
  password from the same address.
- B1: seven visitors behind one proxy sent an enquiry. Number six and seven were refused.
- B3: there is no address for payment messages (404).
- B4: with the login of the kiosk tablet, the member list, the leads and the point of sale open.
- B9: with a dead mail server the sign-up still says "Check your email".

These differ in a detail:

| No. | What the plan says | What I found |
| --- | --- | --- |
| B4 | The kiosk uses `StaffRequiredMixin` | It uses `DeskMixin`, which is built on `StaffRequiredMixin`. Same risk. |
| B14 | There is no unsubscribe link | The confirm link opens a page with a button that deletes the address. But no newsletter is ever sent, and the email does not say that the link also unsubscribes. |
| B19 | Mixed line endings, 40 files | Git itself stored clean files. 40 files on the Windows computer had other endings, and the zip copied them. |
| B20 | The zip contained `.env`, the database and private files | That zip is not in the folder, so I could not check it. The `SECRET_KEY` must be changed before launch, as section 8.7 says. |
| U23 | The program ring shows only the time that has passed | The rehab plan page has the same ring. |
| U25 | 52 places in 19 files | 66 lines in 33 files. The 13 muscle pictures and more emails count too. |

New findings, not in the plan:

| No. | Severity | Finding | Phase |
| --- | --- | --- | --- |
| N1 | Medium | On 10 of the 40 pages, a button or link has a hidden name that differs from the visible words: "Add to cart" in the store, the times on the tours page, and the bell with a number. People who use the site by voice may not hit them. Found by axe 4.14 (`label-content-name-mismatch`). | 2 |
| N2 | Low | A wrong password shows an error, but a screen reader is not told about it (no `role="alert"`). | 1 |
| N3 | Low | On the body map each muscle has two halves with a gap. A tap in the gap does nothing. | 6 |
| N4 | Low | In a chat the text field is called "Message (optional)", although a message needs a text or a file. | 6 |
| N5 | Low | Heading levels jump on `/programs/` and `/exercises/`, and two areas on `/staff/` have the same name for screen readers. | 3 and 4 |

### Closed

B19. B20 for the future: the README shows how to make a zip without private files.

### Decided on my own

- Playwright runs only in development. Without it the browser tests are skipped, so
  `python manage.py test` still works for everybody.
- The photos are WebP files with a limited height. This keeps the repository small (5 MB).
- Findings of my own get the letter N, so that they do not mix with the numbers of the plan.

### Open

- Section 3.1, D1: nobody has opened the 26 websites of the original report yet. This belongs to
  the design work, so it is planned for Phase 2.
- The browser tests answer the grey browser question with "yes". When Phase 2 replaces it with an
  own dialog, `setUp()` in `browser_tests/test_ten_tasks.py` changes in the same commit.
- The keyboard and screen reader walk by hand (section 8.14) is planned for Phase 9.
