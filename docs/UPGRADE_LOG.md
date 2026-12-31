# Upgrade log

The plan is `UPGRADE_PROMPT.md`. All work is on the branch `main` (Samir's decision of 23 December 2026). This file says what each
phase changed, which findings are closed, what is open and what was decided on the way.

**Next step:** Phase 1 is finished. Phase 2 (new look, foundations) starts when Samir says yes. The open questions are
in `docs/QUESTIONS.md`.

## Phase 0. Safety net (23 December 2026)

### What changed

- The upgrade starts after commit `d51fde5` on `main`.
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

## Second check of Phase 0 (23 December 2026)

Samir asked to analyse and test everything again, and to compare the site with both documents: the
original Word document and `UPGRADE_PROMPT.md`.

### Mistakes found in my own work, now fixed

- One old test failed on 29 February. Two used the date of the computer instead of the date in
  India, so they could fail on a server in another country. All 808 tests now pass with the clock
  on 27, 28 and 31 December 2026, 28 February, 1 April and 15 July 2027 and 29 February 2028.
- The browser test "cancel a class" failed on days when the demo member was already on the waitlist
  of that class. The two class tests no longer depend on the demo bookings.
- Some of the "before" photos had empty picture boxes, because the photo tool did not scroll.
  A visitor who scrolls sees these pictures. All 160 photos were taken again.

### Tested again

| Check | Result |
| --- | --- |
| Tests | 828 of 828 pass (808 old ones, 20 in the browser) |
| The ten tasks in the browser on five other dates | All pass |
| Every link as visitor, member, trainer, front desk and admin, phone and desktop | 987 page visits, 0 problems |
| Wrong and strange input in every form, six kinds of user | 66,964 submits and 7,630 strange links, 0 crashes. The time limit ended the member, trainer and admin runs after 73%, 84% and 98% of the planned input |
| Eight people book the last place at once | 1 booking, 7 on the waitlist |
| The same payment confirmed many times | 1 invoice |

### The site against the original Word document

All 533 classes, 543 methods and 92 functions that the document names exist. All 133 addresses
without a record number were opened as visitor, member, trainer, front desk, manager and admin, and
the rights match the table of the document except for two lines below (trainers and managers). For
the 35 addresses with a record number, private records of other people stay closed. The document is
not fully reached here:

| The document asks for | Today | Phase |
| --- | --- | --- |
| A title and a description of its own on each page | 16 kinds of public page share one description. Two classes of the same type on one day, and all tour bookings, share one title | 4 |
| Hindi and English | Hindi only in the menu, the footer and on the home page | 9 |
| Exercise pages with video | 0 of 84 have one | 7, needs videos |
| Virtual tour in 360 degrees | Links to Street View | 4, needs photos |
| A video at the top of the home page | A still picture | 4, needs a video |
| Trainers comment on the workouts of a client | Only messages, session notes and check-in replies | 8 |
| Managers look after trainers and staff accounts of the branch | Only the admin can | 8 |
| Ratings for trainers and classes | Only for trainers | 8 |
| Razorpay in test mode | Written, but never run with a real account | 1, needs keys |
| The site runs on a public address | Not yet | 10, needs hosting |
| Demo data as JSON files with `loaddata` | `seed_demo` instead, only the exercises are JSON | Stays: classes and visits need dates around today |

### The upgrade plan itself

The plan is careful work. A script counted its tables: 186 classes, 230 methods and 113 functions,
as it says. None of the new names exists already, every section it refers to exists, and its
contrast values are right. These points need care:

| Point in the plan | What I will do |
| --- | --- |
| Nine sections belong to no phase | 8.1 and 9.2 in Phase 2; 8.12, 9.1, 9.5 and 9.6 in Phase 4; 9.4 in Phase 6; 8.9 in Phase 10; 8.10 when a package is needed |
| Phase 3 wants no public menu entry that leads to a login, but the public pages for the café, gift cards, recipes and challenges come in Phases 4 and 6 | The menu shows an entry only when its public page exists |
| Phase 4 adds `/hi/` addresses, but the Hindi texts come in Phase 9 | Build them in Phase 4, switch them on in Phase 9 |
| `/blog/newsletter/issues/` would be read as a newsletter key by today's address `/blog/newsletter/<token>/` | The fixed address goes first, with a test |

## Extra work asked for in the chat: photos and background video (23 December 2026)

Samir asked for real photos instead of the drawn pictures, one background video for the dashboards,
and colours that fit together. This is not Phase 1.

- 31 real photos in place of the drawn ones, with credits (`docs/IMAGE_CREDITS.md`, `/photo-credits/`).
  Five shop goods stay drawn until there are photos of the real products.
- Moving background on the home page and the member, trainer and staff dashboards, with a pause button
  (`docs/BACKGROUND_VIDEO.md`). It is a stock video, because the Higgsfield account has no credits.
- A vegetarian dish no longer gets the curry picture, because that photo shows chicken.
- Branches without their own photo say "Example photo" on the page.
- The colours of the site did not change: dark photos and lime lights that fit them were chosen. The
  new palette of the plan still belongs to Phase 2.
- Class timetable: times on the left and days on top, so the same time stands in the same row on every
  day. The day names stay in view while scrolling. Phones show a list and a row of days to jump to.
- Speed, measured like in `SCORECARD.md`: home page 86 points and 3.2 s with the video (before: 86 and
  3.3 s). The page grew from 655 KB to 925 KB; the video is loaded last.

## Phase 1. Money, access and safety (23 December 2026)

After an update run `python manage.py migrate` once. It also makes the table for the shared cache.

| Part | What | State |
| --- | --- | --- |
| 1 | Visitor addresses, limits, login protection, log, shared cache, versioned files, start-up checks | Done |
| 2 | Outbox: no message gets lost silently. Inbox for contact messages | Done |
| 3 | Payments with webhook and reconciliation | Done |
| 4 | Refunds and credit notes | Done |
| 5 | Tax registration for each state, invoices | Done |
| 6 | Kiosk as its own device, changing QR code | Done |
| 7 | Two-step login, invitations, login by code, log out everywhere | Done |
| 8 | Legal pages, consent | Done |

### Part 1: closed B1, B2, B10, B18, N2

- **B1:** `TRUSTED_PROXY_COUNT` says how many proxies stand in front of the site. Forty visitors behind
  one proxy can send forty enquiries (tested).
- **B2:** wrong passwords are counted for the account and for the address, each on its own. An account
  waits 1 minute after 5 wrong tries and 15 minutes after 10. An address waits only after 100.
- `/admin/` had a login page of its own without any limit. It now uses the login page of the site.
- Enquiries, trial passes and tours: 3 a day for each phone number, 30 an hour for each address. When it
  is too much, the page shows the phone number and WhatsApp, so no lead is lost silently.
- **B10:** the log, the shared cache and versioned design files are set up. **B18:** a live site refuses
  to start without `SITE_URL`, email server and payment keys, and says in one sentence what is missing.

Decided on my own:

- A public form that comes back in less than 3 seconds, or without having been opened, is asked to press
  the button once more. No detail is lost.
- Tests changed on purpose: the forms in the tests now carry the time stamp of the page, the login test
  follows the new waiting times, and the trial task in the browser waits 3 seconds.

### Part 2: closed B8, B9

- **B9:** every email, SMS and WhatsApp message is first saved in the outbox (`Delivery`) and leaves right after
  the commit. If the mail server refuses it, `send_due_reminders` tries again after 1, 5, 30 and 120 minutes. After
  that it is marked as failed. The dashboard of managers and admins shows it, with "Send again" and "Put aside".
- **B8:** a contact message notifies the front desk and manager of the chosen branch at once. Admins get messages
  without a branch, and all complaints and franchise questions. The staff answer in `/staff/messages/`. A message
  turns amber after 8 working hours. The visitor sees a reference number.

Decided on my own:

- The text of a message is deleted as soon as it is sent, because it can hold login links and codes. Finished
  entries are deleted after 90 days.
- Working hours are Monday to Saturday, 9 am to 6 pm.
- A mail server that hangs holds up a page for 10 seconds at most (`EMAIL_TIMEOUT`).
- Tests changed on purpose: emails leave after the commit, so the tests now wait for the commit. Channels get a
  `Delivery` instead of single texts.

### Part 3: closed B3

Written after Razorpay's documentation of December 2026: [webhooks](https://razorpay.com/docs/webhooks/),
[orders](https://razorpay.com/docs/api/orders/fetch-payments/), [refunds](https://razorpay.com/docs/api/refunds/).

- `/billing/webhook/razorpay/` takes the reports of Razorpay. A wrong signature changes nothing. Each report is
  saved and used once. The membership starts, also when the browser was closed.
- `reconcile_payments` (every 30 minutes) asks Razorpay about open payments and delivers what is paid.
- A wrong amount, a second payment or a dispute never disappears: it stands on the dashboard of managers and
  admins, and in `/billing/payments/check/`.
- The member sees "We are checking your payment" and never "failed" while the answer is open.

Decided on my own:

- `Payment` got the extra field `needs_check` for the list of the staff.
- `PARTLY_REFUNDED` and `DISPUTED` payments still count as paid: the member keeps what was bought.
- The new code for provider messages is in `apps/billing/webhooks.py`, because `services.py` is long already.
- Emails after a webhook leave with the next `send_due_reminders`, because Razorpay waits only 5 seconds.
- The methods for automatic renewal (`create_mandate`, `cancel_mandate`) come with section 7.3.
- Not tested with the real Razorpay yet. This needs the test keys and a public address (question 5).
- Test changed on purpose: a payment without proof stays "started". Only the provider can say "failed".

### Part 4: closed B5

- A member asks for a refund on the page of the payment, staff ask in `/billing/refunds/`. The front desk asks,
  a manager decides up to `REFUND_MANAGER_LIMIT` (5,000 rupees), an admin decides about everything. Nobody decides
  about an own request.
- The site suggests the unused part: days of a membership, credits of a class pack, sessions of a package. A
  member cannot change the amount.
- With the approval the product ends: the membership today or on a chosen day with its later bookings, unused
  credits, open training sessions, an unused gift card. Goods go back into the stock.
- The money goes back through Razorpay, in cash or as shop credit. When it is done, the credit note `GC/2026-27/0001`
  is written, and the revenue report shows paid, refunded and left.
- A transfer that fails, a sold-out order that was paid too late, a lost dispute and a refund made in the Razorpay
  dashboard all become refunds by themselves.

Decided on my own:

- Several small refunds of one payment count together for the limit of the manager.
- The joining fee is treated like the rest of the price. A lawyer or Samir can change this with the refund policy.
- When Razorpay says no (for example after six months), the staff try again or pay in cash.
- Extra fields of `Refund`: `end_product`, `ends_on` and `error`. The code is in `apps/billing/refunds.py`, and the
  PDFs moved to `apps/billing/documents.py`.
- The state of a payment can no longer be changed in `/admin/`, because this moved no money.
- Checked with six processes that ask at the same moment for 60 percent each: one is accepted, five are refused.
- Tests changed on purpose: a failed transfer and a sold-out order now create a refund and not only a message. Tests
  save their files in the temporary folder of the computer and no longer in `media/`.

### Part 5: closed B6 as far as possible without an accountant

Written after the official texts: [IGST Act, section 12](https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/acts/2017_IGST_Act/active/chapterv/section12_v1.00.html)
(a fitness service is taxed where it is performed), [CGST Rules, rule 46](https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter6/rule46_v1.00.html)
(contents of an invoice, 16 characters at most) and [rule 53](https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter6/rule53_v1.00.html) (credit notes).

- **Important for Samir:** the government lowered the GST for gyms and fitness centres from 18% to 5% in September 2025
  ([press release](https://pib.gov.in/PressReleasePage.aspx?PRID=2164673)). The site still calculates 18%, because only
  an accountant can confirm the rate for this gym. The dashboard of the admins warns until "GST rates confirmed" is
  ticked in `/admin/core/sitesetting/1/change/`.
- To change it: `/admin/billing/taxchange/add/`, choose what it is for, the rate and the day. All prices change by
  themselves on that day. Old orders and invoices stay as they are.
- `TaxRegistration` in `/admin/` holds legal name, GSTIN (with a check for typing mistakes), address and prefix of each
  state. A branch with a registration writes `KA/2026-27/00001`, credit notes write `KAC/2026-27/0001`.
- Invoices show each product with code, quantity, taxable value and rate, the place of supply, the company of the
  member, and the total in words. Goods to another state get IGST, so the shop asks for the state of the address.

Decided on my own:

- A lower tax makes the price lower: the price before tax stays. A higher tax never lifts a product above its MRP.
- All totals are in whole rupees, also with a coupon. The page shows the few paise as "Rounded to whole rupees".
- A new rate starts with the next `send_due_reminders`, so up to 5 minutes after midnight.
- Branches without a registration keep the old series `GF/2026-27/0001`. No legal name or GSTIN was invented.
- Test changed on purpose: a delivery now needs the state.

### Part 6: closed B4 (tablets at the entrance, changing check-in code)

- A tablet no longer needs somebody who is logged in. A manager opens "Kiosks", adds the tablet and gets a code with
  eight characters. It works once and for ten minutes. The tablet then has its own cookie, which opens only
  `/attendance/kiosk/`. "Block" stops the tablet at its next request, at the latest after one minute.
- The kiosk shows camera and number keys side by side, or one above the other on an upright tablet. The answer fills
  the screen for four seconds with the first name only and the next booked class of the day.
- The check-in code of a member changes every 30 seconds. The phone makes it by itself, so it works without a
  connection, also on the page "You are offline". A screenshot stops working after 60 seconds at the latest.
- For members without a phone the front desk prints a card with a fixed code and can block it.

Decided on my own:

- The code is accepted for its own 30 seconds and the 30 seconds before and after, because clocks differ a little.
- Fixed codes from before this change no longer open the door. Members open the new code, or get a card.
- `KioskDevice` has no field for a version of the app, because the kiosk is a web page and always the newest one.
- The phone keeps the key of the code until the member logs out. It opens the door only, not the account.
- The small QR encoder in `static/js/checkin-code.js` is written for this project, so no package was added. 300
  random codes were compared with the Python library `qrcode`: all are the same.
- Checked with a camera picture: the tablet reads the phone that has no connection, and checks in only once while
  the phone stays in front of the camera.
- Tests changed on purpose: the kiosk without a login now asks for the code of the tablet instead of the login page,
  and check-in tests use the changing code.

### Part 7: closed B17 (safe login for the team)

- Two-step login with any authenticator app at `/accounts/two-step/setup/`. Managers and admins must use it on a live
  site, before they can open anything else. Front desk and trainers can. A code works once, for its own half minute
  and the next one. Five wrong codes stop for 15 minutes and warn the owner by email.
- Ten recovery codes for a lost phone, shown once. An admin can remove the lost phone under "People". When the last
  admin lost everything: `python manage.py reset_two_step name@example.com`.
- "People" (`/staff/people/`): invite colleagues, change role and branch, stop the access. An invitation works once,
  for 7 days, and the new colleague chooses the password. A manager invites front desk and trainers of the own branch.
- Members can log in with six digits from an email. The page they wanted to open is kept through login, second step,
  sign-up and the confirmation of the email address.
- A session of the team ends after 12 hours. After 30 quiet minutes, reports, refunds, people, kiosks, audit log and
  `/admin/` ask for the password again. "Log out everywhere" is in the account settings.
- Gift card codes: ten wrong ones in an hour are enough.
- Found and fixed: the email about many wrong passwords from part 1 was empty in its HTML version. A test now checks
  this for every email.

Decided on my own:

- On your own computer the rule for managers is off (`TWO_FACTOR_REQUIRED`), so the demo accounts still log in with
  the password only.
- The key of the app is stored encrypted with the `SECRET_KEY`. With `SECRET_KEY_FALLBACKS` the key can be changed.
- "Team" for the 12 hours and 30 minutes means front desk, managers and admins. Trainers log sets on their phone and
  stay logged in.
- The page of one member does not ask for the password again, because the emergency contact must open at once.
- While somebody types a long text, the site knows that they are there, so the text is not lost.
- A colleague needs an email address without an account. One account cannot be member and team at the same time.
- New accounts can no longer be added in `/admin/`, because there an admin would type the password.
- This update logs everybody out once, because each session now carries a version number.

### Part 8: closed B7 (legal pages and consent)

- Eight pages under `/legal/`: terms, privacy, refunds, shipping and pickup, cookies, community rules, medical notice,
  and the statement before training. The texts describe what this site really does. Numbers such as "2 hours before the
  class" come from the code, and names come from the site settings. A missing fact is shown as "[to be added: ...]".
- Every page says "Draft. A lawyer must check this before launch." until somebody ticks "checked by a lawyer" in
  `/admin/core/legaldocument/`. A published text is locked. To change it: "Make a new version", edit, "Publish". Old
  versions stay readable. After an important change, members see the new text at their next login.
- `ConsentRecord` keeps who agreed, to which version, when, from which form and which internet address. Withdrawing
  keeps the record with a date. Nobody can add or change records by hand in the admin.
- Sign-up: one box for terms and privacy, and a separate box for offers that is never ticked in advance. Enquiry, trial
  pass and tour link to the privacy notice and have the same separate box for offers.
- Health answers and medical notes are stored only with their own consent. Without it a member can still join: the
  front desk notes that the declaration was signed on paper.
- "My data" (`/members/privacy/`): download, correct, take back a consent, close the account, complain. Taking back the
  health consent deletes the answers and the notes.
- Under 18: sign-up asks for the date of birth. A parent signs on the phone of the child, and the front desk checks the
  identity card once. Before that there is no payment and no entry.
- A manager who reads health answers is noted in the audit log, and types the password again after 30 quiet minutes.

What the drafts are based on (read in summaries, not in the official texts, so the lawyer must check it):
[DPDP Rules 2025](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)
(notice, consent, parents of children; the main duties start 18 months after 14 November 2025),
[E-Commerce Rules 2020](https://www.livelaw.in/columns/consumer-protection-in-the-online-marketplace-an-analysis-of-consumer-protection-e-commerce-rules-2020-161516)
(a contact for complaints by name, 48 hours to confirm, one month to solve) and the
[pages Razorpay asks for](https://razorpay.com/docs/payments/dashboard/account-settings/business-website-details/).

Decided on my own:

- There is no cookie question, because the site uses only cookies that it needs.
- A member under 18 cannot change the date of birth to an older one. The front desk corrects a wrong date.
- The offers box only stores the consent. The site sends no offers yet; that comes in Phase 6 and must ask
  `has_consent()` first.
- Members who signed the health declaration earlier had ticked the same consent, so a migration wrote it down for them.
- The drafts are in English. A Hindi version can be added in the admin and is then shown to Hindi readers.
- Accounts from before this change have no date of birth check. It starts when somebody fills in the birthday.
- Tests changed on purpose: sign-up now sends a date of birth and the box for the terms.

### Phase 1 checked against its own list

| Must be true | Result |
| --- | --- |
| 12 wrong logins from one address do not stop another account, 10 for one account do | Tested (`test_b2_one_wifi_cannot_lock_everybody` and the limits of one account) |
| 40 visitors behind one proxy can send 40 enquiries | Tested (`test_b1_visitors_behind_proxy_are_counted_separately`) |
| Browser closed after a test payment: the membership still starts | Tested with signed copies of the Razorpay message, not with a real account |
| A refund ends the product, writes a credit note and is in the report | Tested (`test_refunds.py`), real refund at Razorpay not tested |
| The kiosk cookie opens no other page | Tested with ten addresses and with a camera picture |
| A dead mail server leaves a visible failed message | Tested (`test_b9_failed_mail_server_leaves_a_visible_message`) |

- Found in this last check: the consent of visitors (enquiry, trial pass, tour) and some payment lines had no test. Ten
  tests were added; no error was found by them.
- My test script had missed the new file with the legal tests, so an earlier commit gave the wrong number 1,040 in the
  README. The right number is 1,042, plus 20 browser tests.
- The numbers are in `docs/SCORECARD.md`, pictures of the new public pages in `docs/phase-1/`.

## Wider pages (24 December 2026, asked for in the chat)

Samir: at 100% zoom there is too much empty space left and right, make it half.

- Every page now has half the empty space from tablet size up: 156 instead of 312 pixels on each side on a 1920 screen,
  60 instead of 120 on a 1536 laptop, 63 instead of 125 on 1366. Phones stay as they were.
- Longer forms (three fields or more) are wider and show two fields beside each other. Before, they were 680 pixels wide.
- Articles and legal pages have a side column, "My data" has two columns, the community feed has up to three.
- On screens from 1400 pixels the cards are bigger. Three or more cards fill the whole row. Jobs and franchise stand
  side by side.
- Small boxes stay narrow in the middle on purpose: "Page not found", one-field forms, the ticket after a booking.
- Checked: 57 pages at six widths without anything sticking out, 14 changed pages with axe without a new finding, all
  1,062 tests.

## Body map with every muscle on its own (24 December 2026, asked for in the chat)

Samir: abs and side muscles were one area, the shoulder has three parts, muscles are missing. Find fitting exercises for
each muscle.

- The map had 13 areas. It now has 57 single muscles, 45 outer and 12 deep ones: shoulder front, side and rear plus the
  rotator cuff, chest in three parts, trapezius in three, biceps heads, triceps heads, upper and lower abs, outer and
  inner obliques, deep abs, all quads, hamstrings, inner thighs, hip flexors, calves, shins, neck.
- New model `Muscle` below `MuscleGroup`. The groups stay, because programs, swaps and injuries work with them. Four
  groups are new: neck, hip flexors, inner thighs, shins.
- `Exercise` has `targets` and `assists`, the exact muscles. All 82 old exercises got them, 96 exercises are new. Every
  muscle has at least two exercises, one of them without equipment. Tests check this.
- One drawing, `static/img/muscles/map.svg`, replaces 14 pictures. It is used on the body map, the exercise pages and
  cards, the workout summary and the injury form. Licence and sources: `docs/IMAGE_CREDITS.md`.
- The page takes `?muscle=` with a muscle or a group (old links still work) and `?layer=deep`. The exercise filter and
  the search know the single muscles and their anatomical names.
- The program generator takes the part of a muscle group that had the least work that week, and uses exercises for
  small helper muscles only when nothing else is left.
- Changed tests, on purpose: heat levels are now per muscle ("vastus-lateralis" instead of "quads"), the library has two
  glute bridges, the old picture test is replaced by tests of the drawing, and the browser test finds the muscle by what
  is under the pointer.
- MuscleWiki and Britannica refuse automatic reading. The facts were checked with OpenStax instead.
- After an update run `python manage.py migrate` and `python manage.py load_exercises`.

## Realistic trainer pictures (24 December 2026, asked for in the chat)

- The six sample trainers had no photo, only letters in a circle. They now have realistic portraits, made with AI picture
  tools from descriptions of invented people. Files: `apps/accounts/demo_photos/`, tools: `docs/IMAGE_CREDITS.md`.
- Second version on the same day: Samir said that nobody looked like a trainer. Now all six wear one black and lime team
  shirt with "TRAINER" on it, are athletic and stand with their equipment. `seed_demo` renews an old example picture.
- Section 5.9 of the plan says not to show generated people as trainers. Samir asked for them in the chat, and the chat
  comes first. Every picture is marked "Example photo", like the branch pictures, and `/photo-credits/` explains it. An
  uploaded photo replaces the picture and the mark, and `seed_demo` never overwrites an uploaded photo.
- Cards show the portrait as a square with the face in view, and the profile shows it large. Small round pictures in the
  chat and the community are cut around the face too.
- The server now sends `.webp` files as `image/webp`. Python 3.11 did not know the type.
- Real trainers still need real photos: question 7 in `docs/QUESTIONS.md`.

## Admin panel (24 December 2026, asked for in the chat)

Samir sent the Rhombus template and asked: connect it at `/admin/`, real sales details and no dummy data, every function
working, in one app of its own called "custom-admin".

- New app `apps/custom_admin`. It replaces the look and the start page of Django's admin and keeps what is behind it:
  rights, history, all `admin:` addresses. New pages: overview, sales, search, attendance, retention, payroll.
- The template is only a design: three pages with invented numbers and no functions. Its numbers are gone. Every figure
  comes from the database, through the same functions as the reports of the staff area.
- Sales of sample accounts (`@example.com`, made by `seed_demo`) and payments of the test service, which takes no money,
  are left out of the panel's figures, and a line says how many. "Show sample data" counts them for this session. Nothing is deleted. The staff area still counts everything.
- `clear_demo` deletes the sample people, sales and activity and keeps what describes the gym. `test_members add` makes ten
  members a branch with different memberships (`@gainzfit.test`, a name that no real person can have), `test_members remove`
  takes them out. The panel counts them and says that this is no real money; their invoices say it too.
- Not taken over: the page to create an account and the Google and Facebook buttons. Everybody could make an
  administrator, or the buttons would do nothing. Colleagues are invited.
- `/admin/login/` shows a page of its own again, with the limits, the second step and the messages of the website's
  login. Only administrators get in, also when somebody else has the staff flag.
- Whoever is logged in as a member and opens `/admin/` used to get only an error page. Now the sign-in page says which
  account it is and offers to sign in as an administrator or to log out.
- A payment can no longer be typed into the Payments table. It had no invoice, stayed on "Started" and never counted.
  The page links to the counter and to the plans, which make a real sale.
- 78 fields that asked for a number of a record are now search boxes, and people are found by name everywhere.
- Every table has "Export the chosen rows as CSV". Each export is in the audit log.
- Colours: the six chart colours of the template were too light to tell apart, so they are darker.
- Changed tests, on purpose: 23 apps instead of 22, and `/admin/` leads to its own login page.
- Checked: all 1,091 tests and the 20 browser tests, 44 functions clicked in a real browser, 382 pages of the panel at 390 and 1440 pixels without
  an error or anything sticking out, 17 pages with axe without a finding.
- After an update run `python manage.py migrate`.

## Dummy Razorpay (29 December 2026, asked for in the chat)

Samir asked for a dummy of Razorpay with the same steps and animations, in an app of its own.

- New app `apps/razorpay_demo`: logic, tables, window, animations and tests. It is the payment service when `.env` names
  none. The tests of the other apps keep using `dummy`, which has no window.
- Its gateway inherits from the real `RazorpayGateway` and changes only who answers. So order, signature, lost payments and
  refunds run through the code that the real Razorpay will use.
- Own drawing, without Razorpay's logo, and "Test Mode" is always visible: nobody should take it for the real one.
- Only published test cards work. Another number is refused in the browser and never sent. Only the last 4 digits are kept.
- The receipt names the way that was used in the window. New ways: wallet and pay later (`billing` migration 0008).
- Its payments count as test payments everywhere, and a live site refuses to start with it, as with `dummy`.
- Changed test, on purpose: 24 apps instead of 23.
- After an update run `python manage.py migrate`.

## Continue with Google (30 December 2026, asked for in the chat)

- New app `apps/google_login` with its own table. No new library: our login pages, email codes and two-step login stay as
  they are, and the finished login goes through the same function as every other one.
- The server gets the answer straight from Google with the client secret, with state, nonce and PKCE. The browser never
  sees the secret. Without both keys the button is hidden.
- An account with the same email is connected only when Google runs the mailbox (gmail.com, or a company at Google). Others
  log in once the old way and connect Google in their settings.
- An account whose email nobody had confirmed loses its old password when the owner comes with Google, because a stranger
  may have made it.
- Members who join with Google have no password. They can choose one, and they close their account by typing their email.
- The privacy notice says what Google learns: a new version, the old one is kept.
- After an update run `python manage.py migrate`. Vercel does it by itself.

- Visitors see a small card "Continue with Google" on every page except the login pages. Closed, it stays away for a week
  (`localStorage`, no cookie).
- `clear_members` deletes all members who joined before a moment. It counts first and never touches newer members.

## Email (31 December 2026, asked for in the chat)

- New emails: welcome (once, after the address is confirmed) and thank you for a message or an enquiry. The thank-you repeats
  nothing that was typed, because anybody can type the address of somebody else.
- A payment gives one email, with thanks and the PDF invoice, instead of two. The notice inside the site stays.
- All emails share one design. A real mail server gets no sample or test addresses.
