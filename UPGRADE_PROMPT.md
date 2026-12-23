# GainzFit master upgrade prompt

Fix every known problem, add everything that is missing, replace the colours, and raise GainzFit to the quality of the best gym websites in the world.

Project: GainzFit (Django 5.2, 22 apps). Owner: Samir. Written: 23 December 2026. Based on a full check of the code, the database, the spec document and every page in the running site.

---

## How Samir uses this file

1. Save this file in the project folder, next to `manage.py`, with the name `UPGRADE_PROMPT.md`.
2. Make a safe copy first: commit your work, then create a branch with `git switch -c upgrade`.
3. Open your AI coding assistant in that folder and send this message:

   > Read UPGRADE_PROMPT.md from start to end. Then do Phase 0 only. When it is finished, show me the result and wait.

4. Look at the site after each phase. If you like it, send: `Good. Do the next phase.` If not, say what you want changed, and only then go on.
5. If the assistant cuts long files, tell it: "The file has 2335 lines. Read it in parts of 300 lines until the last line." After each new chat, let it read Parts 1, 4, 5 and 13, the section of the current phase in Part 11, and `docs/UPGRADE_LOG.md`.
6. Do not ask for all phases in one message. The work is too big for one step, and quality drops when an assistant rushes.
7. Some things only you can supply: real photos, real trainer profiles, real member stories with permission, payment keys, a WhatsApp Business account and a check by a lawyer and an accountant. Part 14 lists them. The site cannot reach top level without them, however good the code is.

Everything below this line is written to the AI coding assistant.

---

# Part 1. Your job and the rules

## 1.1 Your role

You are the lead engineer and the lead product designer of GainzFit. You have shipped booking products, payment systems and design systems before. You write simple Django code, you look at every page you change with your own eyes in a browser, and you do not call something finished until you have tested it.

GainzFit is one website for a chain of gyms in India. Visitors compare branches and plans and join. Members check in, book classes, follow programs, log workouts and food, and see progress. Trainers coach clients. Front-desk staff, branch managers and admins run the business.

## 1.2 What "top 1%" means here

"World class" is not a feeling. In this project it means that all of these are true at the same time:

1. **Trust.** A visitor sees real places, real people, real prices and honest numbers. Nothing on the live site looks like sample data.
2. **Speed.** On a mid-range Android phone on a mobile connection, the main content of every public page appears in less than 2.5 seconds, and every tap gets a visible answer within 200 milliseconds.
3. **Clarity.** A first-time visitor can say what the gym offers, what it costs and what to do next after five seconds on the home page.
4. **Few steps.** Joining takes no more than three screens. Booking a class takes two taps from the member home. Logging a set takes one tap when the numbers did not change.
5. **Own look.** Hide the logo and the site is still recognisable. It does not look like a template or like every other black and neon gym site.
6. **Access for everybody.** The site meets WCAG 2.2 AA, works with a keyboard and a screen reader, and works fully in Hindi and in English.
7. **Safe money and safe data.** No payment is ever lost, no refund is forgotten, no health record or progress photo is seen by the wrong person.
8. **Staff can run it.** A branch manager can do daily work without the Django admin and without a programmer.

Part 12 turns these into numbers you must measure.

## 1.3 Order of authority

When two instructions disagree, follow the higher one:

1. Laws, safety and privacy.
2. What Samir says in the chat.
3. This file.
4. The original spec document ("GainzFit master build prompt and gym website feature report").
5. The current code and README.
6. Your own preference.

This file changes the original spec in these places: colours, typography, the list of front-end libraries, page layouts, and the added functions in Part 7. Everything else in the original spec still holds.

## 1.4 Rules that protect what already works

The current code is in good condition. Your first duty is not to break it.

1. **Keep the architecture.** Django, templates, forms, class-based views, the ORM, HTMX. No separate REST API, no React, no Vue, no Node build step that the site needs at run time. Small JSON answers for the service worker, push messages and payment webhooks are allowed.
2. **Keep all 22 apps and their names.** Do not add a 23rd app. Put each new function in the app that owns the subject, as Part 7 says.
3. **Keep every class, method, function and URL name that exists today.** All 392 classes named in the original spec exist in the code with all their listed methods. If you must rename something, keep the old name as an alias and keep the old URL as a permanent redirect.
4. **Keep the split between files.** Business rules live in `services.py`. Views stay thin. Templates contain no business rules.
5. **Never edit a migration that is already committed.** Add new ones. Every new column needs a default or must allow empty values, so that the existing database can be upgraded without questions.
6. **Keep SQLite as the default database**, because the original task asks for it. Section 8.9 adds optional PostgreSQL through one environment variable.
7. **All 808 existing tests must pass after every phase.** When you change behaviour on purpose, change the test in the same commit and say why in the commit message. Never delete or skip a test to make the run green.
8. **No new Python package without a reason.** The allowed list is in section 8.10. Ask before you add anything else.
9. **No secrets in Git.** Keys go in `.env`. Add every new setting to `.env.example` with a comment that a beginner understands.
10. **No invented facts on the site.** Do not write fake reviews, fake member stories, fake member counts, fake awards, fake "as seen in" logos or fake trainer certificates. Where real content is missing, use the honest empty states in section 6.13. Demo data may exist only behind the demo flag from section 8.12, and it must be visibly marked as demo data.
11. **No em-dash decoration, no emoji as icons, no lorem ipsum.** Section 5.12 has the writing rules.
12. **Money uses `Decimal`.** Times are stored with a time zone and shown in Asia/Kolkata.
13. **Anything that changes data uses POST with CSRF protection.** The payment webhook is the only exception and is protected by its signature.

## 1.5 How you work in every phase

1. Read the part of this file that belongs to the phase, then read the existing code you will touch: the model, the service, the view, the template, the CSS and the tests.
2. Write a short plan: files to change, migrations, risks. Keep it under 25 lines.
3. Write or change the tests for new business rules first. Then write the code.
4. Run `python manage.py test`, `python manage.py check`, `python manage.py makemigrations --check --dry-run`, `ruff check .` and `black --check .`.
5. Start the server and look at every changed page at 360, 390, 768, 1024 and 1440 pixels wide, in light and in dark, as each role that can open it. Take screenshots and look at them. Fix what looks wrong before you report.
6. Update `docs/UPGRADE_LOG.md`: what changed, which issue numbers from Part 3 are closed, what is still open, which decision you made on your own.
7. Commit with the message given in Part 11.
8. Report in the format of Part 13 and stop.

If you run out of room in the middle of a phase, stop at a point where the tests pass, commit, and write in the log exactly where to continue.

## 1.6 When to ask and when to decide

Decide on your own when the choice is small and easy to undo. Write the choice in the log.

Ask Samir, with one short question and your recommendation, when the choice affects money, law, personal data, deleting data, a paid service, the brand name or the logo.

---

# Part 2. What exists today

Use this as your map. Check it against the code before you rely on it.

## 2.1 Facts about the project

| Item | State on 23 December 2026 |
| --- | --- |
| Framework | Python 3.11, Django 5.2.20, Bootstrap 5.3, HTMX 2, Chart.js, Leaflet, SortableJS, html5-qrcode, canvas-confetti |
| Apps | 22, all registered as `apps.<name>` |
| URL patterns | 193, including the media route |
| Templates | 266 HTML files |
| Tests | 808, all pass in about 22 seconds |
| Checks | `check` reports no issue, no missing migration, Ruff and Black are clean |
| Spec match | All 392 classes in the spec tables exist with all listed methods and functions |
| Page check | 172 page visits as visitor, member, trainer, front desk, manager and admin, in four combinations of screen and theme: no JavaScript error, no sideways scrolling, only two kinds of accessibility finding |
| Lighthouse, phone, development server | Home 83, plans 86, timetable 84 for performance. Largest Contentful Paint 4.1 s, 3.5 s and 3.6 s. Accessibility, best practices and SEO 100 |
| Database queries | 3 to 32 per page. The member dashboard is the heaviest with 32 |
| Git | Clean history, no secret and no database committed, pushed to GitHub |

This is important: **the base is strong.** The problems are the look, the lack of real content, a few serious production bugs, missing business functions around money and staff work, and the distance between "works" and "a pleasure to use".

## 2.2 Conventions you must follow

- CSS classes start with `gf-`. Design tokens are CSS variables that start with `--gf-` in `static/css/tokens.css`. Shared components are in `static/css/main.css`, and each app has its own small CSS file.
- JavaScript files are named `<app>-<feature>.js`, are plain modules without a framework, and use `window.gainz` for toasts and confetti.
- Template tags live in `apps/core/templatetags/gainz_tags.py`: `icon`, `card_art`, `art_url`, `inr`, `initials`, `tint`, `active_link`, `query_string`.
- HTMX views use `HTMXTemplateMixin` with `partial_template_name`.
- Role protection uses `MemberRequiredMixin`, `TrainerRequiredMixin`, `StaffRequiredMixin`, `RoleRequiredMixin`, `BranchScopedMixin`, and `ManagerRequiredMixin` in the administration app.
- Sample data comes from `python manage.py seed_demo`, which calls `demo.py` in each app.
- Private files live in `private_media/` and are served only by `ProtectedMediaView`.
- Scheduled work is done by management commands: `send_due_reminders`, `auto_checkout`, `generate_class_sessions`, `expire_subscriptions`.

## 2.3 Good parts you must keep

Do not rebuild these. Extend them.

- The injury-aware exercise swap that works on the dashboard, in the generator and in the program page.
- The workout logger that keeps sets on the phone when it is offline and sends each set only once.
- The rule that progress photos are never visible to staff.
- The rule that the front desk sees only a health flag and never the answers.
- The class booking service with spots, waitlist promotion, late-cancel rules and strikes.
- The payment service that checks the signature against its own order number, so a cheap order cannot pay for an expensive one.
- The start-up guard that refuses to run a live site with the dummy payment gateway.
- The number format for rupees with Indian grouping.
- The honest empty states and the plain writing style in most forms.
- The PIN lock on the kiosk, which does not reveal which member codes exist.

---

# Part 3. The audit: every mistake and every gap

Each finding has a number. Use the number in commits, tests and the log. "Severity" means: **Critical** = loses money, locks people out or leaks data. **High** = blocks a launch or clearly hurts sales. **Medium** = hurts quality. **Low** = polish.

## 3.1 Mistakes in the original document

The document was the plan. These errors in it caused some of the gaps in the site.

| No. | Mistake in the document | Correct rule from now on |
| --- | --- | --- |
| D1 | The 26 websites were not opened. The document says so itself, and rates W1 (rirlift.com) as "Low" confidence. | Treat the feature report as a list of ideas, not as proof. If you can open websites, check each site and write `docs/RESEARCH.md` with the date. If you cannot, do not claim that anything was checked. |
| D2 | The colour table fails its own quality rule. The light-theme accent `#0091B3` has a contrast of 3.47 to 1 on the page background, and `#E84A12` has 3.87 to 1 on white. The rule in the same document asks for 4.5 to 1. The developer had to repair the accent in code. | Use the tokens in Part 4. Each pair there was calculated. |
| D3 | The main colour may never be used as text on white, by the document's own note. Lime on white has a contrast of 1.19 to 1. A brand colour that cannot be used on half of the site is the wrong brand colour. | The new main colour works as a button, as text and as a line in both themes. |
| D4 | Function 42 "Heart-rate zones" is assigned to `workouts`, but the class tables contain no field for heart rate. Only effort points exist. | Built in section 7.11. |
| D5 | Function 64 "Ratings and reviews" is assigned to trainers and classes, but no class exists for class reviews. | Built in section 7.12. |
| D6 | The permission table lets a branch manager manage branch staff, trainer profiles, availability and sessions. The class tables contain no page for it, and `/admin/` is closed to managers. | Built in section 7.5. |
| D7 | "Memberships with automatic monthly billing" appears in the report about Mindbody (W25) but was lost in the feature table. The field `auto_renew` only prepares an unpaid renewal. | Built in section 7.3. |
| D8 | Payments are described without a webhook, without refunds and without credit notes. | Built in sections 7.1 and 7.2. |
| D9 | There is one GST number for the whole company. In India a GST registration belongs to a state, and the sample branches are in Karnataka, Delhi, Telangana and Maharashtra. | Built in section 7.4. |
| D10 | The library list names GSAP, ScrollTrigger, AOS, Alpine, Swiper, Lottie and Flatpickr. Together they would make every page slower for effects that CSS can do today. The developer rightly left them out. | They stay out. Section 8.1 has the allowed list. |
| D11 | Legal pages, consent records, backups, error monitoring, caching, compression and a deployment recipe are missing. | Built in Parts 7, 8 and 10. |
| D12 | The document asks for tests, coverage and accessibility, but gives no speed budget. | Part 12 has a budget. |

## 3.2 Critical and high problems in the running site

| No. | Severity | Problem | Evidence | Phase |
| --- | --- | --- | --- | --- |
| B1 | Critical | **All visitors share one address behind a proxy.** `client_ip()` in `apps/core/utils.py` returns only `REMOTE_ADDR`. On a real host this is usually the address of the load balancer. The login lock counts wrong tries per address: ten wrong passwords by anybody in 15 minutes lock the login for every member and every staff account. The enquiry limit is five per hour per address: after five leads in one hour, the site refuses all further customers. | Reproduced in a test: enquiries from different visitors behind one proxy address, the sixth and later ones got status 429. | 1 |
| B2 | Critical | **The same bug exists on the gym Wi-Fi.** Even with the right address, all members in one gym share it. Ten mistyped passwords in the changing room close the login for the whole branch. | `LoginForm.clean()` counts by address only, never by account. | 1 |
| B3 | Critical | **A paid order can stay unpaid in the system.** There is no payment webhook. The membership starts only when the browser returns to the site. If the phone loses its connection after the UPI payment, the member has paid and has no membership. | No webhook route or handler exists in the code. | 1 |
| B4 | Critical | **The kiosk tablet is logged in as staff.** The kiosk page needs a front-desk login. Anybody at the entrance can type another address into the browser and open the member list, phone numbers and health flags. | `KioskCheckInView` uses `StaffRequiredMixin`. | 1 |
| B5 | High | **Refunds do not exist.** An admin can change a payment to "Refunded" in `/admin/`, but this does not return money, does not end the membership, does not put stock back, does not restore credits and creates no credit note. When a transfer fails, the site tells members to ask the front desk for a refund, and the front desk has no such function. | No code reacts to `Payment.Status.REFUNDED`. | 1 |
| B6 | High | **GST may be wrong on every price.** Plans use 18%. India lowered the GST on gym and fitness services in September 2025, to 5% without input tax credit according to the published change. | Demo plans: 24,000 plus 18% is shown as ₹28,320. An accountant must confirm the rate. | 1 |
| B7 | High | **No legal pages.** No terms, privacy notice, refund and cancellation policy, shipping policy or cookie notice exist. Payment providers in India normally ask for these pages before they activate an account, and the site collects health data. | Search for "terms" and "privacy" finds no page. Sign-up asks for no consent. | 1 |
| B8 | High | **Contact messages disappear.** The contact form promises a reply within one working day, but nobody gets a notification and only an admin in `/admin/` can see the message. | `ContactView.form_valid()` only saves. | 1 |
| B9 | High | **Lost emails are silent.** `send_templated_email()` uses `fail_silently=True`. If the mail server refuses the verification email, a new member can never log in and nobody knows. | `apps/core/utils.py`. | 1 |
| B10 | High | **No logging, no error report, no cache setup, no file versioning.** `LOGGING`, `CACHES` and `STORAGES` are not set. Without a shared cache, the PIN lock works per process only. Without versioned file names, visitors keep old CSS after an update. | `settings.py`. | 1 |
| B11 | High | **A branch manager cannot run a branch.** Class schedules, class types, studios, facility slots, videos, plans, coupons, class packs, PT packages, products, stock, recipes, meal plans, foods, challenges, badges, stories, questions, jobs, equipment, commission rules and staff accounts can be changed only in `/admin/`, and managers cannot open `/admin/`. | `is_staff` is False for managers, and `/admin/` redirects them to the login. | 8 |
| B12 | High | **Guest passes are sold but do not exist.** Plans can list a number of guest passes, and a gym news entry in the sample data tells members that the passes are in their account. No page, model or check-in rule supports them. | `guest_passes` is only printed in the plan table. | 6 |
| B13 | High | **One stock number for six branches.** `Product.stock` is one number, while customers choose a pickup branch. The site can sell an item for pickup in Powai that lies in Delhi. | `apps/store/models.py`. | 8 |
| B14 | Medium | **The newsletter collects addresses and never sends anything.** There is no sending function and no unsubscribe link. | `apps/blog/services.py`. | 9 |
| B15 | Medium | **Cancelling ends access today**, even when the member has paid for months. Leading gyms let the member keep access until the end of the paid time. | Text and code of `CancelMembershipView`. | 5 |
| B16 | Medium | **No way to report a post or block a person** in the community. | `apps/community`. | 6 |
| B17 | Medium | **Staff accounts have no second factor** although they open health and payment data. | `apps/accounts`. | 1 |
| B18 | Medium | Reminder emails contain no link when `SITE_URL` is empty on the live site, and nothing warns about it. | `absolute_link()` returns an empty text. | 1 |
| B19 | Low | Line endings are mixed (Windows and Unix). On a Linux machine Git shows 40 changed files that did not really change. | No `.gitattributes`. | 0 |
| B20 | Low | The zip file of the project contained `.env`, the database, invoices and private photos. | The zip itself. | 0 |

## 3.3 Design problems

| No. | Severity | Problem | Phase |
| --- | --- | --- | --- |
| U1 | High | **The colours fight each other.** Volt lime, ember orange, aqua, purple, pink, red and green appear on one screen, on a nearly black blue background. Every button, tab, ring, badge and border shouts in lime, so nothing leads the eye. The look says "gaming keyboard", not "premium gym". | 2 |
| U2 | High | **There is not one human being on the site.** All pictures are 3D drawings of equipment. The best gym sites sell people, energy and places. | 2 and 4 |
| U3 | High | **Six branches, one picture.** The same drawing stands for all six branches, for the plans page, for "About us" and for the virtual tour. A visitor cannot see what any branch looks like. | 4 |
| U4 | High | **Trainers are two letters in a circle.** Nobody pays ₹1,200 an hour for "AM". | 4 |
| U5 | High | **The home page shows small numbers proudly.** "8 Members" counts up in large type directly under the hero. It is honest, but it is the wrong thing to show. | 4 |
| U6 | High | **Sample text is public.** The story block says "This is sample text. Replace it in the admin". | 4 |
| U7 | High | **Logged-in people get the marketing site.** Members, trainers and staff see the full public menu (Train, Classes, Trainers, Branches, Plans, Community, Store, Blog) and the full footer with newsletter form on every work page. The things they need are hidden in a small account menu. | 3 |
| U8 | High | **"Community" in the public menu leads to a login wall.** So do gift cards, the café, recipes, meal plans, the leaderboard and challenges. Visitors hit a login page instead of a reason to join. | 3 and 4 |
| U9 | Medium | **Capital letters everywhere.** Bebas Neue has no small letters. "73 g" of protein becomes "73 G", "ml" becomes "ML", names lose their shape and Hindi headings do not match. | 2 |
| U10 | Medium | **Everything is a card.** Boxes inside boxes with a border, a gradient, a shadow and a glow. Pages have no rhythm. | 2 |
| U11 | Medium | **Empty holes in the layout.** Five programs in a row of four, three class packs with a gap, the community feed in the left half with an empty right half, the exercise page with a large empty area under "Common mistakes". | 4 and 6 |
| U12 | Medium | **The floating "Ask us" button covers content on phones**: the "Choose Pro annual" button, the "Next week" button, prices and trainer names. | 3 |
| U13 | Medium | **The phone timetable starts on Monday.** On a Wednesday the visitor scrolls through Monday and Tuesday first, all greyed out. | 4 |
| U14 | Medium | Prices show paise: "₹2,556.67 a month". No good price list does that. | 5 |
| U15 | Medium | The navigation bar has 13 items on the desktop. | 3 |
| U16 | Medium | The dark theme is forced. The site ignores the setting of the visitor's device. | 2 |
| U17 | Medium | Map pins are the default blue Leaflet pins. Pins of branches in the same city overlap, so one of them can hardly be tapped. | 4 |
| U18 | Medium | "Virtual tour" is six links called "Street view of the area" that leave the site for Google Maps. | 4 |
| U19 | Medium | Blog articles are one grey block. Headings, lists and pictures inside an article are not possible, because the text is printed as plain paragraphs. | 4 |
| U20 | Medium | Charts use one bright aqua bar for everything and show no target, no comparison and no conclusion. | 6 and 8 |
| U21 | Low | The scrollbar area of the weight table on `/progress/` cannot be reached with the keyboard on phones. | 9 |
| U22 | Low | Confirm questions use the grey browser dialog in 20 places. | 2 |
| U23 | Low | The program ring says "25% time passed". Members want to know how many workouts they did. | 6 |
| U24 | Low | Habits need typing a number and pressing Save. One tap should be enough. | 6 |
| U25 | Low | At least 52 places outside `tokens.css` contain the old colours as fixed values, in 19 files including all emails, the error page, the app manifest and the recap picture. | 2 |

## 3.4 Missing content

| No. | Gap | Count today | Target before launch |
| --- | --- | --- | --- |
| C1 | Exercises with a video or a moving picture | 0 of 84 | 84 of 84 |
| C2 | Foods with a barcode | 0 of 97 | At least 200 packaged foods with a barcode, entered from the real pack |
| C3 | Branch photos | 0 | At least 8 per branch |
| C4 | Trainer photos | 0 | 1 portrait and 1 action photo per trainer |
| C5 | Trainer reviews | 0 | Real ones only, asked for after each session |
| C6 | Member stories | 1 sample | At least 6 real ones with written permission |
| C7 | Published programs | 5 | 16, listed in section 9.3 |
| C8 | Recipes | 6 | 30 |
| C9 | Articles | 6 | 20 |
| C10 | Class videos | 5 links to videos of other people on YouTube | 12 own videos, or remove the page from the menu |
| C11 | Hindi | 5 of 266 templates and 94 texts | Every page a member or visitor can open |
| C12 | Page descriptions for search engines | 16 of 38 public pages share one general text | Every page has its own |
| C13 | Link previews (Open Graph) and canonical addresses | 0 pages | All public pages |

## 3.5 Missing functions compared with the best gym platforms

These are in addition to the 75 functions of the original table. Part 7 specifies each one.

1. Payment webhook and daily reconciliation.
2. Refunds with credit notes.
3. Automatic monthly payment (UPI Autopay and card mandate).
4. GST registration per state and per branch.
5. A "Manage" area for branch managers.
6. Staff invitations, roles and two-step login.
7. Guest passes that really work.
8. Class reviews and a "how was it" question after class.
9. Heart-rate zones, live from a chest strap or typed in.
10. Supersets, plate calculator, fast set logging.
11. A guided start: "Find your plan" in six questions.
12. Search across the whole site.
13. Real 360 degree tours inside the site.
14. Push messages on the phone.
15. WhatsApp and SMS through a real provider.
16. Newsletter and automatic campaigns, for example "we miss you".
17. Quiet-hour alert: "Your gym is under 40% now".
18. "My usual class": automatic booking of the same class each week.
19. Calendar subscription for all bookings.
20. Stock per branch.
21. Corporate and student pages with proof of status.
22. Reporting and blocking in the community.
23. Job applications with a CV upload.
24. A yearly recap for members.
25. Legal pages with versions and a record of consent.
26. Health check, backups and error monitoring.

---

# Part 4. New colours and design tokens

## 4.1 The idea: stadium floodlight

The old look was neon lime on black. The new look comes from Indian sport: the deep blue of the national team shirts, the marigold of a victory garland, and the white chalk on a lifter's hands. Four words describe it: **chalk, ink, cobalt, marigold.**

- **Chalk** is the ground: a cool, clean off-white that lets photos and people carry the energy.
- **Ink** is the text and the dark theme: a blue-black, never pure black.
- **Cobalt** is the only colour for action. If something is cobalt, you can press it, or it is your own progress.
- **Marigold** is the medal. It appears only when a person earned something: a personal record, a streak, a badge, a finished goal, the "Most popular" mark. If marigold is on every screen, it is worth nothing.

The light theme is the main theme. The dark theme is equal in quality, for people who train at night. Follow the setting of the device until the visitor chooses.

## 4.2 Rules for colour

1. One screen has one main action, and only that action is a filled cobalt button. All others are outlined or plain text.
2. Marigold covers at most 3% of a screen. Never use it as a background for a section, for a normal button or for text on white. For marigold text use the token `--gf-gold-text`.
3. No gradient on buttons, cards, bars or backgrounds. No glow. No coloured shadow.
4. No lime, no aqua, no orange, no purple in the interface. Purple, pink, teal and the others exist only in the small markers of class types.
5. Colour is never the only carrier of a meaning. "Full", "Late" and "Paid" also have a word or an icon.
6. Photos are natural. Do not lay a blue filter over them.
7. Green, amber and red are only for state: good, warning, problem. They are never decoration.
8. In the dark theme, do not turn everything blue. Surfaces are ink, text is chalk, and only actions are cobalt.

## 4.3 Tokens

All pairs below were calculated with the WCAG formula and then tried on a copy of the real site: 172 page visits in the light theme and 172 in the dark theme were tested with axe-core. The only contrast error left was white text on a light square in the workout calendar. Section 4.5 fixes it.

| Token | Light | Dark | Used for |
| --- | --- | --- | --- |
| `--gf-bg` | `#F4F6FA` | `#0A0F1F` | Page background |
| `--gf-surface` | `#FFFFFF` | `#121930` | Cards, menus, sheets |
| `--gf-surface-2` | `#E9EDF5` | `#1B2442` | Inputs, table head, hover, empty part of bars |
| `--gf-border` | `#CBD3E1` | `#2C3759` | Quiet lines between things |
| `--gf-border-strong` | `#7A869C` | `#6A789E` | Borders of inputs and outlined buttons, at least 3 to 1 |
| `--gf-text` | `#0D1326` | `#F3F5FB` | Main text |
| `--gf-text-muted` | `#4A5672` | `#A6B1CE` | Labels, captions, help text |
| `--gf-primary` | `#1F3FE0` | `#4A66FF` | Main button, own progress, active tab |
| `--gf-primary-hover` | `#1832B8` | `#3D58EE` | Main button under the pointer |
| `--gf-on-primary` | `#FFFFFF` | `#FFFFFF` | Text on cobalt |
| `--gf-primary-text` | `#1F3FE0` | `#93A7FF` | Links and cobalt text |
| `--gf-primary-soft` | `#E4E9FD` | `#1D2A5E` | Selected row, chosen filter, soft icon ground |
| `--gf-gold` | `#FFB21A` | `#FFB21A` | Medal, record, streak |
| `--gf-on-gold` | `#0D1326` | `#0D1326` | Text on marigold |
| `--gf-gold-text` | `#8A5200` | `#FFC451` | Marigold as text |
| `--gf-success` | `#0B7A4B` | `#3DD68C` | Success, crowd under 50% |
| `--gf-warning` | `#9A5B00` | `#FFB454` | Warning, crowd 50 to 80% |
| `--gf-danger` | `#C2203A` | `#FF7A8A` | Error, crowd above 80%, delete |

Measured contrast, lowest value on any of the three grounds (background, surface, surface 2):

| Text | Light | Dark |
| --- | --- | --- |
| Main text | 15.7 | 14.0 |
| Muted text | 6.3 | 7.1 |
| Cobalt text | 6.3 | 6.7 |
| Marigold text | 5.4 | 9.6 |
| Success | 4.6 | 8.1 |
| Warning | 4.6 | 8.6 |
| Danger | 5.0 | 6.1 |
| Strong border | 3.1 | 3.5 |
| White on the main button | 7.4 | 4.5 |
| Ink on marigold | 10.2 | 10.2 |

Class types. Each colour is used only for a 10 pixel marker, a 4 pixel line at the left of a timetable entry, or a small icon. It is never a card background.

| Class type | Light | Dark |
| --- | --- | --- |
| Strength | `#C2410C` | `#FF9A62` |
| HIIT | `#B4006B` | `#FF7EB6` |
| Cardio | `#0369A1` | `#5CC8F5` |
| Yoga | `#6D3FC9` | `#B9A2FF` |
| Dance | `#B0307A` | `#F59AD0` |
| Boxing | `#B91C1C` | `#FF8A8A` |
| Recovery | `#0F766E` | `#5ED6BE` |

`ClassType.colour` stores a fixed hex value today, with the old lime as its default. Add the field `ClassType.tone` with the seven choices of the table, fill it in a data migration from the closest old colour, and let templates print `var(--gf-class-<tone>)`. Keep `colour` in the database for old data, and stop using it in templates.

## 4.4 The new `static/css/tokens.css`

Start from this file. The old names stay, so that existing CSS keeps working while you move it over. At the end of Phase 2, delete the block "Old names" and every use of them.

```css
/* GainzFit design tokens, version 2: chalk, ink, cobalt, marigold.
   Light is the main theme. Dark swaps values only. */
:root,
[data-bs-theme="light"] {
  color-scheme: light;
  --gf-bg: #F4F6FA;
  --gf-surface: #FFFFFF;
  --gf-surface-2: #E9EDF5;
  --gf-border: #CBD3E1;
  --gf-border-strong: #7A869C;
  --gf-text: #0D1326;
  --gf-text-muted: #4A5672;
  --gf-primary: #1F3FE0;
  --gf-primary-hover: #1832B8;
  --gf-on-primary: #FFFFFF;
  --gf-primary-text: #1F3FE0;
  --gf-primary-soft: #E4E9FD;
  --gf-gold: #FFB21A;
  --gf-on-gold: #0D1326;
  --gf-gold-text: #8A5200;
  --gf-success: #0B7A4B;
  --gf-warning: #9A5B00;
  --gf-danger: #C2203A;
  --gf-scrim: rgba(13, 19, 38, .55);

  --gf-class-strength: #C2410C;
  --gf-class-hiit: #B4006B;
  --gf-class-cardio: #0369A1;
  --gf-class-yoga: #6D3FC9;
  --gf-class-dance: #B0307A;
  --gf-class-boxing: #B91C1C;
  --gf-class-recovery: #0F766E;

  --gf-heat-1: #DDE3FB;
  --gf-heat-2: #A9B8F6;
  --gf-heat-3: #6C85EF;
  --gf-heat-4: #1F3FE0;

  --gf-shadow-1: 0 1px 2px rgba(13, 19, 38, .06);
  --gf-shadow-2: 0 12px 32px -12px rgba(13, 19, 38, .22);

  --gf-font: "Archivo", "Noto Sans Devanagari", system-ui, sans-serif;
  --gf-space-1: .25rem; --gf-space-2: .5rem;  --gf-space-3: .75rem;
  --gf-space-4: 1rem;   --gf-space-5: 1.5rem; --gf-space-6: 2rem;
  --gf-space-7: 3rem;   --gf-space-8: 4.5rem; --gf-space-9: 7rem;
  --gf-radius-1: 6px; --gf-radius-2: 10px; --gf-radius-3: 16px;
  --gf-ease: cubic-bezier(.2, .7, .2, 1);
  --gf-fast: 120ms; --gf-normal: 220ms; --gf-slow: 420ms;
}

[data-bs-theme="dark"] {
  color-scheme: dark;
  --gf-bg: #0A0F1F;
  --gf-surface: #121930;
  --gf-surface-2: #1B2442;
  --gf-border: #2C3759;
  --gf-border-strong: #6A789E;
  --gf-text: #F3F5FB;
  --gf-text-muted: #A6B1CE;
  --gf-primary: #4A66FF;
  --gf-primary-hover: #3D58EE;
  --gf-primary-text: #93A7FF;
  --gf-primary-soft: #1D2A5E;
  --gf-gold-text: #FFC451;
  --gf-success: #3DD68C;
  --gf-warning: #FFB454;
  --gf-danger: #FF7A8A;
  --gf-scrim: rgba(3, 6, 15, .7);

  --gf-class-strength: #FF9A62;
  --gf-class-hiit: #FF7EB6;
  --gf-class-cardio: #5CC8F5;
  --gf-class-yoga: #B9A2FF;
  --gf-class-dance: #F59AD0;
  --gf-class-boxing: #FF8A8A;
  --gf-class-recovery: #5ED6BE;

  --gf-heat-1: #1F2A55;
  --gf-heat-2: #2F429A;
  --gf-heat-3: #4A66FF;
  --gf-heat-4: #A9B8FF;

  --gf-shadow-1: none;
  --gf-shadow-2: 0 16px 40px -16px rgba(0, 0, 0, .7);
}

/* Names that point to other names. They stand on every element with a theme, because a
   dark section inside a light page must work them out again. */
:root,
[data-bs-theme] {
  --gf-heat-0: var(--gf-surface-2);

  /* Old names. Remove at the end of Phase 2. */
  --gf-secondary: var(--gf-gold);
  --gf-accent: var(--gf-primary-text);
  --gf-lime-text: var(--gf-primary-text);
  --gf-card: var(--gf-surface);
  --gf-edge: transparent;
  --gf-shadow: var(--gf-shadow-1);
  --gf-glow: var(--gf-shadow-2);
  --gf-button: var(--gf-primary);
  --gf-wash: none;
  --gf-font-head: var(--gf-font);
  --gf-font-body: var(--gf-font);
}
```

Keep the third block separate. If you move these names into the first block, the dark hero inside a light page takes the light values.

Note about the old file: there, `:root` meant dark. Here `:root` means light. Check every place that relied on the old default, above all `base.html`, the kiosk, the error pages and the offline page.

## 4.5 Where text sits on a coloured ground

- Workout calendar and attendance heatmap: use ink text on levels 0 to 3 in the light theme and white text on level 4. In the dark theme use white on levels 0 to 3 and ink on level 4. Lowest contrast in this set: 4.5 to 1.
- Never colour a bar with cobalt and write cobalt text on it.
- Text over a photo needs a real dark area in the photo or an ink scrim. Check the contrast at the brightest point under the text, not at an average point.

## 4.6 Replace every old colour

Run this search and work through all results. At the end it must return nothing outside migrations and `docs/`:

```
grep -rniE "#(C6FF00|FF5A1F|00D1FF|0B0F14|141A22|1C2430|07090C|D8FF4D|B9F000|5F7A00|232C37|C3CCD5|2A3441|9AA7B4)|198, ?255, ?0" static templates apps
```

Places that are easy to forget:

1. `static/css/main.css`, `members.css` and `trainers.css`: fixed hex values in the hero, the page header, the dashboard head, the portrait and the cards.
2. `static/js/main.js`: confetti colours. New: cobalt, marigold, chalk.
3. `static/js/progress-recap.js`: the picture that members share is drawn on a canvas with the old colours. Redraw it as section 6.9 says.
4. `apps/core/views.py`: `theme_color` and `background_color` in the web manifest. The light value is `#F4F6FA`.
5. `templates/base.html`: `<meta name="theme-color">`. Use two tags with `media="(prefers-color-scheme: ...)"`.
6. `templates/500.html` and `templates/core/offline.html`: they carry their own CSS.
7. All files in `templates/emails/`: emails cannot use CSS variables. Use the light values, a white content area, one cobalt button and no dark background.
8. The PDF of the invoice and the PDF of the program, both drawn with ReportLab.
9. `apps/classes/demo.py`, `apps/progress/demo.py` and the default of `ClassType.colour`.
10. `static/img/favicon.svg`, `icon-192.png` and `icon-512.png`: a cobalt square with a white mark. Add a maskable icon with a safe area.
11. The 30 pictures in `static/img/art/`: they have lime and orange light baked in. Section 5.9 replaces them.
12. The muscle figures in `static/img/muscles/`: the lit muscle is lime. Make it cobalt, or better, make the 13 files one SVG that takes `currentColor`.
13. The chart colours in `progress-charts.js` and `administration-charts.js`: read them from the CSS variables at draw time, and again when the theme changes.

## 4.7 If Samir does not like cobalt

Cobalt and marigold is the recommended set. Do not offer the sets below unless Samir asks for another colour. Because the whole site uses tokens, a change is a swap of a few values. Both sets were calculated and pass 4.5 to 1 for text.

**Set B, "Maroon and brass".** Warm, classic, close to a heritage sports club.

| Token | Light | Dark |
| --- | --- | --- |
| Background, surface, surface 2 | `#F7F5F6`, `#FFFFFF`, `#EEE9EB` | `#150D11`, `#20151A`, `#2C1E24` |
| Text, muted | `#1C1217`, `#5E4E55` | `#F8F2F4`, `#BFAAB2` |
| Primary button, primary text | `#8E1B3A`, `#8E1B3A` | `#C2315B`, `#FF9DB5` |
| Gold, gold text | `#E3A62B`, `#7A5200` | `#E3A62B`, `#F0BE55` |

**Set C, "Graphite and flag red".** Black and white with one red. The most quiet and expensive look, and it needs very good photos to live.

| Token | Light | Dark |
| --- | --- | --- |
| Background, surface, surface 2 | `#F5F6F7`, `#FFFFFF`, `#EAECEF` | `#0E0F12`, `#17191E`, `#22252C` |
| Text, muted | `#16181D`, `#535A66` | `#F2F3F5`, `#A9AFBA` |
| Primary button and its text | `#16181D`, `#FFFFFF` | `#F2F3F5`, `#16181D` |
| Medal colour, medal text | `#D62839`, `#B51F2F` | `#E5384A`, `#FF8792` |

In set C the danger colour and the medal colour are both red. Use an icon and a word to keep them apart.

---

# Part 5. Design system

## 5.1 Typography

Use one family: **Archivo** as a variable font with weight 100 to 900 and width 62 to 125. It was made for screens, has strong wide capitals for headlines, a calm normal width for text, and figures of equal width for timers and tables. Hindi uses **Noto Sans Devanagari**.

1. Host the fonts in `static/fonts/` as WOFF2. Take them from the packages `@fontsource-variable/archivo` (files `archivo-latin-wdth-normal.woff2`, about 90 KB, and `archivo-latin-ext-wdth-normal.woff2`, about 86 KB) and `@fontsource-variable/noto-sans-devanagari`. Keep the licence files next to them.
2. The rupee sign is in the "latin-ext" file. Give that file a `unicode-range` that contains `U+20B9`, or subset the font and put the rupee sign into the main file. Test this: a price must not flash in another font.
3. Remove the three links to Google Fonts. This saves a connection, works offline and keeps visitor addresses from Google.
4. Preload only the main Latin file. Use `font-display: swap` and set `size-adjust` on the fallback, so that the page does not jump.

Type scale. Sizes are for phones and for screens from 992 pixels.

| Style | Phone | Desktop | Weight, width | Line height, tracking | Use |
| --- | --- | --- | --- | --- | --- |
| Display | 44 | 88 | 800, 118% | 0.98, -0.03em | One headline on the home page and on campaign pages |
| Title 1 | 32 | 48 | 750, 112% | 1.05, -0.02em | Page title |
| Title 2 | 24 | 32 | 700, 108% | 1.15, -0.015em | Section title |
| Title 3 | 18 | 20 | 650, 104% | 1.25, -0.005em | Card title |
| Body | 16 | 16 | 400, 100% | 1.6, 0 | Text |
| Body large | 18 | 20 | 400, 100% | 1.55, 0 | Introductions |
| Label | 14 | 14 | 550, 100% | 1.35, 0 | Form labels, table head, tabs |
| Caption | 13 | 13 | 450, 100% | 1.4, 0 | Help text. Never smaller than 13 |
| Number XL | 48 | 72 | 750, 100%, tabular | 1, -0.03em | Rest timer, weight in the logger, one main number |
| Number M | 24 | 28 | 700, 100%, tabular | 1.1, -0.02em | Tiles and rings |

Rules:

- Sentence case everywhere. No text in capital letters except short codes such as "GF-000123" and the unit "RIR".
- Units keep their real form: `73 g`, `1,000 ml`, `80 kg`, `45 min`. Put a narrow no-break space before the unit. Write a template filter `unit` for this.
- `font-variant-numeric: tabular-nums` for timers, tables, prices in columns and set rows.
- Lines of text are between 45 and 75 characters long. Set `max-width: 68ch` on articles, answers and descriptions.
- `text-wrap: balance` on headings and `text-wrap: pretty` on paragraphs.
- Hindi needs more room: line height 1.75 for body text and 1.35 for headings, no negative tracking, weight 600 for headings.
- The names of trainers and members are never cut in the middle. Let them wrap.

## 5.2 Layout and space

- The page grid has 12 columns, a maximum width of 1240 pixels, a gutter of 24 pixels on desktop and 16 on phones, and 20 pixels of page margin on phones.
- Use the spacing tokens. The space inside a group is always smaller than the space between groups. Sections on public pages are 72 to 112 pixels apart on desktop and 48 to 64 on phones.
- **Use fewer boxes.** A card is for one object that can be opened, compared or moved: a class, a plan, a product, a person. Text, lists of facts, forms and tables sit directly on the page, divided by space or by one thin line. Never put a card inside a card.
- **No holes in grids.** Choose the number of columns from the number of items: 2 or 4 items give two columns, 3 or 6 give three, 5 gives one large and four small, 7 gives one large and six small. Write the include tag `{% grid_class items %}` that returns the class.
- Public pages change their rhythm. Do not repeat "title at the left, link at the right, row of cards" from top to bottom. Part 6 gives each section its own form.
- Work pages for staff are dense: 14 pixel labels, 40 pixel rows, filters in one line, no picture banner.

## 5.3 Shape and depth

- Radius: 6 for small things (inputs in tables, chips), 10 for buttons and inputs, 16 for cards, sheets and pictures. Nothing is a full pill except a switch and a count badge.
- Depth: level 0 has no shadow and lies on the page. Level 1 has a thin border and `--gf-shadow-1`. Level 2 is only for things that float: menus, sheets, dialogs, toasts, a card while it is dragged.
- Hover on a card changes the border colour and, if there is a photo, scales the photo to 1.03. The card itself does not jump up.

## 5.4 Buttons

| Kind | Look | Use |
| --- | --- | --- |
| Primary | Cobalt fill, white text | The one main action of the screen |
| Secondary | Strong border, main text, no fill | Other actions |
| Quiet | No border, cobalt text | Actions in rows and cards |
| Danger | Danger colour as border and text. Filled only inside the confirm dialog | Delete, cancel membership |
| Icon | 44 by 44 pixels, with an accessible name and a tooltip | Close, more, remove |

- Heights: 48 pixels for the main action on phones, 44 standard, 36 in dense staff tables with at least 24 by 24 pixels of free target and 8 pixels of distance.
- States: rest, hover, focus, pressed, busy, disabled. A busy button keeps its width, shows a small spinner and the words of the action ("Booking..."), and cannot be pressed twice.
- The label is a verb with its object: "Book this class", "Pay ₹2,950", "Save set". Never "Submit", "OK", "Click here".
- On phones the main action of a flow stays in a bar at the bottom of the screen, above the tab bar, with the safe area of the phone added.

## 5.5 Forms

- One column. Labels above the field and always visible. Mark optional fields with "(optional)" and do not mark required ones with a star.
- Use the right keyboard: `inputmode="numeric"` for codes, `inputmode="decimal"` for weights, `type="tel"` for phones, `autocomplete` for names, emails, one-time codes and addresses.
- Check a field when the visitor leaves it, not while he types. Show the error under the field, in words that say how to fix it. Move the focus to the first field with an error after sending.
- Keep everything that was typed when the server refuses a form.
- Replace long select boxes: up to 5 choices become radio cards or a segmented control, more than 12 choices become a searchable list (section 7.10).
- Dates: offer the next useful days as buttons first ("Today", "Tomorrow", "Sat 26"), then the normal date field of the browser.
- Phone numbers show `+91` as a fixed prefix and accept spaces.

## 5.6 Components to build or rebuild

Create one template file per component in `templates/components/` and one page `/staff/styleguide/`, open to admins only, which shows every component in every state, in both themes, with the token names. This page is your test bench.

1. **App bar for phones.** Page title, one action at the right, back arrow on inner pages. It replaces the public navbar for logged-in people.
2. **Side navigation** for staff and trainers from 992 pixels, with groups, icons, counts and the branch switcher on top.
3. **Tab bar for members**, five entries, with a raised check-in button in the middle (section 6.8).
4. **Segmented control** for two to four views of the same thing.
5. **Tabs** as text with a line under the active one. Not as filled pills.
6. **Filter bar.** The two most used filters are visible, the others open in a sheet. Chosen filters appear as chips that can be removed, with "Clear all". The number of results updates live.
7. **Sheet.** A panel that comes from the bottom on phones and from the right on desktop. Use the HTML `<dialog>` element. It closes with Escape, with a tap outside and with the back button, and returns the focus.
8. **Confirm dialog.** It replaces the browser dialog in all 20 places with `data-confirm` and in the one with `hx-confirm`. Title as a question, one sentence on the result, a button that names the action: "Delete post" and "Keep it".
9. **Toast with undo.** For removing a set, a food entry, a habit, a cart item. Wait 6 seconds before the change is final, or offer a restore action.
10. **Stat.** One number, one label, one comparison ("12% more than last week") and an optional small line. No icon, no glow.
11. **Progress ring.** Only for a goal with an end. Rounded end, 8 pixel line, number in the middle.
12. **Meter** for crowd and capacity, with a word next to the number: "Quiet, 23%".
13. **Class row** for the timetable: time, name, trainer, room, places, button. One line on desktop, two lines on phones.
14. **Person.** Photo, name, role. When there is no photo, show the first letter on a soft neutral ground, all in the same colour.
15. **Price.** Rupees without paise, period, GST note. Struck-out old price only when it was really asked before.
16. **Skeleton.** Grey shapes in the form of the content, shown when HTMX needs longer than 300 milliseconds.
17. **Empty state.** One sentence that says what will be here, and one action. A small line drawing is allowed, a large icon in a box is not.
18. **Stepper** for join, sign-up and checkout: "Step 2 of 3".
19. **Rating** with five stars as radio buttons and words: "Good".
20. **Before and after slider**, usable with the keyboard, with labels "Before" and "After" on the pictures.
21. **Banner** for the state of the account: "Your membership ends in 5 days", with one action.
22. **Command search** (section 7.9).

## 5.7 Icons

One set of line icons, 24 by 24, 1.75 pixel line, round ends, in `static/img/icons.svg`. Draw the missing ones in the same way. An icon in the interface has a word next to it or an accessible name. Do not put icons in coloured squares.

## 5.8 Motion

Motion explains what happened. It is not decoration.

| Moment | Motion | Time |
| --- | --- | --- |
| Button pressed | Scale to 0.98 | 120 ms |
| Sheet and dialog | Slide 24 pixels and fade | 220 ms |
| Change of list by HTMX | Old rows fade out, new rows fade in, no jump of height | 150 ms |
| Page to page | View Transitions of the browser, simple cross-fade. The photo of a class or trainer moves from the card to the page | 220 ms |
| Set saved | The new row slides in, the volume number counts to its new value | 220 ms |
| Personal record | Marigold line runs once around the row, medal appears, phone vibrates twice, confetti only for a new best in a main lift | 900 ms |
| Booking done | Check mark draws itself | 420 ms |
| Ring and bar | Fill from the old value to the new value, not from zero each time | 420 ms |
| Rest timer | Smooth ring, last 3 seconds pulse | continuous |
| Home page | One orchestrated entrance of the headline. Nothing else moves on scroll | 600 ms |

- Remove the class `gf-reveal`, which hides sections until the visitor scrolls. It delays content, and pictures of the page show empty areas.
- With `prefers-reduced-motion: reduce`, replace movement by a short fade or by nothing. Keep the information.
- Animate only `transform` and `opacity`. Nothing may run in an endless loop except the rest timer and a spinner.

## 5.9 Pictures

This is the largest single improvement. Real photos beat every other design change.

**Style of the photos.** Real members and real trainers in the real branches. Natural sweat, real effort, different ages, bodies and genders. Daylight or the normal light of the gym. Warm skin tones, blue and chalk in the clothes and the walls where possible. Eye level or slightly below. Room on one side for text. No bodybuilder poses, no body parts without a face, no models with perfect teeth and unused equipment.

**What to do before real photos exist.** Do not use the old lime drawings. Do not use generated people as if they were members or trainers. Use one of these, in this order:

1. Photos that Samir takes with a good phone, following the shot list in section 9.1.
2. Licensed stock photos of gyms in India, without calling the people members or trainers. Save the source and the licence of each photo in `docs/IMAGE_CREDITS.md`.
3. A designed picture without people: the floor plan of the branch as a line drawing, large type on chalk, the texture of a weight plate, chalk marks. Section 9.2 describes them.

**Technique.** Write `apps/core/images.py` with one function `make_variants(field_file)` that creates AVIF and WebP copies in 480, 960 and 1600 pixels when a picture is uploaded, removes the location data of the photo, and corrects the rotation. Write the template tag `{% picture obj.image sizes="..." alt="..." %}` that prints a `<picture>` element with `srcset`, `width`, `height`, `loading` and `decoding`. The first large picture of a page gets `fetchpriority="high"` and is not lazy.

Every photo field gets a text field for the description (`alt`). When it is empty, the admin page shows a reminder.

## 5.10 Charts

- One chart answers one question, and its title is the answer: "You lost 3.7 kg in 90 days", "Tuesday 7 pm is your quietest hour".
- Your own line is cobalt. Comparison and average are muted grey. A target is a dashed line with a label at its end. Marigold marks a record.
- Series beyond two use, in this order: light theme `#1F3FE0`, `#B45309`, `#0F766E`, `#B0307A`; dark theme `#93A7FF`, `#FFB21A`, `#5ED6BE`, `#F59AD0`. All have at least 5 to 1 on their surface.
- Write names at the ends of lines instead of a legend. No grid lines except three quiet horizontal ones. Bars start at zero. Weight charts may start higher, and then the axis says so.
- Tooltips work by touch and by keyboard. Under each chart keep the existing "Show the numbers" table. It is good.
- With fewer than three data points, show the numbers as text and no chart.

## 5.11 Sound and vibration

The rest timer has a short, warm tone, not a beep. The volume follows the phone. A setting turns off sound, vibration and voice separately. Nothing on the public site makes a sound.

## 5.12 Voice and writing

- Speak like a good trainer: short, direct, friendly, never pushy. "You" for the member, "we" for the gym.
- Say the useful thing first. "Class is full. You are number 2 on the waitlist." Not "Oops! It looks like this class is currently at full capacity."
- Numbers are written as figures. Dates as "Fri 25 Dec, 8:15 am". Relative time only for the last seven days.
- Errors never blame. "This code does not work for the Student plan. It is valid for yearly plans." Not "Invalid coupon."
- No shouting: no exclamation marks except after a personal record. No words such as "ultimate", "unleash", "beast mode", "crush", "transform your life".
- Never make a promise about the body: no "lose 10 kg in 30 days". Never comment on the weight of a person as good or bad.
- Every text is written in both languages from the start. Hindi is simple spoken Hindi in Devanagari, with the English words that people in a gym really use ("set", "rep", "trainer", "booking") written in Devanagari.
- Buttons, page titles and messages use the same word for the same thing. Use this list: branch, class, booking, place (in a class), membership, plan, trainer, session (with a trainer), workout (your own training), check-in, class pack, credit.

---

# Part 6. Every page: what to change

For each page: purpose, layout, details, and what counts as done. Pages that are not named keep their function and get the new components.

## 6.1 Three frames instead of one

Today every page uses the same frame. Build three base templates that all extend `base.html`:

1. **`frames/public.html`** for visitors. Slim header, content, full footer.
2. **`frames/member.html`** for members and trainers. On phones: app bar and tab bar. On desktop: a slim header with the member's own areas. The footer is one line: help, terms, privacy, language, theme.
3. **`frames/staff.html`** for front desk, managers and admins. On desktop: side navigation. On phones: app bar with a menu sheet. No marketing links, no newsletter form, no cart.

The frame depends on the page and the role, never on a query parameter. A logged-in member who opens a public page such as a blog article sees the public content inside the member frame.

**Public header.** Logo, then five entries: *Gyms*, *Classes*, *Coaching*, *Prices*, *More*. At the right: search, language, "Log in" as text, and one cobalt button "Try a free day". "More" opens a panel with three groups: Train (programs, workout of the day, exercises, body map, calculators), Discover (challenges, stories, articles, videos), Shop (store, café, gift cards). The theme switch moves into the panel and the footer. The cart icon appears only when something is in the cart. Under 992 pixels the menu is a full-screen sheet with large touch rows and the two main actions at the bottom.

**Member header on desktop.** Logo, *Today*, *Train*, *Classes*, *Food*, *Progress*, *Community*, then search, bell, profile. Everything else is one level below: *Train* holds program, logger, history, records, exercises, personal training. *Food* holds diary, plans, recipes, targets, assistant. *Progress* holds overview, photos, habits, strength, recap, health checks. *Profile* holds membership, bookings, orders, attendance, settings.

**Staff side navigation.**

- *Today*: dashboard, check-in, who is inside.
- *Sell*: leads, tours, sell a plan, point of sale, orders.
- *People*: members, trainers, staff, messages from the contact form.
- *Classes*: timetable, rosters, recovery slots, videos.
- *Gym*: equipment, roster of shifts, announcements, stock.
- *Money*: revenue, payments and refunds, payroll, coupons. Only for managers and admins.
- *Insight*: attendance, retention, campaigns. Only for managers and admins.
- *Setup*: branches, plans, content, audit log, integrations. Only for admins, with a reduced version for managers.

Counts appear next to entries that need work: new leads, unread messages, open refunds, tickets. The branch switcher sits on top for admins. Front-desk staff and managers see the name of their branch there.

**The floating "Ask us" button goes away.** Replace it with a contact row in the footer, a "Talk to us" entry in the menu sheet, and on branch, plan and trainer pages a real button in the content that opens WhatsApp or a short form. On phones these three pages also get a bottom bar with the price or name at the left and the main action at the right. The bar hides while the keyboard is open.

**Done when:** no page shows a floating element over a control; a member never sees "Sign up", "Prices" as a main entry or the newsletter form; a front-desk user reaches check-in, leads and point of sale with one click from every page; no public menu entry leads to a login page.

## 6.2 Home page

**Job:** let a stranger understand in five seconds that this is a real gym near him, what is special, and how to try it.

Sections in this order. Each has its own form.

1. **Hero.** One large photo or a silent video of 6 to 10 seconds from a real branch, 70% of the height of the screen, never the whole screen, so that the next section peeks in. At the left the headline in display size: "Know exactly what to lift next." Below it one sentence: "Six gyms in four cities, group classes, coaching and a training log that tells you your next weight." Two actions: "Try a free day" and "Find your gym". Under the actions one line with live data from the nearest or chosen branch: "Indiranagar is quiet now, 23% full. Next class: Vinyasa yoga, 8:15 am, 6 places left." This line is the signature of the site. No other gym site shows its real state in the first view. The numbers and city count come from the database.
   - The video has a poster picture, no sound, a pause button, and does not load on slow connections, with data saver or with reduced motion.
   - On phones the text comes first and the photo follows.
2. **What makes it different.** Not three icon boxes. One wide, true product scene: a phone with the real logger screen at the left, and at the right the sentence "Last time: 62.5 kg for 8, 2 in reserve. Today: 65 kg." Two smaller proofs follow: "Shoulder hurts? Your plan swaps the exercise" with a real example from the swap function, and "See how full the gym is before you leave home" with the real forecast chart of one branch. Each proof links to the page where a visitor can try it.
3. **Find your gym.** Search field for area or PIN code, button "Near me", and a list of branches with photo, distance, open state and crowd level. The map is at the right on desktop.
4. **Classes this week.** A real strip of the next 8 classes with free places in the chosen branch, as class rows, not as posters. Link: "Full timetable".
5. **Coaches.** Three to five trainers with large portraits, name, one sentence in their own words, and speciality. The section is hidden if fewer than three trainers have a photo.
6. **Prices.** The three main plans in one simple table, with the price per month in whole rupees, "GST included", and "Cancel online". Link: "Compare all plans".
7. **Stories.** One large real story with a quote and a photo. Hidden until a real published story exists.
8. **Questions.** The five questions that people really ask before joining: price, contract, beginners, women-only times, parking.
9. **Closing call.** One line and one button. No second picture of the same kind.

Remove the block with "Members, Trainers, Branches". If Samir wants numbers later, show only true ones that are impressive, such as "4,312 classes held this year", and write the rule in code: hide a number under its threshold.

**Done when:** the page has no sample text; the live line shows real data or is hidden; every section can be switched off when its data is missing without leaving a gap; Largest Contentful Paint is below 2.5 seconds.

## 6.3 Gyms: list and branch page

**List.** Left: search, filters (open now, open 24 hours, sauna, women-only hours, parking, café), sort by distance. Right: map with custom cobalt pins that carry the name, and grouped pins for branches that are close to each other. On phones a switch "List / Map". "Near me" uses the location of the browser only after a tap and does the distance calculation in the browser or with a simple formula in the service. The position is not stored.

**Branch page.** This page must be the best page of the site, because people decide here.

1. Gallery: one large photo and four small ones, opens full screen, swipe on phones, with captions ("Strength floor, 6 racks").
2. Name, address, "Open now, closes 10 pm" in words, phone, WhatsApp, "Directions".
3. Bottom or side action box: "Try a free day here", "Book a tour", from-price of the plans that include this branch.
4. **How busy it is:** the number of people now, a word, the forecast for today as a small bar row with the current hour marked, and one sentence: "Best time today: after 2 pm". Add "Tell me when it is quiet" for members (section 7.15).
5. What you will find: equipment with numbers from the equipment register ("6 squat racks, 12 treadmills, dumbbells to 50 kg"), amenities with a clear yes or no.
6. Classes in the next days as class rows, filtered by "Morning, Midday, Evening".
7. Coaches of this branch.
8. 360 degree tour in the page (section 7.13).
9. Practical information: hours of each day, special hours on holidays, parking, metro station, women-only hours, accessibility of the entrance and the changing rooms.
10. Reviews by members about classes in this branch.
11. Other branches nearby.

Structured data for search engines: `ExerciseGym` with address, position, hours, telephone, pictures and price range. Add `aggregateRating` only when real reviews exist on the page.

## 6.4 Prices

- The page starts with one question as a segmented control: "How do you want to pay?" with *Monthly*, *3 months*, *Yearly*. The saving is written in rupees: "You save ₹7,080 a year."
- All plans of that period stand next to each other with the same height. The price is per month in large type, in whole rupees rounded up, and the exact total under it: "₹28,320 for 12 months, GST included".
- Under each plan at most five lines that differ from the other plans. What all plans contain stands once, above.
- "Most popular" is a small marigold label. The card is not larger and does not glow.
- A comparison table with groups (Access, Classes, Recovery, Coaching, Flexibility). On phones the first column stays and the plans can be swiped, or the visitor picks two plans to compare.
- A box answers four worries: "No hidden joining fee", "Freeze up to 60 days", "Cancel online", "Move to another branch", each with the true rule from the plan data.
- Class packs, student, couple, family and corporate plans have their own short sections with a clear condition and a proof step (section 7.14).
- The price question "Is GST included?" is answered on the page.
- No fake discount, no countdown clock.

## 6.5 Coaching: trainers

- The list shows portraits in the format 4 to 5, with name, main speciality, branch, languages, price "from ₹1,200 a session" and the next free time: "Next free: tomorrow, 7 am". The next free time comes from the availability service and is the most useful fact.
- Rating appears only from three reviews on. Before that show nothing. The words "No reviews yet" on every card make the gym look empty.
- Filters: goal, branch, language, women trainers, time of day, price. Sorting: next free time, price, rating.
- The profile page: large photo, "In my words", what a first session looks like, specialities, certificates with issuer and year, languages, short video, week calendar with free times that can be booked directly, packages, reviews, similar trainers.
- The button "Try a first session" leads to the package or to a request. A visitor who is not logged in keeps his choice through the login.

## 6.6 Programs, exercises, workout of the day

**Programs.** Start with the finder: "What do you want?", "How many days?", "Where do you train?". Three taps show the list. Each card has a photo of the main lift or a small drawing of the week (which muscles on which day), not the picture of a stopwatch. The page of a program explains: for whom, what a week looks like as a small calendar, progress over the weeks as a line, needed equipment, the coach who wrote it, then the days. On phones a day is a list, not a table with five columns. A visitor can open the first week completely. The printed PDF gets the new look.

**Exercises.** The search field comes first, with results while typing. The library page shows a moving picture on hover or tap. The exercise page has the video at the top (section 7.10), steps, "Feel it here" with the body map, common mistakes with a picture of wrong and right, alternatives with a reason ("no barbell", "easier on the shoulder"), and for members their own history, best set and next weight. This fills the empty space of today's page. Remove the link "Look for a video on YouTube".

**Workout of the day.** Show a timer that fits the kind of workout (for time, as many rounds as possible, every minute), the scaled version next to the full one, and the score list of the own branch. After sending a score show the own place and the friends.

## 6.7 Classes and timetable

- **Phones:** a row of 7 days starting **today**, each with the number of classes. Under it the classes of the chosen day as rows. Past classes of today are folded under "Earlier today".
- **Desktop:** switch between day list and week grid. The week starts today for visitors and members. Staff can choose the calendar week.
- Class row: `8:15 am` and `60 min`, name with the small coloured marker, trainer, room, intensity as a word ("Easy", "Medium", "Hard"), places as text ("6 left", "Full, 2 waiting"), button "Book" or "Join waitlist".
- One tap books when nothing has to be chosen. If the studio has a spot map, a sheet opens with the map, the last used spot already chosen.
- After booking: check mark, "Add to calendar", "Invite a friend", and the rule in one sentence: "Free to cancel until 6:15 am."
- The branch is remembered. The filter sheet has class type, trainer, time, women-only and online.
- **Class page:** photo of the real class, what happens in the 60 minutes, for whom, what to bring, trainer, spot map, reviews of this class type, next dates.
- The flame icons for intensity go away in favour of words, because five small flames cannot be read quickly.

## 6.8 Member home: "Today"

**Job:** answer "What do I do now?" in one look.

1. App bar: greeting with first name, bell, profile picture.
2. **One main card** that depends on the moment. The service `today_focus(member)` returns the first that fits:
   - A class or a session with a trainer starts within 3 hours: time, place, "Show check-in code", "Cancel" with the rule.
   - A workout is open: "Continue workout, 24 min, 9 sets".
   - The member is inside the gym (checked in) and has a plan: today's workout with "Start".
   - A training day is planned: name of the workout, 6 exercises, about 70 minutes, the first weight to use, "Start".
   - Rest day: next workout and one light idea.
   - No plan: "Find your plan" (section 7.8).
   - Membership ended or ends soon: "Renew".
3. A line with the state of the gym: "Indiranagar: quiet, 23%. Best time today: after 2 pm."
4. **This week:** seven small days with training, class and rest, and the streak next to it.
5. **Quick actions** as a row of plain buttons with an icon: food, weight, water, class.
6. Food today: calories left and protein left as two numbers with thin bars. Not four rings.
7. The nearest goal with one ring.
8. News of the gym, at most one, can be closed.

The dark banner with the barbell picture goes away. Membership moves into the profile and appears here only when it needs action.

**Tab bar:** *Today*, *Train*, **check-in code** in the middle, *Classes*, *Progress*. The code opens in a sheet at once, also without a connection, with full brightness advice, the member code in large figures and the PIN option. Keep the QR picture in the cache of the phone. It is personal, so store it in the private cache of the logged-in user and delete it at logout.

## 6.9 Train and progress pages

**Logger.** See section 7.10. It is the page that members use most, often with sweaty hands.

**History.** Month calendar with the new heat levels, list below with name, minutes, volume, records. Tap opens the summary.

**Summary after a workout.** Order: one sentence of praise that is true ("Best squat so far: 82.5 kg for 5"), three numbers (minutes, volume, sets), records, muscles on the body map, comparison with the last time, "Share", and "How hard was it?" in one tap.

**Records.** Table by exercise with the estimated maximum, the best real set and a small line of the last months. Filter by muscle.

**Progress overview.** The title of each chart is the finding. Weight with the 7 day average and the goal line, strength of the main lifts, visits per week, measurements as differences ("Waist: 3 cm less since October"). The table with many "-" signs becomes a list that shows only measured values, with "Edit" and "Delete" for each entry. Today a wrong value can only be overwritten by entering the same date again, and nothing can be deleted.

**Photos.** Private sign on every screen: "Only you and Arjun Mehta can see these." Camera guide with a silhouette, so that the pictures of different months match. Compare two dates with the slider. Export as one picture without the face, if the member wants it.

**Habits.** One tap adds one glass. A long press opens the number field. Steps and sleep can be typed. Show the week as dots and the real percentage.

**Recap.** Redraw the picture that members share, in three sizes (story 1080 by 1920, square 1080 by 1080, wide 1200 by 630): chalk ground, large true number, small logo, one marigold medal if a record was set. The month's recap appears as a sheet with 4 to 6 pages to tap through, in December also the year (section 7.16).

**Health checks.** Clear order: next check, posture, injuries, rehab, tests. Use the body map to show active injuries. State on every page that this is no diagnosis. Never use red alarm design for normal pain.

## 6.10 Food

- The day view shows "1,109 kcal left" as the main number, protein as the second, and carbohydrates and fat as small bars.
- Adding food happens in one sheet: search field in focus, tabs "Recent", "Frequent", "My meals", "Scan". The result row has a plus button that logs the last used amount with one tap.
- Saved meals: "Save this breakfast" and add it again with one tap.
- Portions in Indian units: 1 katori, 1 roti, 1 bowl, 1 glass, next to grams.
- "Remove" becomes a small icon with undo.
- Water: plus 250 ml as one large button, with undo.
- Recipes and meal plans can be read by visitors. Logging them needs an account. Build a recipe list with filters: diet, minutes, protein, meal. It does not exist today, only single recipes can be opened.
- Never show a red warning when somebody eats more than the target. Say "320 kcal over today. That is fine now and then." Keep the safe floors that the calculator already has (1,200 kcal for women, 1,500 kcal for men) in every place that sets a target. Offer no weight-loss target to a person under 18. Add a link to help for people who worry about eating.

## 6.11 Community

- Desktop gets two columns: feed at the left with 620 pixels, at the right the running challenge, the own place and the next badge.
- A post of a workout shows the exercise names and the best set, with "Save this workout" so that others can try it.
- "High-five" keeps its name. The button is quiet, becomes cobalt after the tap, and the filled lime button on every post disappears.
- Reporting, hiding and blocking (section 7.17).
- Leaderboards have a switch "My level", which compares members with similar body weight and experience. A beginner should not see himself on place 214.
- Badges are drawn as real medals in marigold line style, one motive per badge. Not two letters in a ring. The locked ones show how much is missing.
- Challenges have a public page with rules, dates, prize and the number of participants. Visitors see it, and "Join" leads to sign-up and back.

## 6.12 Shop, café, blog, calculators, information pages

**Shop.** Real product photos on a light ground. Product page with variants (size, flavour), nutrition facts for supplements, stock at the chosen branch ("In stock at Powai, ready in 2 hours"), delivery time, returns. Order page with steps: paid, packed, ready, collected. Members can open one order. Today only a list exists.

**Café.** Large order buttons, time choice in 10 minute steps, "Ready after your class at 9:15" suggested from the booking.

**Blog.** Section 7.18 adds headings, pictures and lists. Reading width 68 characters, author with photo and qualification, date of the last change, sources at the end for health topics, related program or tool inside the article.

**Calculators.** Result first as a large number, then what it means in one sentence, then the next step: "Use 2,310 kcal as my target", "Find a program for this goal". Inputs keep their values in the address, so that a result can be shared. No login needed to calculate.

**About.** Who runs the gym, a photo of the founder, how trainers are chosen, the story, the values as facts. Move "Your data" to the privacy page.

**Questions.** Search field, groups, links to the right action. Structured data `FAQPage` only where the visible text is the same.

**Careers.** Each job has its own page and an application form with CV (section 7.19). **Franchise** becomes its own page with a form: city, space, budget range, time plan.

**Contact.** Branch chooser, WhatsApp, phone, form with topic. After sending: a reference number and the true reply time.

## 6.13 Empty states and first use

Write one for each list. Examples:

| Page | Text | Action |
| --- | --- | --- |
| No workout yet | "Your first workout sets the starting weights for everything that follows." | Start a workout |
| No booking | "Nothing booked. Six classes have places tomorrow." | See tomorrow |
| No story published | Section is hidden on public pages. Staff see: "Ask a member who reached a goal. You need two photos and a signed permission." | Add a story |
| No trainer photo | Neutral letter. Staff see a task on the dashboard: "3 trainers have no photo" | Upload |
| No review | Nothing on public pages | none |
| Search without result | "Nothing found for 'dedlift'. Did you mean deadlift?" | Show deadlift |

## 6.14 Staff pages

**Dashboard.** Not eight equal tiles. First "To do now": leads that wait longer than 2 hours, calls that are due today, refunds to approve, unread contact messages, low stock, members at risk, tickets. Each row has the action. Then "Today": people inside, expected visitors from bookings and forecast, classes with places, tours. Then money for managers, compared with the same day last week and the same month last year.

**Leads.** Keep the board. Add a list view, keyboard use, bulk assign, a clear due time, one-tap call and WhatsApp with a prepared text, and a side sheet with the whole history, so that nobody loses the board. The first answer time is measured and shown.

**Members.** Search by name, phone or code with one field on every staff page. The profile shows a summary at the top: photo, plan, end date, last visit, health flag, open payment. Actions: check in, sell, freeze, note, message. Tabs: overview, payments, bookings, visits, notes. Keep the existing rule for health data: the front desk sees only "clear" or "needs clearance by a doctor", and only managers and admins can read the answers. New: each time somebody opens the answers, the audit log records it.

**Check-in.** One screen: camera at the left, result at the right, last ten visitors below. The result fills half of the screen in green, amber or red with a word and a sound that staff can switch off: "Welcome, Asha. Plan until 13 Sep 2027", "Ends in 3 days, ask about renewal", "Expired on 2 Dec, sell a plan". A hardware scanner that types the code also works, so the code field always has the focus.

**Point of sale.** Product tiles with pictures and categories, basket at the right, plus and minus buttons, barcode scan, discount with a reason for managers, split payment, receipt by email or WhatsApp, day closing with a cash count. Today it is a long form with number fields.

**Reports.** Each report starts with a sentence: "Revenue in December is ₹13,878, 62% of it from memberships." Period chooser with presets, comparison with the previous period, download as CSV, print view.

## 6.15 Trainer pages

"Your day" as a time line with sessions and classes, and for each client the last note and the injury flags. Clients list with a traffic light in words ("Trained twice this week", "No workout for 9 days"). The client page puts the latest changes first and lets the trainer comment on a single workout set. Session note in under one minute: templates, voice input of the phone keyboard, "copy last". Check-in answers can be sent as text or as a voice message up to 60 seconds. Earnings with the calculation behind the number.

## 6.16 System pages and emails

404 with search and the four most used links. 500 with a phone number and an error code that the log also contains. Offline page with the saved check-in code and the open workout. A maintenance page.

All 10 emails get the new design: 600 pixels wide, chalk ground, white content, logo as text, one button, plain-text version, a footer with address, reason ("You get this because you booked a class") and a link to the settings. Test them in Gmail on Android and in a dark mail program.

---

# Part 7. Functions to repair and to add

Each section names the app, the data, the classes and functions, the rules and the tests. Use exactly these names. All new models inherit `TimeStampedModel`, get an admin class, `__str__`, `Meta.ordering`, indexes for the fields used in filters, and constraints in the database for rules that must never break.

Notation: `field?` may be empty. "Service" means a function in `services.py` of the app.

## 7.1 Payments that never get lost (billing)

**Problem:** B3. **Goal:** a payment that was made at the provider is always fulfilled in GainzFit exactly once, with or without the browser.

**Model `WebhookEvent`:** gateway, event_id (unique together with gateway), event_type, payload (JSON), signature_ok, received_at, processed_at?, attempts, error?.

**Model changes in `Payment`:** add `fulfilled_at?`, `failure_reason?`, `refunded_amount` (default 0), and the states `PARTLY_REFUNDED` and `DISPUTED`.

**Gateway methods** on `PaymentGateway`, `DummyGateway` and `RazorpayGateway`: `verify_webhook(raw_body, signature)`, `parse_webhook(payload)`, `fetch_order_payments(order_id)`, `refund(payment, amount, reference)`, `create_mandate(...)`, `cancel_mandate(...)`.

**View `PaymentWebhookView`** at `billing/webhook/<slug:gateway>/`, POST only, without CSRF check, no login.

Rules:

1. Read the raw body before anything else. Compute HMAC SHA-256 with `RAZORPAY_WEBHOOK_SECRET` and compare it with the signature header by `hmac.compare_digest`. A wrong signature gets status 400 and is logged without the body.
2. Store the event first. If the same event id exists and is processed, answer 200 and do nothing.
3. Handle at least: payment captured, order paid, payment failed, refund processed, refund failed, dispute created, and the mandate events of section 7.3.
4. Fulfil inside `transaction.atomic()` with a locked payment row. The existing `fulfil_payment()` must be safe to call twice. The check is `fulfilled_at is None`.
5. Compare amount and currency with the own order. A difference is never fulfilled. It becomes a task for staff.
6. Answer within a few seconds. Do slow work such as the invoice PDF and the email after the commit, with `transaction.on_commit`.
7. The browser callback and the webhook use the same service `confirm_payment()`. Whoever comes first wins.

**Command `reconcile_payments`**, every 30 minutes: for each order that is open for more than 10 minutes and less than 3 days, ask the provider and fulfil or fail it. Write a daily summary to the audit log. Show open differences on the staff dashboard.

**Success page:** when the payment is not confirmed yet, show "We are checking your payment. This takes a few seconds." and ask again by HTMX every 3 seconds, at most 20 times. Then: "Your money is safe. We will write to you within 30 minutes." with the payment number. Never show "failed" while the state is unknown.

**Tests:** webhook before callback, callback before webhook, webhook twice, wrong signature, wrong amount, unknown order, payment after the order was closed, two parallel calls.

Read the current documentation of the provider before you write this. Names of headers, events and fields can change.

## 7.2 Refunds and credit notes (billing)

**Model `Refund`:** payment, amount, reason (choice: duplicate, not started, medical, class cancelled, transfer failed, goods returned, goodwill, other), note, status (requested, approved, processing, done, failed, rejected), requested_by?, decided_by?, gateway_refund_id?, method (original way, cash, wallet credit), done_at?.

**Model `CreditNote`:** refund (one to one), number (own series, for example `GC/2026-27/0001`), invoice, taxable_amount, gst_amount, pdf.

**Services:** `refundable_amount(payment)`, `request_refund(payment, amount, reason, by)`, `approve_refund(refund, by)`, `reject_refund(refund, by, note)`, `complete_refund(refund)`, `reverse_fulfilment(payment, amount)`, `render_credit_note_pdf(credit_note)`.

**Rules:**

1. Front desk can request. Managers approve up to the limit `REFUND_MANAGER_LIMIT` in the settings, 5,000 rupees by default. Admins approve everything. Nobody approves an own request.
2. The sum of all refunds is never larger than the payment.
3. What happens with the product depends on the purpose. Membership: end it on a chosen day, cancel later bookings. Class pack: remove unused credits. Personal training: close open sessions. Shop: put stock back if the goods are back. Gift card: only if unused. Transfer fee: automatic request when `complete_transfer()` cannot finish.
4. The member sees the state on the payment page and gets a message at each step, with the usual time ("5 to 7 working days").
5. The revenue report shows gross, refunds and net.

**Views:** `RefundListView`, `RefundRequestView`, `RefundDecisionView`, `CreditNoteDownloadView`.

## 7.3 Automatic renewal that really pays (billing)

**Model `Mandate`:** member, subscription, plan, gateway, gateway_mandate_id, method (UPI Autopay, card), max_amount, status (created, active, paused, halted, cancelled), next_charge_on?, last_error?.

**Rules:**

1. Only monthly and quarterly plans offer it at first. Automatic debits in India have limits and need an extra confirmation above a certain amount. Read the current rules of the provider and keep the limit in the settings.
2. The member gives consent on a clear page: amount, rhythm, first date, how to stop. No box is ticked in advance.
3. A message goes out at least 24 hours before each charge, with amount and a link to stop.
4. After a successful charge the service `renew_from_mandate(event)` extends the membership and creates a payment and an invoice.
5. After a failed charge: message at once, a new try after 1, 3 and 5 days, access stays for `GRACE_DAYS` (3), then the state becomes expired. No fee.
6. Stopping takes two taps, no phone call and no hidden page.
7. Keep today's option "Prepare my renewal" for everybody else.

**Views:** `MandateStartView`, `MandateCancelView`. **Command:** `charge_due_mandates` only if the provider does not charge on its own.

## 7.4 Tax per state and correct invoices (billing, core)

**Model `TaxRegistration` in core:** legal_name, gstin (checked format and check digit), state_code, address, invoice_prefix, is_active. **`Branch`** gets `tax_registration?`.

**Rules:**

1. Each invoice uses the registration of the branch that delivers the service. The number series runs per registration and financial year without a gap. A GST invoice number may have at most 16 characters, so keep the prefix short, for example `KA/2026-27/00001`.
2. The tax rate stays a field on each product. Make `gst_percent` changeable by an admin for all plans at once with a start date, through the service `schedule_tax_change(rate, valid_from, scope)`. Old invoices never change.
3. Ask Samir's accountant for the right rate for memberships, personal training, supplements, clothing, food and gift cards, and for the question whether input tax credit applies. Until the answer is there, leave the current value and show a warning on the admin dashboard: "GST rate not confirmed".
4. Goods sent to another state need IGST instead of CGST and SGST. Extend `gst_split()` with the state of the place of supply.
5. The invoice shows: legal name, address, GSTIN, number, date, name of the customer, GSTIN of the customer if it is a company, HSN or SAC code, quantity, taxable value, rates, amounts, total in words. Add the field `sac_or_hsn` to plans, packages and products.
6. Prices on the site always include GST and are shown in whole rupees. Store prices so that the total is a whole number. The service `price_from_total(total, rate)` calculates the taxable value from the total.

## 7.5 The Manage area for branch managers (all apps)

**Problem:** B11. Build normal pages inside the staff frame. Do not open `/admin/` to managers.

Put the views in `views.py` of the app that owns the model and the templates in `templates/<app>/manage/`. Move `ManagerRequiredMixin` from administration to `apps/core/mixins.py` and import it in the old place, so that both names work. Every list uses `BranchScopedMixin`.

| Area | App | Manager can | Admin can |
| --- | --- | --- | --- |
| Timetable: week plan by drag and drop, single classes, change of trainer, cancel with message | classes | Own branch | All |
| Class types and studios with a visual spot editor | classes | View, propose | All |
| Recovery slots: create a pattern for weeks | classes | Own branch | All |
| Trainers: profile, availability, holidays, active or not | trainers | Own branch | All |
| PT packages | training | Own branch | All |
| Staff accounts: invite, change role up to front desk, stop access | accounts | Own branch | All roles |
| Commission rules | administration | View | All |
| Products, prices, stock, café menu | store | Stock and availability | All |
| Equipment: add, retire, service plan | administration | Own branch | All |
| Announcements: list, edit, stop | administration | Own branch | All |
| Challenges and badges | community | Challenges of the own branch | All |
| Comments, reviews, reported posts | blog, trainers, community, classes | Own branch | All |
| Branch page: photos, hours, holiday hours, amenities, text | core | Own branch | All |
| Contact messages: assign, answer, close | core | Own branch | All |
| Plans, class packs, coupons | billing | View. Coupons up to 10% | All |
| Stories, questions, jobs, articles | core, blog | Propose | Publish |
| Recipes, meal plans, foods | nutrition | None | All, and trainers can propose |

Pattern for each area: `<Thing>ManageListView`, `<Thing>EditView` (create and update), `<Thing>StateView` (publish, stop, archive). Deleting is not offered when other records depend on the object. Archive instead.

The timetable editor is the most used page. Dragging a class to another time checks the studio, the trainer and the personal training sessions of the trainer, shows conflicts at once, and asks: "Only this class" or "This and all later ones". Affected members get a message. Service: `move_session(session, starts_at, studio, trainer, scope, by)` and `preview_move(...)`.

Every change goes to the audit log with the old and the new value.

## 7.6 Real addresses, rate limits and safe login (core, accounts)

**Problem:** B1, B2.

1. Setting `TRUSTED_PROXY_COUNT` (default 0). `client_ip()` returns `REMOTE_ADDR` when it is 0. Otherwise it reads `X-Forwarded-For` from the right side and takes the address that the outermost trusted proxy saw. Never trust the first address in the list, because visitors can write it themselves. For hosts that use another header, allow `CLIENT_IP_HEADER`.
2. A start-up check `core.W001` warns when `DEBUG` is off, `SECURE_PROXY_SSL_HEADER` is active and `TRUSTED_PROXY_COUNT` is 0.
3. New module `apps/core/ratelimit.py` with `hit(scope, key, limit, seconds)` and `is_blocked(scope, key)`, based on the shared cache. A decorator and a mixin `RateLimitMixin` with `rate_scope`, `rate_limit`, `rate_key()` give status 429 with a friendly page and the header `Retry-After`.
4. Login: count failures per account and per address separately. Account: after 5 failures wait 1 minute, after 10 wait 15 minutes, after 20 send an email to the owner. Address: only a high limit, 100 failures in 15 minutes, so that one Wi-Fi network cannot be locked. The message is the same for known and unknown accounts. A correct login clears the counter of the account.
5. Enquiries, tours and trial passes: limit per phone number (3 a day) and per address (30 an hour), plus the hidden field and a minimum time of 3 seconds between opening and sending the form. Never lose a lead silently: when the limit is reached, show the phone number and the WhatsApp link.
6. The same limiter protects password reset, resending of the verification email, coupon checks, gift card checks, newsletter, contact form, PIN entry, two-step codes and the assistant.

**Two-step login for staff.** Models in accounts: `TwoFactorDevice` (user, secret encrypted, confirmed_at?, last_step) and `RecoveryCode` (user, code_hash, used_at?). Views: `TwoFactorSetupView`, `TwoFactorVerifyView`, `RecoveryCodesView`. Admins and managers must use it, front desk and trainers can. Works with any authenticator app, with the package `pyotp` and the existing QR code function. A staff session ends after 12 hours, and after 30 minutes without activity a sensitive page asks for the password again.

**Invitations.** Model `StaffInvite` (email, role, branch, token_hash, invited_by, expires_at, accepted_at?). Views `StaffInviteView`, `AcceptInviteView`. Nobody types a password for another person.

**Login comfort for members.** Add login by one-time code sent to email, later by SMS, next to the password. Model `LoginCode` (user, code_hash, expires_at, attempts, used_at?). Codes have 6 digits, live for 10 minutes and allow 5 tries. Keep the chosen plan, class or trainer through login and sign-up by a safe `next` address.

**Session list.** The settings page shows recent logins, which exist today, and gets a button "Log out everywhere".

## 7.7 The kiosk as its own device (attendance)

**Problem:** B4.

**Model `KioskDevice`:** branch, name, token_hash, is_active, last_seen_at?, created_by, app_version?.

**Flow:** a manager opens "Setup, kiosks", creates a device and gets a code with 8 characters that is valid for 10 minutes. On the tablet somebody opens `/attendance/kiosk/`, types the code, and the browser gets a long-lived, HTTP-only cookie that is valid only for the kiosk address. The kiosk needs no user account. The device can be blocked at any time.

`KioskDeviceMixin` replaces `StaffRequiredMixin` in `KioskCheckInView`. With this cookie no other page of the site opens. The kiosk offers: member code and PIN, scan of the QR code with the front camera, class check-in ("You are booked for yoga at 8:15"), and a large clear answer that disappears after 4 seconds. First name only on the screen. Portrait and landscape. Staff who are logged in can still open it for a test.

Give each member a **changing QR code**: the code contains the member token and the current 30 second step, signed. A screenshot sent to a friend stops working after about a minute. Service: `make_checkin_token(member, now)` and `read_checkin_token(text, now)` with a tolerance of one step. Offline phones calculate the code with a secret that the app stores after login, so the code still works without a connection. Printed codes on a card stay possible as a second type that a manager can block.

## 7.8 "Find your plan" (members, with programs, billing, classes, trainers)

Six short questions, one per screen, large answers, back button, progress line, under 60 seconds, no login needed:

1. What do you want most? Get stronger, lose fat, move without pain, feel fitter, train for an event.
2. How often can you come? 2, 3, 4, 5 days or more.
3. When? Early, midday, evening, it changes.
4. What do you know already? New, some months, some years.
5. Is anything painful? Tap on the body map, or "nothing".
6. Which gym? Search or near me.

**Result page:** one program, two matching classes with real times, one trainer with the next free time, and the cheapest plan that covers all this, each with the reason in one sentence. Buttons: "Try a free day with this plan" and "Join". The result has its own private address and can be sent to WhatsApp or email.

**Model `PlanFinderResult`:** public_id (random), user?, answers (JSON), recommendation (JSON), enquiry?. Delete results without a user after 90 days. **Services:** `recommend_start(answers)`, `explain_recommendation(result)`. Rules are written in Python and tested, no outside AI service. Health answers follow section 8.8.

After sign-up the answers fill the member profile, so nobody answers twice.

## 7.9 Search (core)

One search field for the whole site, opened by the icon, by `/` or by Ctrl K and Cmd K.

`SearchView` at `/search/` with full page and HTMX partial. Service `search_site(query, user, limit=6)` returns groups: actions ("Log weight", "Freeze membership"), classes, trainers, branches, exercises, programs, recipes, products, articles, questions. Staff also find members, leads, orders and invoices. Each group respects the rights of the user.

SQLite: use an FTS5 table or simple normalised text fields with prefix match. Words with typing errors are caught by comparison with the list of known names (`difflib` is enough for a few thousand names). Hindi names are searched too. PostgreSQL may use trigram search. Hide this difference inside the service.

Record searches without results in `SearchMiss` (query, count, last_seen), without the user, so that Samir sees what people want.

## 7.10 A logger that is a joy to use (workouts, exercises)

**Problem:** the logger works, but each set needs the exercise from a select box with 84 names, then six fields. In the gym this is too slow.

**New layout.** The screen shows the workout as a list of exercises. The current exercise is open. Each planned set is one row that is already filled with the suggested weight and repetitions:

`Set 2 | 65 kg | 8 reps | 2 left in the tank | [check]`

1. One tap on the check mark saves the row and starts the rest timer. Changing a number: tap on it, then large plus and minus buttons in steps of the plate size, or type.
2. The line above shows the last time: "Last Tuesday: 62.5 kg for 8, 8, 7".
3. "Reps in reserve" is asked in plain words: "How many more could you do?" with 0, 1, 2, 3, 4 or more. RPE stays as an option in the settings.
4. Set types (warm-up, drop set, to failure) sit in the menu of the row.
5. Supersets: choose two or three exercises, then they alternate and the rest timer starts after the last one. `SetLog.superset_group?` and `ProgramExercise.superset_group?`.
6. Plate calculator: tap on the weight shows the plates per side for the bar of the branch (20, 15 or 10 kg) and the available plates.
7. Warm-up suggestion: three easy sets calculated from the first working set.
8. Exchange an exercise during the workout: "Machine is busy" shows alternatives with the same muscle and other equipment.
9. Add an exercise with a searchable list: recent, by muscle, with small pictures.
10. Edit a saved set. Today a set can only be removed. Service: `edit_set(set_log, **values)`, which recalculates records correctly.
11. The timer stays visible in a bar at the bottom, continues when the screen is off, uses the Wake Lock function of the browser if the member wants it, and sends a notification when the page is in the background.
12. All of this works offline. New offline actions (edit, remove, exchange, finish) join the queue that exists today, with the same protection against double saving.
13. Large touch targets: 56 pixels high rows. Everything important is reachable with the right or left thumb.

**Exercise media.** Model `ExerciseMedia`: exercise, kind (loop, photo right, photo wrong, video), file?, external_url?, poster?, credit, licence, order. A loop is a silent MP4 or WebM of 4 to 8 seconds, at most 600 KB, in 720 by 900 pixels, that plays when it is visible and pauses otherwise. Command `check_exercise_media` lists what is missing.

**Notes per exercise** for the member ("bench on hole 4"): model `ExerciseNote` (member, exercise, text).

**Share a workout as a template** and start from it.

## 7.11 Heart rate and effort (workouts, progress)

**Model `HeartRateSummary`:** session (one to one), average, maximum, seconds_zone_1 to seconds_zone_5, zone_points, source (strap, typed, file), and `samples?` as a short JSON list with one value every 10 seconds.

1. Zones use the calculator that exists in tools: `calc_heart_rate_zones(age, resting_hr)`. The member can correct the maximum.
2. Three ways to add data: type average and maximum after the workout; import a file (extend `import_wearable_csv()`, add TCX and FIT only if a small, maintained package exists); connect a chest strap live through Web Bluetooth with the standard heart-rate service. The last way works in Chrome and Edge on Android and computers, not on iPhones. Say so on the page, and never make it the only way.
3. Points: one point for each minute in zone 3, two in zone 4, three in zone 5. The weekly goal comes from the member's level. Show it next to the effort points that exist, with a sentence that explains the difference.
4. In group classes the screen in the studio can show live zones only for people who agreed for this class, with a nickname. Build this as the last step and leave it out if time is short.
5. No medical statement. Text on the page: "These numbers are for training only."

**Services:** `zone_seconds(samples, zones)`, `zone_points(summary)`, `save_heart_rate(session, data)`, `weekly_zone_progress(member)`.

## 7.12 Reviews of classes, and honest reviews in general (classes, trainers)

**Model `ClassReview`:** booking (one to one, so only people who attended), rating 1 to 5, tags (JSON: music, pace, instructions, room), comment?, is_public, is_approved, reply?, replied_by?.

1. Two hours after the class the member gets one question by push or in the app: "How was HIIT circuit with Arjun?" Five stars and an optional sentence. At most one question per day, never again for the same class.
2. A public average appears from 5 reviews on. Show the number of reviews next to it. Do not hide bad reviews. Remove only insults, personal data and advertising, and write the reason in the log.
3. Trainers see results as a trend and comments without names unless the member agreed.
4. After a review of 5 stars the thank-you page may offer the link to the public review page of the branch. The same link is shown to everybody who reviews, also after 1 star. Filtering people by rating is not allowed.
5. `TrainerReview` gets the same reply function.

**Services:** `can_review_class(member, session)`, `save_class_review(...)`, `class_rating(class_type, branch=None)`, `ask_for_reviews()` called by `send_due_reminders`.

## 7.13 Real virtual tour (tours)

`VirtualTour` gets `panorama?` (picture in 2 to 1 format), `scene_name`, `start_angle`, `hotspots` (JSON: angle, text, target scene) and keeps `media_url`. Use a small open source viewer such as Pannellum, stored in `static/vendor/` and loaded only when the visitor taps "Look around". Before that show a normal photo. Provide arrows for the keyboard, a list of scenes as text, and "Book a visit" always visible.

If no panorama exists, do not call a Google link "virtual tour". Write "See the street on Google Maps".

## 7.14 Guest passes, students, companies (billing, attendance, enquiries)

**Guest passes (B12).** Model `GuestPass`: subscription, code, guest_name?, guest_phone?, valid_on?, status (free, sent, used, expired), used_checkin?. The service `issue_guest_passes(subscription)` creates the number of the plan at the start of each membership month or year, as the plan says. The member sends a pass by WhatsApp. The guest opens a page, gives name and phone, signs the short health declaration, and gets a code. Check-in accepts it through `check_in_guest()`. The guest becomes a lead with the source "Guest pass", and the member sees "Your friend came. If he joins, you get 7 free days."

**Student plan.** Upload of a student card or an address of a college email. Model `EligibilityProof`: member, kind, file (private) or email, status, valid_until, checked_by?. The file is deleted 30 days after the check. The reminder for a new proof comes before the renewal.

**Companies.** Model `CorporateAccount`: name, gstin?, contact, email domain, plan, seats, price per seat, billing rhythm, start and end, status. Model `CorporateSeat`: account, email, member?, status. Public page `/companies/` with benefits, example price and a form. A company contact sees seats and use as sums only, never who trained when.

**Family.** The existing function for covered members gets a page with invitations by link instead of typing an existing account.

## 7.15 Quiet alert and usual class (attendance, classes)

**`QuietAlert`:** member, branch, below_percent (default 40), days, from_time, to_time, last_sent_on?. The command `auto_checkout` already runs every 15 minutes and knows the crowd. It calls `send_quiet_alerts()`. At most one message per day.

**`UsualClass`:** member, schedule, spot_label?, is_active. When `generate_class_sessions` creates a new class, `book_usual_classes(session)` books it for these members in the order of their entry, by the normal booking rules. The member gets one weekly summary and can cancel each one. After two no-shows in a row the entry pauses, with a message.

**Calendar subscription.** `CalendarFeedView` at `/members/calendar/<token>.ics` with all bookings, sessions, tours and recovery slots. The token can be renewed. Reuse `build_ics()` from tours and move it to core as `apps/core/ics.py`, with an import in the old place.

## 7.16 Yearly recap (progress)

`build_yearly_recap(member, year)` returns: visits, hours, workouts, kilos, best month, strongest gain, favourite exercise, favourite class, longest streak, badges, and one comparison that is easy to imagine ("You lifted 412,000 kg. That is about 70 elephants."). Keep the comparisons in a small table with a source for each weight. Available from 15 December to 31 January. Members with fewer than 5 visits get a kind version without numbers that could hurt.

The pages are a sequence that can be tapped through, with a picture to share. No number of another person appears.

## 7.17 A safe community (community)

**Models:** `ContentReport` (reporter, post or comment, reason, note, status, handled_by?, action?), `MemberBlock` (member, blocked, unique), and `Post.is_hidden`.

1. Each post and comment has a menu: report, hide, block this person.
2. After three reports by different members the post is hidden until a manager looks at it.
3. Blocked people do not see each other in the feed, in comments, in the leaderboard list of the member and in the buddy finder.
4. Buddy finder: members decide who may find them (nobody, same branch, women only for women). Nobody sees exact training times, only "mornings". The default is "nobody".
5. Members under 18 cannot use the buddy finder, and their posts are visible to the own branch only. Calculate age from the date of birth.
6. Photos in posts lose their location data, by section 5.9.
7. Rules of the community on one short page, linked from the post form.

**Services:** `report_content(...)`, `resolve_report(...)`, `block_member(...)`, `can_interact(a, b)`.

## 7.18 Articles with structure, and a newsletter that is sent (blog)

**Articles.** Store the text as Markdown in the existing field `body`. Render it with a small package (`markdown-it-py`) and clean the result with `nh3`, allowing only headings 2 to 4, paragraphs, lists, links, emphasis, quotes, tables, pictures from the own media folder and two own blocks: `:::tip` and `:::exercise slug`. Create the table of contents from the headings. Old articles keep working. Turn short lines without a full stop, which are used as headings today, into real headings in a data migration, and check the six articles by eye.

New fields: `updated_on`, `reviewed_by?`, `sources?`, `body_hi?`, `title_hi?`. Trainers can edit published articles through a proposal that an admin accepts.

**Newsletter.** Model `NewsletterIssue`: subject, preview_text, body, audience (all, members, leads, by branch), language, status, send_at?, sent_count. `NewsletterSubscriber` gets `unsubscribed_at?`, `language`, `source`. Views: `NewsletterIssueEditView`, `NewsletterPreviewView`, `UnsubscribeView`. Each email has a visible unsubscribe link that works with one click and without login, and the headers `List-Unsubscribe` and `List-Unsubscribe-Post`. Sending runs in small groups through the queue of section 7.20 and can continue after an interruption without sending twice.

## 7.19 Jobs and franchise (core)

**Model `JobApplication`:** opening, name, phone, email, city, message, cv (private, PDF only, up to 5 MB), status, note. Delete six months after the decision. **`CareerOpening`** gets slug, kind of work, pay range, tasks, needs, closing date. **Views:** `CareerDetailView`, `JobApplyView`, `JobApplicationListView`. **Franchise:** `FranchiseView` with an own form that creates an `Enquiry` with the interest "Franchise" and fields for city, space and budget in `Enquiry.details` (JSON).

`ContactMessage` gets `topic`, `branch?`, `reference`, `assigned_to?`, `answered_at?`. New messages notify the right people at once (B8), appear on the dashboard and turn amber after 8 working hours.

## 7.20 Messages that arrive (notifications)

**Outbox.** Model `Delivery`: user?, address, channel, template_key, language, subject, body, status (waiting, sent, failed, skipped), attempts, next_try_at, provider_id?, error?, dedupe_key?. All emails, SMS, WhatsApp and push messages go through `queue_message()`. The command `send_due_reminders` sends waiting ones, tries failed ones again after 1, 5, 30 and 120 minutes, and then marks them as failed. The dashboard shows failed messages. This replaces the silent failure of B9. The verification email is tried at once and then goes into the queue.

**Providers.** `SMSChannel` and `WhatsAppChannel` choose a class by the setting: `ConsoleProvider`, `HttpSmsProvider`, `WhatsAppCloudProvider`. Facts to respect in India: SMS texts and senders must be registered (DLT), and WhatsApp messages that the gym starts need approved templates. So texts live in `MessageTemplate` (key, channel, language, body with named fields, provider_template_id?, is_active), not in Python code.

**Push.** Model `PushSubscription`: user, endpoint (unique), p256dh, auth, user_agent, last_ok_at?. Package `pywebpush` with VAPID keys from `.env`. Ask for permission only after an action that explains the reason, for example after the first booking: "Tell me 2 hours before the class?" iPhones allow push only after the site was added to the home screen. Show the short instruction there.

**Preferences.** A table with subjects (bookings, training, membership, community, offers) and channels (app, push, email, WhatsApp, SMS). Offers are off until the member turns them on. Messages about payment and safety cannot be turned off, and the page says so. Quiet hours stay.

**Campaigns.** Model `Campaign`: name, trigger (no visit for 7, 14, 30 days; trial without joining; membership ends; birthday; first week; plateau), template per channel, branch?, is_active, and `CampaignSend` (campaign, user, sent_at, result). Each person gets at most one campaign message per week. Show the effect: sent, came back within 7 days, joined. Services: `due_campaign_sends()`, `campaign_result(campaign)`.

## 7.21 Stock per branch (store)

**Models:** `BranchStock` (product, branch, quantity, low_at) with a unique pair and a check that the quantity is not negative, and `StockMovement` (product, branch, change, reason, order?, by?). The migration moves the current number to the branch that Samir names, or splits nothing and puts all into the first branch, with a note in the log. `Product.stock` stays as a property with the sum. `reduce_stock()` and `place_order()` lock the row of the right branch. Delivery orders take stock from one chosen branch. `StockCountView` supports a count with a scanner. `transfer_stock(product, from_branch, to_branch, quantity, by)` moves goods.

Add `ProductVariant` (product, name, sku, barcode, price?) and `ProductImage` (product, file, alt, order), `OrderDetailView`, order states "packed" and "out for delivery", and the return request that uses section 7.2.

## 7.22 Membership rules that feel fair (billing)

1. **Cancel at the end of the paid time (B15).** `cancel_membership(subscription, reason, at_end=True)`. New state text: "Ends on 13 Sep 2027". The member can take the cancellation back until then. Ending today remains possible for staff with a reason, together with a refund. Before cancelling, the page offers a freeze or a smaller plan once, without tricks, and the button "Cancel anyway" is equally visible.
2. **Change the plan.** `quote_plan_change(subscription, new_plan)` and `change_plan(...)` with a fair calculation by days: the rest of the old plan is credited.
3. **Change the home branch** in the profile, with the rule of the plan.
4. **Freeze** from the app with a start date, an end date and an early return. It exists. Show the new end date before the member confirms.
5. **Receipts.** All invoices in one list with a download of the whole year.
6. The page shows the full history of the membership as a time line.

## 7.23 Legal pages and consent (core, accounts)

**Model `LegalDocument`:** kind (terms, privacy, refund and cancellation, shipping and pickup, cookies, waiver, community rules, medical notice), version, title, body (Markdown), language, effective_from, is_current. **Model `ConsentRecord`:** user?, email?, purpose (terms, privacy, health data, photos in stories, offers by email, offers by WhatsApp, heart-rate screen), document?, given_at, withdrawn_at?, ip_address?, source.

1. Write a clear first draft of each document from the real functions of the site, and mark it: "Draft. A lawyer must check this before launch."
2. Sign-up, trial pass, tour and enquiry forms link to the privacy notice and record consent. Separate boxes for terms and for offers. Offers are not ticked.
3. Health data need their own clear consent with the purpose. Without it the member can still join, and the staff handles the declaration on paper.
4. When a document changes in an important way, members see it at the next login.
5. The privacy page has the tools: download my data, correct, withdraw a consent, delete my account, contact for complaints. The first and the last function exist already in members.
6. People under 18 need the consent of a parent. Ask for the date of birth at sign-up, and lead minors to a form with the name, phone and signature of a parent, checked at the front desk.
7. The site sets only necessary cookies, so it needs no cookie banner. If an analysis tool is added, it must work without cookies, or a real choice must come first.

## 7.24 Numbers for Samir without spying on visitors (administration)

Record a small set of events in the own database, without names for visitors: page of entry, finder started and finished, trial requested, tour booked, checkout started, payment done, class booked. Model `FunnelEvent` (name, day, source, branch?, count) as daily sums. The report "How people join" shows the steps and the losses by source and branch. Extend `funnel_steps()` from enquiries.

Retention gets a cohort table (joined in month X, still there after 1, 3, 6, 12 months), the reasons for cancelling, and a risk list with an explained score: visits falling, no booking, unanswered messages, end of plan. `risk_score(member)` returns points and reasons in words. Staff must see why a name is on the list.

---

# Part 8. Technical quality

## 8.1 Front-end libraries

Allowed: Bootstrap (only the parts in use), HTMX 2, Chart.js, Leaflet with a marker cluster plugin, SortableJS, html5-qrcode, canvas-confetti, Pannellum for the tour, MediaPipe Pose for the posture check. All of them are stored in `static/vendor/` with version and licence in the README there.

Not allowed: GSAP, AOS, Swiper, Lottie, Alpine, jQuery, React, icon fonts, any library from a CDN in production, except the payment script of the provider, which must come from the provider.

Move the pose software and its model from the two outside servers to the own server, or keep them outside and say it on the page as today. Decide by the size limit of the host.

## 8.2 Smaller and faster CSS

The site sends 232 KB of Bootstrap and uses a small part of it. Lighthouse estimates 237 KB of unused CSS on the home page.

1. Build an own `bootstrap.custom.css` once, with a script in `tools/build_css.py` or with the Sass files of Bootstrap: reboot, grid, utilities in use, dropdown, modal, toast, collapse. Commit the result. The site itself needs no build step.
2. Split `main.css` into `base.css`, `components.css`, `public.css`, `member.css`, `staff.css`. Each frame loads only what it needs. Target: below 45 KB compressed per page.
3. Use cascade layers: `@layer reset, bootstrap, tokens, base, components, pages, utilities`. Remove all `!important`.
4. Write readable CSS: one declaration per line in the source file. Compress it at `collectstatic`.
5. Use logical properties, `:has()`, container queries and `@starting-style` where all current browsers support them, with a simple fallback.

## 8.3 JavaScript

1. Load every script with `defer`. Load Chart.js, Leaflet, html5-qrcode, SortableJS and the pose software only on pages that need them, and heavy ones only after a tap or when they become visible.
2. Target: below 90 KB compressed on public pages, below 160 KB in the logger.
3. No inline event handlers. Move the small theme script in the head to a file or give it a nonce, so that the security header in section 8.7 works.
4. `localStorage` can throw an error in private windows. Wrap it. The theme script in `base.html` does not do this today.

## 8.4 Files, compression and cache

1. Add WhiteNoise with `CompressedManifestStaticFilesStorage` through the `STORAGES` setting. File names get a hash and can be cached for one year. This solves the old-file problem of B10.
2. The service worker takes the names of the files from the manifest, not from a fixed list, and its cache name contains the version of the release. Test an update from the old version: the old cache name is `gainzfit-v1`.
3. HTML pages with personal content get `Cache-Control: private, no-store`. Public pages may be cached for 60 seconds with `stale-while-revalidate`, if the visitor is not logged in and has no cart. Be careful with the CSRF token in the page: public pages that are cached must fetch forms separately.
4. `CACHES`: database cache by default, because it needs no extra service, and Redis by `REDIS_URL`. The PIN lock and all limits use this shared cache.
5. Cache the results that many people see: crowd level (30 seconds), forecast (6 hours), site settings (5 minutes, cleared on save), counters on the home page (10 minutes).

## 8.5 Database

1. The member dashboard uses 32 queries. Bring it to 15 or less. Workout history (21), today's program (20) and staff dashboard (20) to 12 or less. Write tests with `assertNumQueries` for the ten most used pages.
2. Test with real amounts of data. Command `seed_load --members 5000 --months 18` creates load data in a separate database. No page may need more than 300 ms on the server with it. Look at the query plans and add indexes.
3. Lists that grow without limit (audit log, check-ins, food logs, notifications) use paging by key for "older" links.
4. Delete old data by the rules in section 8.8, with the command `purge_old_data` and a dry-run option.

## 8.6 Search engines and sharing

1. Every public page has an own title below 60 characters and an own description of 110 to 155 characters. 16 pages share one text today: home, about, login, password reset, sign-up, branches, careers, class page, videos, contact, questions, offline, store, cart, stories, tour booking. Login, cart, offline and personal pages get `noindex`.
2. Add canonical addresses, Open Graph and Twitter tags in the block `{% block social %}`. The picture for sharing (1200 by 630) is made by a service with Pillow: photo or colour ground, title, logo. Create it once and store it.
3. `hreflang` for English and Hindi. Use the language in the address (`/hi/...`) for public pages through `i18n_patterns` with `prefix_default_language=False`. Old addresses stay valid.
4. Structured data: `ExerciseGym` for branches, `Person` for trainers, `Article`, `FAQPage`, `Product` with `Offer`, `Event` for classes, `BreadcrumbList`, `Organization` on the home page. Test each with a validator. Never mark things that are not visible.
5. Extend the sitemap: exercises, classes types, recipes, products, public challenges, legal pages, with the date of change.
6. Local pages for cities: `/gyms/mumbai/` with the branches of the city, if the text is useful and not copied.
7. Clean addresses for filtered lists: only useful combinations may be indexed.

## 8.7 Security

1. Security headers by a small middleware: Content-Security-Policy with nonce (start in report-only mode, then switch it on), `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` that allows camera only for the own site, `X-Content-Type-Options`, HSTS for one year after the site has run well for two weeks.
2. The payment script, the maps and the video player are the only outside sources in the policy.
3. Uploads: check the real type of the file, not its name. Re-encode pictures. Serve downloads with `Content-Disposition: attachment`. Limit the number of pixels (40 million) against memory attacks.
4. Every view that takes an id checks the rights in the query. Write one test per role for "foreign object gives 404" for: payments, invoices, bookings, messages, photos, plans, orders, posture reports, notes, leads, applications.
5. Redirect targets (`next`) only to the own site.
6. Audit log: also for reading health answers, exports, refunds, role changes, two-step changes, kiosk devices.
7. Dependencies: `pip-audit` runs in the automatic check. `SECRET_KEY` changes are possible with `SECRET_KEY_FALLBACKS`.
8. Change the `SECRET_KEY` before launch, because the project folder was shared as a zip together with `.env`.

## 8.8 Private data

1. Make a table in `docs/DATA.md`: which data, why, who can see it, how long it is kept, how it is deleted. Cover: account, health declaration, medical notes, injuries, posture angles, photos, measurements, messages, payments, check-ins, leads, applications, kiosk, consent, logs.
2. Keep times (a proposal, the lawyer confirms): leads without contact 12 months, trial guests 12 months, login records 90 days, check-ins 24 months in detail and then only sums, health data until 3 months after the membership ends, invoices as long as tax law asks.
3. The posture check runs in the browser. Say clearly that no video leaves the phone. Only the angles are stored, and a photo only if the member adds it.
4. The data export (JSON) also contains the new models. Add a readable HTML version in the same zip.
5. Texts that go to an outside AI service (meal photo, assistant) contain no name, no email and no health answers, and need a consent of their own.

## 8.9 Optional PostgreSQL and more than one server

`DATABASE_URL` selects PostgreSQL, through `env.db()`. Without it SQLite stays. Run the tests with both in the automatic check. For SQLite in production: WAL mode, `synchronous=NORMAL`, daily copy with the backup function of SQLite, and one server only. `docs/DEPLOY.md` says when to change: more than 3 branches in daily use, or more than one server, or "database is locked" in the log.

## 8.10 Python packages

| Package | Why |
| --- | --- |
| `whitenoise` | Compressed files with versions |
| `pyotp` | Two-step login |
| `pywebpush` | Push messages |
| `markdown-it-py`, `nh3` | Articles and legal texts, cleaned |
| `cryptography` | Encrypt the secrets of two-step devices |
| `gunicorn` | Production server on Linux |
| `psycopg[binary]` | Only with PostgreSQL |
| `sentry-sdk` | Only when `SENTRY_DSN` is set |
| `polib` | Work on translations without outside tools |

Development only: `playwright`, `axe-playwright-python` or the axe script, `pip-audit`, `coverage`, `ruff`, `black`. Remove `colorama` from the main list, since only Windows needs it. Pin every version. Pictures in AVIF need no extra package, because the installed Pillow 13 writes them.

## 8.11 Hindi in full

Only 5 of 266 templates have translation tags.

1. Wrap every text in templates, forms, models, services, JavaScript and emails that a visitor, member or trainer can see. Staff pages follow later. JavaScript gets its texts from `data-` attributes or from Django's `JavaScriptCatalog`.
2. Content in the database: fields with the ending `_hi` for class types, exercises, plans, amenities, questions, legal texts, programs, recipes, badges, challenges, message templates. A filter `|local:"name"` returns the right language and falls back to English.
3. Dates, plurals and numbers by the functions of Django. Indian grouping stays in both languages. Figures stay in Latin form.
4. A test opens every public and member page in Hindi and fails when it finds an English sentence from a list of marked texts. Command `check_translations` shows missing and unclear entries.
5. A Hindi speaker must read all texts before launch. Mark machine-made translations with `#, fuzzy` until then.
6. Layout: Hindi words are taller and often longer. Check buttons, tabs and the tab bar at 360 pixels.

## 8.12 Demo data

`seed_demo` stays, because it is very useful. Add a setting `SHOW_DEMO_DATA` and the field `is_demo` for stories, trainers, reviews, articles and branches that the command creates. On a live site (`DEBUG=False` and `SHOW_DEMO_DATA=False`) public pages leave out everything with `is_demo=True`. A system check warns when such rows are published. Remove the published "Sample story" from the seed, and create it as unpublished.

## 8.13 The installable app

1. Manifest with new colours, both icon forms, screenshots, shortcuts ("Check-in code", "Start workout", "Book class", "Log food"), `display: standalone`, `id`, and the language of the user.
2. Offline: check-in code, today's workout, logger, timetable of the last visit with the sentence "Last updated 9:12", offline page.
3. Update message: "A new version is ready. Reload." Never reload during an open workout.
4. Install invitation only after the second visit or after joining, as a quiet row, never as a window. On iPhones show the two steps with a drawing.
5. Badge on the app icon for unread messages, where supported.

## 8.14 Accessibility

The result of the automatic test is already very good. Machines find less than half of the problems, so do the rest by hand.

1. Fix the two known findings: overlapping map pins on `/branches/` (use grouped pins and the list as the main way) and the table on `/progress/` that cannot get the focus on phones.
2. Walk through these ten tasks with the keyboard only and then with a screen reader (NVDA on Windows, TalkBack on Android): find a gym, try a free day, join and pay, log in, book a class with a spot, cancel it, log a set, add food, report an injury on the body map, write to the trainer.
3. The body map, the spot map and the drag-and-drop pages have an equal way without a pointer: lists, buttons, select fields. The lead board has this today. The new timetable editor needs it too.
4. New content by HTMX is announced in a live region, and the focus moves only when the user expects it.
5. Touch targets at least 44 by 44 pixels for members, 24 by 24 with distance for staff tables.
6. The pages work at 200% text size and at 400% zoom without sideways scrolling.
7. Charts have a text that says the finding, and the table with numbers.
8. The rest timer has a pause and can be extended. No other page has a time limit without a warning.
9. Every video has subtitles. Exercise loops have a text description in the steps.
10. High contrast mode of Windows: focus, selected state and icons stay visible.

---

# Part 9. Content

## 9.1 Photo list for one day per branch

Give this list to Samir as `docs/PHOTO_LIST.md`. A new phone is good enough if the light is good. Take each picture in wide and in upright format. Ask each person to sign the photo permission first (form in `docs/PHOTO_PERMISSION.md`, written with section 7.23).

| No. | Picture | Where it is used |
| --- | --- | --- |
| 1 | Entrance from the street, daylight, with sign | Branch page, map |
| 2 | Front desk with a person who greets | Branch page, contact |
| 3 | Strength floor, wide, 3 to 5 people training | Branch hero |
| 4 | Free weights with a member during a lift | Home, programs |
| 5 | Cardio area | Branch gallery |
| 6 | Studio during a class, from the side of the trainer | Classes, home |
| 7 | The same studio empty | Spot map |
| 8 | Changing room, clean, without people | Branch gallery |
| 9 | Showers and lockers, without people | Branch gallery |
| 10 | Sauna, steam room, ice bath, without people | Recovery page |
| 11 | Café counter with a shake | Café |
| 12 | Trainer portrait, 4 to 5, neutral wall, daylight from the side | Trainer list |
| 13 | Trainer with a member during a correction | Trainer page |
| 14 | Older member, beginner, woman at the squat rack, member with a disability if somebody wants to take part | Everywhere |
| 15 | Hands with chalk, bar with plates, handwritten log book | Article headers, empty states |
| 16 | Early morning, 6 am, first members | Home video or story |
| 17 | 6 to 10 seconds of video: walk from the door to the strength floor, held steady | Home hero |
| 18 | 360 degree picture from the middle of each area, by a phone app or a 360 camera | Virtual tour |

## 9.2 Designed pictures without people, for the time before the photos

Make these as SVG or as rendered pictures. They are honest, because they do not pretend to show the branch.

1. **Floor plan** of a branch as a line drawing in ink on chalk, with the areas named and the squat racks as small rectangles. One per branch from the true list of equipment.
2. **Weight plate** seen from the front, cropped large, with the true number on it, in ink and chalk, one cobalt ring.
3. **Chalk mark**: a real scan of chalk on a dark board, for story and article headers.
4. **The week**: seven bars with the load of each day, for program cards, drawn from the data of the program.
5. **The lift**: side view of a figure in three positions as line drawing, for exercise cards, from the muscle figures that exist.
6. **Class time**: the start time set very large, "6:30", with the colour marker of the class type, for class cards without a photo.

If an image generator is used for objects or textures, use this text as a start and change the subject: "Product photograph of a single steel weight plate on a light grey floor, soft daylight from the left, chalk dust, cool neutral tones with one deep blue rubber ring, very sharp, no text, no logo, no people." Check each result for wrong text, wrong numbers and impossible parts.

## 9.3 Training programs to add

The generator and the builder exist. Write these programs with real, balanced plans, with target reps in reserve, progress over the weeks, a lighter week, and an easier choice for each hard lift. A certified trainer must read each one before it is published.

1. First 4 weeks in the gym, 2 days, full body, machines and dumbbells.
2. Full body strength, 3 days, 8 weeks.
3. Upper and lower body, 4 days, 8 weeks. Exists as "Hypertrophy foundation".
4. Push, pull, legs, 6 days, 10 weeks, advanced.
5. Strength peak, 4 days, 12 weeks. Exists.
6. Fat loss with dumbbells, 3 days, 6 weeks. Exists.
7. Home without equipment, 3 days, 4 weeks. Exists.
8. Home with one pair of dumbbells, 4 days, 6 weeks.
9. Glutes and legs, 3 days, 6 weeks. Exists.
10. Back after a break, 2 to 3 days, 4 weeks.
11. Over 50: strength and balance, 2 days, 8 weeks.
12. First pull-up, 3 short sessions, 8 weeks.
13. Kettlebell basics, 3 days, 4 weeks.
14. Strength for runners, 2 days, 8 weeks.
15. Desk workers: mobility and posture, 15 minutes a day, 4 weeks.
16. Training during Ramadan or fasting days, 3 days, 4 weeks, with advice on time and load.

Plans for pregnancy or after an operation are not published as free programs. Lead to a trainer and a doctor.

## 9.4 Foods and recipes

- Bring the food table to 400 entries: Indian dishes by region, rotis and rice by size, sweets, snacks, fruit, packaged foods with barcode. Every entry has a source (for example the Indian Food Composition Tables or the label of the pack) in the new field `Food.source`. Never estimate numbers without marking them as an estimate.
- Household measures for each food: katori, cup, piece, tablespoon, with grams (`FoodPortion`: food, name, grams).
- 30 recipes: 10 breakfasts, 10 main dishes, 5 snacks, 5 drinks. At least 18 vegetarian, 6 vegan, 6 Jain. Up to 30 minutes, common ingredients, steps in the right order, nutrition calculated from the foods in the table, not typed by hand. Service `recipe_nutrition(recipe)`.

## 9.5 Articles

Twenty articles of 700 to 1,200 words, each with one clear answer in the first paragraph, sources for health statements, and a link to a tool, program or class. Suggested titles: How often should a beginner train? What does "2 reps in reserve" feel like? How to choose a starting weight. The five machines to start with. What to eat before a 6 am workout. Protein in a vegetarian Indian diet. Creatine: what is known. Do you need supplements? Sore or injured: how to tell. Sauna after training: what it does. How to use the ice bath safely. Training with lower back pain: when to stop. Sleep and strength. How a personal trainer plans your first month. Women and heavy weights. Training over 50. Fasting and training. What the crowd forecast tells you. How to come back after a break. How to read the strength levels.

Write drafts, keep them unpublished, and name the trainer who must check them.

## 9.6 Texts for the main pages

Use these as a start. Samir may change them. Prepare the Hindi version at the same time.

| Place | English | Hindi |
| --- | --- | --- |
| Hero headline | Know exactly what to lift next. | अगला सेट कितने वज़न का? यहाँ पता चलता है। |
| Hero text | Gyms, group classes, coaching and a training log that tells you your next weight. | जिम, ग्रुप क्लास, कोचिंग और एक ट्रेनिंग लॉग जो आपको अगला वज़न बताता है। |
| Main action | Try a free day | एक दिन मुफ़्त आज़माएँ |
| Second action | Find your gym | अपना जिम खोजें |
| Prices title | One price. GST included. | एक कीमत, GST के साथ। |
| Prices text | Freeze, change or cancel online. | ऑनलाइन रोकें, बदलें या बंद करें। |
| Classes title | Classes with places left | क्लास जिनमें जगह बाकी है |
| Coaches title | People who know your name | लोग जो आपको नाम से जानते हैं |
| Closing title | Come once. Then decide. | एक बार आइए। फिर तय कीजिए। |
| Closing text | Choose a gym and a day. Your pass arrives by email. | जिम और दिन चुनें। पास ईमेल से मिलेगा। |
| Booking done | You are in. Free to cancel until {time}. | आपकी जगह पक्की है। {time} तक मुफ़्त में रद्द कर सकते हैं। |
| Waitlist | Full. You are number {n} in line. | क्लास भर गई है। आपका नंबर {n} है। |
| Record | New best: {weight} kg for {reps}! | नया रिकॉर्ड: {weight} किलो, {reps} रेप! |
| Offline | No connection. Your sets are saved on this phone. | इंटरनेट नहीं है। आपके सेट इस फ़ोन में सुरक्षित हैं। |
| Payment check | We are checking your payment. This takes a few seconds. | हम आपका पेमेंट जाँच रहे हैं। इसमें कुछ सेकंड लगेंगे। |

---

# Part 10. Running the site

## 10.1 Settings

Split nothing into many files. Keep one `settings.py` and add clear groups: hosts and proxies, database, cache, files, email, payments, messages, limits, security, logging, features. Add system checks for a live site that stop with a clear sentence when something is missing: `SITE_URL`, email server, payment keys, webhook secret, proxy count, support phone.

## 10.2 Logging and errors

`LOGGING` writes readable lines in development and JSON lines in production, with request id, user id, path, status and time. Never log passwords, tokens, health data, card data or full phone numbers. The request id appears on the error page. With `SENTRY_DSN` errors go to Sentry, without personal data.

`/health/` answers fast for the load balancer. `/health/full/`, protected by a key, checks database, cache, free disk space, waiting messages, last run of each scheduled command, and the age of the last backup.

Model `JobRun` in administration (name, started_at, finished_at, ok, summary) is written by each scheduled command through a base class `TrackedCommand`. The staff dashboard shows a warning when a command is late. A lock prevents that the same command runs twice at once.

## 10.3 Backups

Command `backup_site`: database, media, private media, encrypted, with date, to a folder or an S3-compatible storage. Keep 7 daily, 4 weekly and 12 monthly copies. Command `restore_site --check` restores into a temporary place and compares counts. Do a real restore once before launch and write the time it took in `docs/DEPLOY.md`.

## 10.4 Deployment

Write `docs/DEPLOY.md` as a recipe that a beginner can follow, for one simple host with a permanent disk and for a small Linux server with Nginx, gunicorn and systemd. Include: domain and certificate, environment file, scheduled commands, webhook address, media rule (never serve `private_media/`), first admin with two-step login, going back to the last version.

Add a `Dockerfile` and `docker-compose.yml` for people who prefer it. Add `.gitattributes` with `* text=auto eol=lf` and binary rules.

## 10.5 Automatic checks on GitHub

One workflow on each push: install, Ruff, Black, `check --deploy` with example settings, migrations check, tests with SQLite and PostgreSQL, coverage at least 90% for services and 80% in total, `pip-audit`, a browser test of the ten main tasks, axe on all public and member pages in both themes, and the size budget of Part 12. Keep the run below 10 minutes.

---

# Part 11. The phases

Work in this order. Each phase ends with a working site, green tests, screenshots and a commit. Do not start a phase before Samir accepted the last one.

## Phase 0. Safety net

- Create the branch. Run all tests and checks and write the numbers in `docs/UPGRADE_LOG.md`.
- Add `.gitattributes` and normalise line endings in one separate commit (B19).
- Take screenshots of 40 pages before any change, in both themes and in two sizes, in `docs/before/`. Do not commit the private ones.
- Write the browser test of the ten main tasks from section 8.14 against the old design, so that you see later what breaks. Find elements by role and name, not by CSS class.
- Read all files that Part 3 names and confirm each finding. If one is wrong or already repaired, write that in the log.
- Give Samir a list of the questions that only he can answer (Part 14).

**Done when:** the log exists, the ten tasks pass, the repository is clean. **Commit:** `Phase 0: baseline, line endings and browser tests`.

## Phase 1. Money, access and safety

Sections 7.1, 7.2, 7.4, 7.6, 7.7, 7.23 (drafts and consent), the contact messages of 7.19, the outbox of 7.20, logging, cache, `STORAGES`, and the checks of 10.1.

**Done when:**

- 12 wrong logins from one address do not stop another account from logging in, and 10 wrong tries for one account do.
- With one trusted proxy, 40 visitors behind it can send 40 enquiries.
- Closing the browser after a payment in test mode still gives a membership within a minute.
- A refund ends or reduces the product, creates a credit note and appears in the report.
- The kiosk cookie opens no other page, tested with ten addresses.
- A failed mail server leaves a visible failed message, not silence.

**Commit:** `Phase 1: payments with webhook and refunds, safe login, kiosk devices, consent`.

## Phase 2. New look, foundations

Part 4 and Part 5: tokens, fonts, buttons, forms, components, icons, dialogs, motion, chart style, emails, PDFs, app icons, style guide page. No page gets a new layout yet, except where a component changes it.

**Done when:** the search of section 4.6 finds nothing; the style guide shows all components in both themes; axe finds no contrast error on all pages in both themes; the old block of names is deleted; the browser dialog is gone.

**Commit:** `Phase 2: design system 2, chalk, ink, cobalt and marigold`.

## Phase 3. Frames and navigation

Section 6.1, the search of 7.9, the system pages of 6.16.

**Done when:** each role sees only its own navigation; the ten most used places of each role are at most two taps away; no public entry leads to a login; the menu works with keyboard and screen reader.

**Commit:** `Phase 3: public, member and staff frames, site search`.

## Phase 4. Public site

Sections 6.2, 6.3 and 6.5 to 6.7 for visitors, 6.12, 6.13, picture handling of 5.9, tour 7.13, articles of 7.18, finder 7.8, jobs and franchise of 7.19, search engine work of 8.6.

**Done when:** a person who has never seen the site answers three questions after five seconds (what is it, where is it, what do I do); no sample text is public; each page has its own description and share picture; the finder gives a sensible result for ten test people that you describe in the test.

**Commit:** `Phase 4: public website with real data and plan finder`.

## Phase 5. Join, pay and membership

Section 6.4, sign-up and checkout in three steps (plan and branch, person, payment), 7.3, 7.22, the student, family and company parts of 7.14.

Checkout order: summary always visible, UPI first, coupon hidden behind a link, start date "today" preselected, login by code for existing members, clear states for waiting, success and failure. After success: check-in code, first class suggestion, app installation, profile questions that are still open.

**Done when:** a new person joins on a phone in less than two minutes in a test; every price is a whole number and equal on all pages, in the invoice and at the provider; cancelling, undoing the cancellation, freezing and changing the plan work and are tested at month ends and in a leap year.

**Commit:** `Phase 5: checkout, autopay and fair membership rules`.

## Phase 6. Member app

Sections 6.8 to 6.11, 7.15, 7.16, guest passes of 7.14, community safety 7.17, preferences and push of 7.20.

**Done when:** "Today" shows the right card in all seven situations, each with a test; the check-in code opens offline; booking takes two taps; every list has an empty state; a blocked person is invisible in all places.

**Commit:** `Phase 6: member home, quiet alerts, guest passes, safe community`.

## Phase 7. Training

Sections 7.10, 7.11 and the exercise and program parts of 6.6 and 6.9, media tools, the programs of 9.3 as drafts.

**Done when:** a planned workout with 5 exercises and 17 sets can be logged with 17 taps on the check mark plus the changes; the same workout works in flight mode and arrives once; editing and deleting a set corrects the records; the zone points agree with a calculation by hand.

**Commit:** `Phase 7: fast logger, supersets, plate calculator, heart rate`.

## Phase 8. Staff and trainer work

Sections 6.14, 6.15, 7.5, 7.12, 7.21, 7.24.

**Done when:** a manager can plan a week, move a class, invite a colleague, change the holiday hours, answer a message, approve a small refund and count the stock without `/admin/`; each of these has a rights test for all six roles; the point of sale handles a sale of three products in less than 20 seconds.

**Commit:** `Phase 8: manage area, point of sale, class reviews, stock per branch`.

## Phase 9. Hindi, speed, app, accessibility

Sections 8.2 to 8.5, 8.11, 8.13, 8.14, campaigns and newsletter.

**Done when:** the budget of Part 12 is met; the Hindi test passes; the manual walk with keyboard and screen reader is written in the log with date and findings; the app installs and updates.

**Commit:** `Phase 9: Hindi, performance, installable app, accessibility`.

## Phase 10. Launch

Part 10, section 8.7, 8.8, load test, backup and restore, deployment, documents for staff ("How to open a class", "How to refund", "How to add a branch", each on one page with pictures).

**Done when:** the site runs on the real address with test payment, a restore was done, `check --deploy` is clean, Samir went through the launch list in Part 14, and the README describes the project as it is now, without old screenshots.

**Commit:** `Phase 10: production setup, backups, documents`.

---

# Part 12. The scorecard

Measure these numbers at the end of the phases that are named, and write them in `docs/SCORECARD.md` with the date, the tool and the settings. A number without a measurement is not reached.

## 12.1 Speed

Measure on the production settings, not on the development server, with a throttled mid-range phone (Lighthouse mobile, middle value of five runs), and later with real visitors.

| Page | Performance today | Target | LCP today | Target |
| --- | --- | --- | --- | --- |
| Home | 83 | 95 | 4.1 s | 2.2 s |
| Prices | 86 | 97 | 3.5 s | 1.8 s |
| Timetable | 84 | 96 | 3.6 s | 2.0 s |
| Branch page | not measured | 95 | not measured | 2.3 s |
| Trainer page | not measured | 96 | not measured | 2.0 s |
| Member home | not measured | 95 | not measured | 1.8 s |
| Logger | not measured | 95 | not measured | 1.8 s |

The values of today come from the development server without compression, so part of the gain comes from the server setup alone.

| Budget per page | Limit |
| --- | --- |
| Layout shift (CLS) | 0.05 |
| Reaction to a tap (INP) | 200 ms, in the logger 100 ms |
| HTML, compressed | 25 KB |
| CSS, compressed | 45 KB |
| JavaScript, compressed | 90 KB public, 160 KB logger |
| Fonts | 2 files, 180 KB at most |
| First picture | 120 KB on a phone |
| Whole home page on a phone, first view | 600 KB without the video |
| Server time | 200 ms for public pages, 300 ms for member pages |
| Database queries | 15 per page at most |

## 12.2 Quality

| Subject | Target |
| --- | --- |
| Accessibility, Lighthouse and axe | 100 and no finding on all pages, both themes, phone and desktop |
| Manual accessibility walk | 10 of 10 tasks done with the keyboard and with a screen reader |
| Search engines, best practices | 100 |
| Tests | All 808 old ones and at least 500 new ones, green |
| Coverage | 90% of services, 80% in total |
| Languages | 100% of visitor and member texts in English and Hindi |
| Sideways scrolling | None from 320 to 1920 pixels |
| Broken links | 0 |
| Pages with own description and share picture | 100% of public pages |
| Old colours | 0 results in the search of section 4.6 |

## 12.3 Use

Test with at least five people who do not know the site: two members, one person who never went to a gym, one trainer, one person from the front desk. Give them the task and stay silent.

| Task | Target |
| --- | --- |
| Say what the site offers after 5 seconds | 5 of 5 |
| Find the price of a plan for three months | Under 30 seconds |
| Book a free day | Under 60 seconds |
| Join and pay, test mode | Under 2 minutes |
| Book tomorrow's evening class as a member | Under 15 seconds |
| Log three sets | Under 30 seconds without the lifting |
| Check in a member at the desk | Under 5 seconds |
| Sell a shake and a towel | Under 20 seconds |
| Move a class to another hour | Under 45 seconds |

## 12.4 Look

Go through this list for every public page and the five most used member pages. One "no" means the page is not finished.

1. Is it clear within two seconds what the main action is?
2. Is there only one filled cobalt button in view?
3. Does marigold appear only for something that was earned or for the one popular plan?
4. Is there a real picture or a real number, not decoration?
5. Would the page be recognised without the logo?
6. Is every card needed as a card?
7. Is the space inside groups smaller than the space between groups?
8. Do all headings say something, instead of only naming a subject?
9. Is the light theme as good as the dark theme?
10. Does the page look right with the shortest and the longest possible content, and in Hindi?
11. Is there no empty hole in the grid at 768, 1024 and 1440 pixels?
12. Would you show this page to a customer who pays ₹59,000 a year?

---

# Part 13. How to report after each phase

Use this format and nothing more. Samir reads it on his phone. Use simple words and explain a technical word when you need one.

```
Phase N is finished: <name>

What is better now
- up to six points, seen from the user

Closed findings: B1, B2, U7, ...
Numbers: tests, coverage, Lighthouse before and after, axe

Please look at these pages
- address and what to look at, up to six

I decided on my own
- decision and reason

Not finished or not certain
- say it openly, with the reason

I need from you
- at most three questions, each with my suggestion

Next: Phase N+1, what it will change
```

Rules for the report:

1. Never write that something works if you did not run it. Say "not tested" where it is true.
2. Attach screenshots of the main pages, phone and desktop, light and dark.
3. When a target of Part 12 is missed, name the number, the reason and the plan.
4. When a test failed and you changed the test, say so.

---

# Part 14. What only Samir can deliver

Ask for these at the end of Phase 0, and remind him at the phase in the last column. Continue the work without them where possible, with the honest empty states.

| No. | What | Why | Needed in phase |
| --- | --- | --- | --- |
| 1 | Is GainzFit a real gym chain or a study project? Which branches are real? | Decides whether the names, addresses and phone numbers of today may stay | 1 |
| 2 | Legal name, address, GSTIN for each state | Invoices | 1 |
| 3 | Answer of an accountant: right GST rates, codes, rules for refunds | Prices and invoices | 1 |
| 4 | Check by a lawyer: terms, privacy, refunds, health waiver, rules for minors | Launch | 1 and 10 |
| 5 | Razorpay account, test keys, webhook secret, later live keys | Payments | 1 |
| 6 | Photos and videos by the list of 9.1, with signed permissions | Trust, the largest effect of all | 4 |
| 7 | True profiles of trainers: photo, certificates, languages, own words | Trust | 4 |
| 8 | At least 6 true member stories with permission | Trust | 4 |
| 9 | True prices, plan rules, holidays, parking, women-only hours | Branch and price pages | 4 and 5 |
| 10 | WhatsApp Business account, approved texts, SMS sender registration | Messages | 6 |
| 11 | Domain, email address, email service with SPF, DKIM and DMARC | Emails that arrive | 1 and 10 |
| 12 | Exercise videos, or a budget for a filming day with one trainer | Exercise library | 7 |
| 13 | A person who reads all Hindi texts | Quality | 9 |
| 14 | A certified trainer and, for food and health pages, a dietitian or physiotherapist who checks the texts | Safety | 7 and 9 |
| 15 | Hosting account | Launch | 10 |

If GainzFit is a study project without real branches, say so on the site in the footer: "Demo project. No real gym, no real payments." Use `SHOW_DEMO_DATA=True` and test payments, and leave out everything that would pretend to be a real business: invented reviews, stories, certificates and legal registrations. The quality rules of this file stay the same.

---

# Appendix A. New classes and functions, app by app

These come on top of the 392 classes that the original spec names. Fields and rules are in Part 7. Methods that Django already provides are not listed. Admin classes, demo code and tests are not counted.

## A0. Existing code that gets new methods or fields

| Class or function | App | Change |
| --- | --- | --- |
| `client_ip()` | core | Reads the address behind trusted proxies |
| `Branch` | core | `tax_registration`, `parking_info`, `women_only_hours`, `metro_station`, `review_url`, `is_demo` |
| `ContactMessage` | core | `topic`, `branch`, `reference`, `assigned_to`, `answered_at` |
| `CareerOpening` | core | `slug`, `work_type`, `pay_range`, `closing_date`, `get_absolute_url()` |
| `Testimonial` | core | `is_demo`, `permission_file` (private), `quote` |
| `LoginForm` | accounts | Counts wrong tries per account and per address |
| `TrainerReview` | trainers | `reply`, `replied_by` |
| `Enquiry` | enquiries | `details` (JSON), interest "Franchise", source "Guest pass" |
| `VirtualTour` | tours | `panorama`, `scene_name`, `start_angle`, `hotspots` |
| `build_ics()` | tours | Moves to `apps/core/ics.py`, the old import stays valid |
| `ProgramExercise`, `SetLog` | programs, workouts | `superset_group` |
| `ClassType` | classes | `tone`, `name_hi`, `description_hi` |
| `PaymentGateway`, `DummyGateway`, `RazorpayGateway` | billing | `verify_webhook()`, `parse_webhook()`, `fetch_order_payments()`, `refund()`, `create_mandate()`, `cancel_mandate()` |
| `Payment` | billing | `fulfilled_at`, `failure_reason`, `refunded_amount`, two new states |
| `cancel_membership()` | billing | `at_end` |
| `gst_split()` | billing | State of the place of supply |
| `KioskCheckInView` | attendance | Uses `KioskDeviceMixin` |
| `Food` | nutrition | `source` |
| `import_wearable_csv()` | progress | Heart rate |
| `Post` | community | `is_hidden` |
| `Product` | store | `stock` becomes the sum of all branches, `sac_or_hsn` |
| `Article`, `NewsletterSubscriber` | blog | `updated_on`, `reviewed_by`, `sources`, Hindi fields; `unsubscribed_at`, `language`, `source` |
| `SMSChannel`, `WhatsAppChannel` | notifications | Choose a provider by the setting |

## A1. core

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `TaxRegistration` | Model | GST registration of one state | `clean_gstin()`, `next_invoice_number()` |
| `BranchPhoto` | Model | Picture of a branch with text, order and kind | `__str__()` |
| `BranchHoliday` | Model | Special opening hours on one date | `__str__()` |
| `LegalDocument` | Model | One version of a legal page | `publish()`, `current()` |
| `ConsentRecord` | Model | Who agreed to what, and when | `withdraw()` |
| `JobApplication` | Model | Application for a job with a private CV | `close()` |
| `SearchMiss` | Model | Search words that found nothing | `__str__()` |
| `RateLimitMixin` | Mixin | Stops too many requests with status 429 | `rate_key()`, `dispatch()` |
| `SecurityHeadersMiddleware` | Middleware | Adds the headers of section 8.7 | `__init__()`, `__call__()` |
| `JobApplicationForm` | Form | Apply with CV | `clean_cv()`, `clean_phone()` |
| `FranchiseForm` | Form | City, space, budget | `clean_phone()` |
| `BranchForm` | Form | Edit the page of a branch | `clean_opening_hours()` |
| `SearchView` | View | Search over the whole site | `get_context_data()` |
| `LegalDocumentView` | View | Shows the current version | `get_object()` |
| `CityView` | View | All branches of one city | `get_queryset()` |
| `CareerDetailView` | View | One job | `get_context_data()` |
| `JobApplyView` | View | Sends an application | `form_valid()` |
| `JobApplicationListView` | View | Applications for staff | `get_queryset()` |
| `FranchiseView` | View | Page and form for partners | `form_valid()` |
| `ContactInboxView` | View | Contact messages for staff | `get_queryset()`, `post()` |
| `BranchManageView` | View | Photos, hours, amenities | `get_object()`, `form_valid()` |
| `StyleguideView` | View | All components in all states | `get_context_data()` |
| `FullHealthView` | View | State of all parts, with a key | `get()` |

**Functions:** `hit()`, `is_blocked()`, `search_site()`, `record_consent()`, `make_variants()`, `share_image()`, `price_from_total()`, `nearest_branches()`, `notify_contact_message()`.

## A2. accounts

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `TwoFactorDevice` | Model | Secret for the authenticator app | `verify()`, `confirm()` |
| `RecoveryCode` | Model | Emergency codes for one use | `use()` |
| `StaffInvite` | Model | Invitation with role and branch | `is_valid()`, `accept()` |
| `LoginCode` | Model | Login with a code instead of a password | `check_code()`, `is_expired()` |
| `TwoFactorForm` | Form | Six digits | `clean_code()` |
| `StaffInviteForm` | Form | Email, role, branch | `clean_role()`, `clean_email()` |
| `LoginCodeForm` | Form | Email, then code | `clean()` |
| `TwoFactorSetupView` | View | Shows the QR code and checks the first code | `get_context_data()`, `form_valid()` |
| `TwoFactorVerifyView` | View | Second step of the login | `form_valid()` |
| `RecoveryCodesView` | View | Shows new codes once | `post()` |
| `LoginCodeView` | View | Sends and checks the code | `form_valid()` |
| `LogoutEverywhereView` | View | Ends all sessions | `post()` |
| `StaffListView` | View | Staff of the branch | `get_queryset()` |
| `StaffInviteView` | View | Invites a colleague | `form_valid()` |
| `AcceptInviteView` | View | Sets the password | `get_object()`, `form_valid()` |
| `StaffStateView` | View | Changes a role or stops access | `post()` |

**Functions:** `login_is_blocked()`, `record_login_failure()`, `clear_login_failures()`, `send_login_code()`, `needs_two_factor()`, `end_all_sessions()`.

## A3. members

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `PlanFinderResult` | Model | Answers and recommendation | `get_absolute_url()`, `is_expired()` |
| `GuardianConsent` | Model | Parent of a member under 18 | `is_confirmed()` |
| `PlanFinderForm` | Form | Six questions | `clean()` |
| `GuardianConsentForm` | Form | Name, phone, signature | `clean()` |
| `PlanFinderView` | View | One question per screen | `get_form()`, `form_valid()` |
| `PlanFinderResultView` | View | Program, classes, trainer, plan | `get_context_data()` |
| `CalendarFeedView` | View | All bookings as a calendar | `get()` |
| `CheckInCodeView` | View | Changing QR code, also offline | `get()` |

**Functions:** `recommend_start()`, `explain_recommendation()`, `today_focus()`, `calendar_entries()`, `renew_calendar_token()`, `is_minor()`.

## A4. trainers

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `TrainerAbsence` | Model | Holiday or illness | `overlaps()` |
| `TrainerAbsenceForm` | Form | From, to, reason | `clean()` |
| `TrainerManageListView` | View | Trainers of the branch | `get_queryset()` |
| `TrainerEditView` | View | Profile for managers | `get_object()`, `form_valid()` |
| `TrainerAbsenceView` | View | Adds an absence | `form_valid()` |
| `ReviewReplyView` | View | Answers a review | `post()` |

**Functions:** `next_free_time()`, `similar_trainers()`.

## A5. programs

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `ProgramCompareView` | View | Two programs next to each other | `get_context_data()` |

**Functions:** `week_load()`, `completed_workouts_percent()`, `program_drawing()`.

## A6. enquiries

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `LeadBulkView` | View | Assign or change many leads | `post()` |

**Functions:** `first_response_minutes()`, `lead_from_guest_pass()`, `is_duplicate_lead()`.

## A7. tours

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `TourSceneView` | View | One 360 degree scene | `get_context_data()` |

**Functions:** `tour_scenes()`.

## A8. training

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `SetComment` | Model | Comment of the trainer on one set | `__str__()` |
| `NoteTemplate` | Model | Text block for session notes | `__str__()` |
| `SetCommentView` | View | Adds the comment | `form_valid()` |
| `PackageManageView` | View | PT packages for managers | `get_queryset()`, `form_valid()` |

**Functions:** `client_status()`, `copy_last_note()`.

## A9. administration

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `JobRun` | Model | Each run of a scheduled command | `finish()` |
| `FunnelEvent` | Model | Daily sums of steps before joining | `__str__()` |
| `TrackedCommand` | Command base | Lock, log and error report for commands | `run()`, `handle()` |
| `EquipmentEditView` | View | Adds and changes a machine | `form_valid()` |
| `AnnouncementListView` | View | All announcements with state | `get_queryset()`, `post()` |
| `PaymentListView` | View | Payments with search | `get_queryset()` |
| `FunnelReportView` | View | How people join | `get_context_data()` |
| `CohortReportView` | View | Who stays how long | `get_context_data()` |
| `BackupSiteCommand` | Command | backup_site.py | `handle()` |
| `RestoreSiteCommand` | Command | restore_site.py | `add_arguments()`, `handle()` |
| `PurgeOldDataCommand` | Command | purge_old_data.py | `add_arguments()`, `handle()` |
| `SeedLoadCommand` | Command | seed_load.py | `add_arguments()`, `handle()` |

**Functions:** `staff_tasks()`, `risk_score()`, `cohort_table()`, `record_funnel_event()`, `late_jobs()`, `report_sentence()`, `compare_periods()`.

## A10. exercises

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `ExerciseMedia` | Model | Loop, photo or video of an exercise | `is_ready()` |
| `ExerciseNote` | Model | Own note of a member | `__str__()` |
| `ExerciseNoteView` | View | Saves the note | `post()` |
| `ExercisePickerView` | View | Searchable list for the logger | `get_queryset()` |
| `CheckExerciseMediaCommand` | Command | check_exercise_media.py | `handle()` |

**Functions:** `exercise_media()`, `alternative_reasons()`.

## A11. workouts

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `HeartRateSummary` | Model | Heart rate of one workout | `minutes_in_zone()` |
| `WorkoutTemplate` | Model | Saved workout to start again | `start()` |
| `SetEditForm` | Form | Changes a saved set | `clean()` |
| `HeartRateForm` | Form | Average, maximum or samples | `clean()` |
| `EditSetView` | View | Changes a set | `form_valid()` |
| `SwapExerciseView` | View | Machine is busy | `get()`, `post()` |
| `HeartRateView` | View | Saves the heart rate | `form_valid()` |
| `WorkoutTemplateView` | View | Saves and starts templates | `post()` |

**Functions:** `edit_set()`, `plates_for()`, `warm_up_sets()`, `start_superset()`, `zone_seconds()`, `zone_points()`, `save_heart_rate()`, `weekly_zone_progress()`, `workout_sentence()`.

## A12. classes

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `ClassReview` | Model | Review after attending | `__str__()` |
| `UsualClass` | Model | Same class every week | `pause()` |
| `ClassReviewForm` | Form | Stars, tags, text | `clean_rating()` |
| `ClassScheduleForm` | Form | Weekly entry | `clean()` |
| `SessionMoveForm` | Form | New time, room or trainer | `clean()` |
| `ClassReviewView` | View | Saves the review | `form_valid()` |
| `UsualClassView` | View | Turns the weekly booking on or off | `post()` |
| `TimetableManageView` | View | Week plan for managers | `get_context_data()` |
| `SessionMoveView` | View | Checks and moves a class | `get()`, `form_valid()` |
| `SessionCancelView` | View | Cancels a class with a message | `post()` |
| `StudioEditView` | View | Room with spot editor | `form_valid()` |
| `FacilityManageView` | View | Recovery slots as a pattern | `form_valid()` |

**Functions:** `can_review_class()`, `save_class_review()`, `class_rating()`, `ask_for_reviews()`, `preview_move()`, `move_session()`, `book_usual_classes()`, `last_spot()`.

## A13. billing

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `WebhookEvent` | Model | Message from the payment provider | `mark_processed()` |
| `Refund` | Model | Money back with approval | `approve()`, `reject()`, `complete()` |
| `CreditNote` | Model | Document for a refund | `generate_number()` |
| `Mandate` | Model | Permission for automatic payment | `is_active()`, `halt()`, `cancel()` |
| `GuestPass` | Model | Free visit for a friend | `is_valid()`, `redeem()` |
| `CorporateAccount` | Model | Company with seats | `seats_left()` |
| `CorporateSeat` | Model | One employee | `accept()`, `release()` |
| `EligibilityProof` | Model | Student proof | `approve()`, `is_expired()` |
| `TaxChange` | Model | New GST rate from a date | `apply()` |
| `RefundForm` | Form | Amount and reason | `clean_amount()` |
| `PlanChangeForm` | Form | New plan and date | `clean()` |
| `GuestPassForm` | Form | Name, phone, day | `clean_valid_on()` |
| `CorporateEnquiryForm` | Form | Company, size, city | `clean()` |
| `EligibilityProofForm` | Form | File or college email | `clean()` |
| `PaymentWebhookView` | View | Receives provider messages | `post()` |
| `PaymentStatusView` | View | Asks for the state after paying | `get()` |
| `RefundListView` | View | Refunds for staff | `get_queryset()` |
| `RefundRequestView` | View | Asks for a refund | `form_valid()` |
| `RefundDecisionView` | View | Approves or rejects | `post()` |
| `CreditNoteDownloadView` | View | PDF | `get()` |
| `MandateStartView` | View | Consent page | `form_valid()` |
| `MandateCancelView` | View | Stops automatic payment | `post()` |
| `PlanChangeView` | View | Changes the plan with a calculation | `get_context_data()`, `form_valid()` |
| `GuestPassView` | View | Passes of a member | `get_queryset()`, `post()` |
| `GuestPassClaimView` | View | Page for the guest | `form_valid()` |
| `CorporateView` | View | Public page for companies | `form_valid()` |
| `CorporateAccountView` | View | Seats for the contact person | `get_context_data()`, `post()` |
| `EligibilityProofView` | View | Upload of a proof | `form_valid()` |
| `ReconcilePaymentsCommand` | Command | reconcile_payments.py | `handle()` |

**Functions:** `handle_webhook()`, `reconcile_open_payments()`, `refundable_amount()`, `request_refund()`, `approve_refund()`, `reject_refund()`, `complete_refund()`, `reverse_fulfilment()`, `render_credit_note_pdf()`, `renew_from_mandate()`, `issue_guest_passes()`, `quote_plan_change()`, `change_plan()`, `undo_cancellation()`, `schedule_tax_change()`, `amount_in_words()`.

## A14. attendance

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `KioskDevice` | Model | Tablet at the entrance | `block()`, `check_token()` |
| `KioskPairingCode` | Model | Code for ten minutes | `is_valid()` |
| `QuietAlert` | Model | Message when the gym is quiet | `matches()` |
| `KioskDeviceMixin` | Mixin | Opens the kiosk with the device cookie | `dispatch()` |
| `KioskPairForm` | Form | Eight characters | `clean_code()` |
| `QuietAlertForm` | Form | Days, time, limit | `clean()` |
| `KioskPairView` | View | Connects a tablet | `form_valid()` |
| `KioskDeviceListView` | View | Devices for managers | `get_queryset()`, `post()` |
| `QuietAlertView` | View | Turns the alert on | `form_valid()` |

**Functions:** `make_checkin_token()`, `read_checkin_token()`, `check_in_guest()`, `send_quiet_alerts()`, `expected_visits_today()`, `crowd_sentence()`.

## A15. nutrition

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `FoodPortion` | Model | Katori, piece, cup in grams | `__str__()` |
| `SavedMeal` | Model | Own meal with several foods | `log()` |
| `SavedMealItem` | Model | Food and amount | `__str__()` |
| `RecipeListView` | View | Recipes with filters, public | `get_queryset()` |
| `SavedMealView` | View | Saves and adds meals | `post()` |
| `FoodLogEditView` | View | Changes an amount, with undo | `post()` |

**Functions:** `recipe_nutrition()`, `frequent_foods()`, `log_saved_meal()`, `day_sentence()`.

## A16. progress

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `MeasurementEditView` | View | Corrects or deletes a value | `form_valid()`, `post()` |
| `YearlyRecapView` | View | Recap from December to January | `get_context_data()` |

**Functions:** `build_yearly_recap()`, `chart_sentence()`, `goal_line()`, `quick_habit()`.

## A17. assessments

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `AssessmentCompareView` | View | Two checks next to each other | `get_context_data()` |

**Functions:** `next_check_due()`, `posture_trend()`.

## A18. community

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `ContentReport` | Model | Report of a post or comment | `resolve()` |
| `MemberBlock` | Model | One member blocks another | `__str__()` |
| `ContentReportForm` | Form | Reason and note | `clean()` |
| `ReportContentView` | View | Sends a report | `form_valid()` |
| `BlockMemberView` | View | Blocks and unblocks | `post()` |
| `ModerationView` | View | Reports for managers | `get_queryset()`, `post()` |
| `ChallengeManageView` | View | Challenges of the branch | `get_queryset()`, `form_valid()` |

**Functions:** `report_content()`, `resolve_report()`, `block_member()`, `can_interact()`, `copy_workout_from_post()`.

## A19. store

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `BranchStock` | Model | Stock of a product in a branch | `is_low()` |
| `StockMovement` | Model | Each change of stock | `__str__()` |
| `ProductVariant` | Model | Size or flavour | `__str__()` |
| `ProductImage` | Model | More pictures | `__str__()` |
| `ReturnRequest` | Model | Goods that come back | `approve()` |
| `CashClosing` | Model | Cash count at the end of the day | `difference()` |
| `StockCountForm` | Form | Counted numbers | `clean()` |
| `ReturnRequestForm` | Form | Items and reason | `clean()` |
| `CashClosingForm` | Form | Counted cash | `clean()` |
| `OrderDetailView` | View | One order with steps | `get_queryset()` |
| `StockCountView` | View | Count with a scanner | `form_valid()` |
| `StockTransferView` | View | Moves goods to another branch | `form_valid()` |
| `ReturnRequestView` | View | Asks for a return | `form_valid()` |
| `CashClosingView` | View | Closes the day | `form_valid()` |

**Functions:** `stock_at()`, `change_stock()`, `transfer_stock()`, `low_stock()`, `pickup_ready_time()`.

## A20. blog

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `NewsletterIssue` | Model | One newsletter | `schedule()`, `is_sent()` |
| `NewsletterIssueForm` | Form | Subject, text, group | `clean()` |
| `NewsletterIssueEditView` | View | Writes an issue | `form_valid()` |
| `NewsletterPreviewView` | View | Shows it as an email | `get()` |
| `UnsubscribeView` | View | Stops the newsletter with one click | `get()`, `post()` |
| `ArticleReviewView` | View | Checks a proposal of a trainer | `post()` |

**Functions:** `render_article()`, `table_of_contents()`, `send_issue()`, `unsubscribe()`.

## A21. notifications

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `Delivery` | Model | One outgoing message with its state | `mark_sent()`, `mark_failed()` |
| `MessageTemplate` | Model | Text per channel and language | `render()` |
| `PushSubscription` | Model | One phone or browser | `__str__()` |
| `Campaign` | Model | Automatic message with a trigger | `is_due()` |
| `CampaignSend` | Model | Who got it and what happened | `__str__()` |
| `ChannelPreference` | Model | Subject and channel on or off | `__str__()` |
| `PushChannel` | Channel | Push message | `send()` |
| `ConsoleProvider` | Provider | Writes to the log | `send()` |
| `HttpSmsProvider` | Provider | SMS by web request | `send()` |
| `WhatsAppCloudProvider` | Provider | WhatsApp with templates | `send()` |
| `PushSubscribeView` | View | Saves and removes a phone | `post()` |
| `DeliveryListView` | View | Failed messages for staff | `get_queryset()`, `post()` |
| `CampaignListView` | View | Campaigns with results | `get_queryset()`, `post()` |
| `CampaignEditView` | View | Trigger, text, test message | `form_valid()` |

**Functions:** `queue_message()`, `send_waiting()`, `due_campaign_sends()`, `campaign_result()`, `render_template()`, `send_push()`.

## A22. tools

| Class | Type | Job | Methods |
| --- | --- | --- | --- |
| `PlateCalculatorForm` | Form | Weight and bar | `clean()` |

**Functions:** `calc_plates()`, `calc_warm_up()`, `calc_pace()`.

## A23. Count

| No. | App | Models | Forms | Views | Other | New classes | Methods | Functions | Methods and functions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | core | 7 | 3 | 11 | 2 | 23 | 30 | 9 | 39 |
| 2 | accounts | 4 | 3 | 9 | 0 | 16 | 22 | 6 | 28 |
| 3 | members | 2 | 2 | 4 | 0 | 8 | 10 | 6 | 16 |
| 4 | trainers | 1 | 1 | 4 | 0 | 6 | 7 | 2 | 9 |
| 5 | programs | 0 | 0 | 1 | 0 | 1 | 1 | 3 | 4 |
| 6 | enquiries | 0 | 0 | 1 | 0 | 1 | 1 | 3 | 4 |
| 7 | tours | 0 | 0 | 1 | 0 | 1 | 1 | 1 | 2 |
| 8 | training | 2 | 0 | 2 | 0 | 4 | 5 | 2 | 7 |
| 9 | administration | 2 | 0 | 5 | 5 | 12 | 17 | 7 | 24 |
| 10 | exercises | 2 | 0 | 2 | 1 | 5 | 5 | 2 | 7 |
| 11 | workouts | 2 | 2 | 4 | 0 | 8 | 9 | 9 | 18 |
| 12 | classes | 2 | 3 | 7 | 0 | 12 | 13 | 8 | 21 |
| 13 | billing | 9 | 5 | 14 | 1 | 29 | 39 | 16 | 55 |
| 14 | attendance | 3 | 2 | 3 | 1 | 9 | 11 | 6 | 17 |
| 15 | nutrition | 3 | 0 | 3 | 0 | 6 | 6 | 4 | 10 |
| 16 | progress | 0 | 0 | 2 | 0 | 2 | 3 | 4 | 7 |
| 17 | assessments | 0 | 0 | 1 | 0 | 1 | 1 | 2 | 3 |
| 18 | community | 2 | 1 | 4 | 0 | 7 | 9 | 5 | 14 |
| 19 | store | 6 | 3 | 5 | 0 | 14 | 14 | 5 | 19 |
| 20 | blog | 1 | 1 | 4 | 0 | 6 | 8 | 4 | 12 |
| 21 | notifications | 6 | 0 | 4 | 4 | 14 | 17 | 6 | 23 |
| 22 | tools | 0 | 1 | 0 | 0 | 1 | 1 | 3 | 4 |
| | **Total** | **54** | **27** | **91** | **14** | **186** | **230** | **113** | **343** |

These numbers were counted by a script from the tables above. In the code, the class of a management command is always called `Command`. The names in the tables only show which file is meant.

---

# Appendix B. New addresses

Existing addresses do not change. New ones follow the same pattern. Names are `app:name`.

| Address | Name | Who |
| --- | --- | --- |
| `/search/` | `core:search` | All |
| `/gyms/<city>/` | `core:city` | All |
| `/legal/<kind>/` | `core:legal` | All |
| `/careers/<slug>/`, `/careers/<slug>/apply/` | `core:career_detail`, `core:career_apply` | All |
| `/franchise/` | `core:franchise` | All |
| `/companies/` | `billing:corporate` | All |
| `/start/`, `/start/result/<public_id>/` | `members:finder`, `members:finder_result` | All |
| `/health/full/` | `core:health_full` | With key |
| `/accounts/two-step/setup/`, `/verify/`, `/codes/` | `accounts:two_factor_...` | Staff, trainers |
| `/accounts/login/code/` | `accounts:login_code` | All |
| `/accounts/logout/all/` | `accounts:logout_all` | Logged in |
| `/accounts/invite/<token>/` | `accounts:accept_invite` | With link |
| `/members/code/` | `members:checkin_code` | Members |
| `/members/calendar/<token>.ics` | `members:calendar_feed` | With link |
| `/billing/webhook/<gateway>/` | `billing:webhook` | Provider |
| `/billing/payment/<pk>/status/` | `billing:payment_status` | Owner, staff |
| `/billing/membership/change/` | `billing:change_plan` | Members |
| `/billing/membership/autopay/`, `/autopay/stop/` | `billing:mandate_start`, `billing:mandate_cancel` | Members |
| `/billing/guest-passes/`, `/guest/<code>/` | `billing:guest_passes`, `billing:guest_claim` | Members, guests |
| `/billing/refunds/`, `/billing/refunds/<pk>/decide/` | `billing:refunds`, `billing:refund_decide` | Staff |
| `/attendance/kiosk/pair/`, `/attendance/kiosk/devices/` | `attendance:kiosk_pair`, `attendance:kiosk_devices` | Tablet, managers |
| `/attendance/quiet-alert/` | `attendance:quiet_alert` | Members |
| `/classes/<pk>/review/`, `/classes/usual/<schedule>/` | `classes:review`, `classes:usual` | Members |
| `/classes/manage/`, `/classes/manage/<pk>/move/` | `classes:manage`, `classes:move` | Managers |
| `/workouts/sets/<pk>/edit/`, `/workouts/<pk>/swap/`, `/workouts/<pk>/heart-rate/` | `workouts:edit_set`, `workouts:swap`, `workouts:heart_rate` | Owner |
| `/nutrition/recipes/`, `/nutrition/meals/` | `nutrition:recipes`, `nutrition:saved_meals` | All, members |
| `/progress/measurements/<pk>/edit/`, `/progress/year/<year>/` | `progress:measurement_edit`, `progress:yearly_recap` | Owner |
| `/community/report/`, `/community/block/<pk>/`, `/community/moderation/` | `community:report`, `community:block`, `community:moderation` | Members, managers |
| `/store/orders/<number>/`, `/store/stock/`, `/store/closing/` | `store:order_detail`, `store:stock`, `store:closing` | Owner, staff |
| `/blog/newsletter/issues/`, `/blog/unsubscribe/<token>/` | `blog:issues`, `blog:unsubscribe` | Admins, with link |
| `/notifications/push/`, `/notifications/deliveries/`, `/notifications/campaigns/` | `notifications:push`, `notifications:deliveries`, `notifications:campaigns` | Members, staff |
| `/staff/payments/`, `/staff/reports/funnel/`, `/staff/reports/cohorts/`, `/staff/people/`, `/staff/styleguide/` | `administration:...`, `accounts:staff`, `core:styleguide` | Managers, admins |

Watch the order in `urls.py`: fixed words such as `/classes/manage/` or `/nutrition/recipes/` stand before patterns with a slug or a number. Trainers use `/trainers/<slug>/`, so a trainer may never get a slug that is also a fixed word. Write a test for this.

---

# Appendix C. Rights for the new functions

"Branch" means only objects of the own branch. "Own" means only own objects. An empty right means a 404 for foreign objects and a 403 for closed pages.

| Function | Visitor | Member | Trainer | Front desk | Manager | Admin |
| --- | --- | --- | --- | --- | --- | --- |
| Plan finder, search, legal pages | Yes | Yes | Yes | Yes | Yes | Yes |
| Recipes, meal plans, challenges, badges list | Read | Yes | Read | Read | Read | Yes |
| Autopay, change of plan, guest passes | No | Own | No | Help with consent | Branch | All |
| Ask for a refund | No | Own | No | Branch | Branch | All |
| Approve a refund | No | No | No | No | Branch, up to the limit, not own request | All, not own request |
| Kiosk devices | No | No | No | No | Branch | All |
| Class review: write, answer | No | Own, after attending | Answer own classes | No | Answer branch | All |
| Move or cancel a class | No | No | Propose own | No | Branch | All |
| Staff invitations | No | No | No | No | Front desk and trainers of the branch | All roles |
| Health answers | No | Own | Active clients, only flags that matter for training | Flag only | Branch, with log | All, with log |
| Progress photos | No | Own | Active clients | Never | Never | Never |
| Heart rate | No | Own | Active clients | No | No | No |
| Reports of posts | No | Send | Send | No | Branch | All |
| Stock, transfer, day closing | No | No | No | Count and closing | Branch | All |
| Payments list, coupons, tax | No | Own | Own earnings | Today's sales of the branch | Branch | All |
| Newsletter and campaigns | No | No | No | No | Branch, draft | All |
| Job applications | Send | Send | No | No | Branch | All |
| Audit log | No | No | No | No | Branch | All |

---

# Appendix D. Test list

Write these as automatic tests unless "by hand" stands there. Add the number of the finding in the name of the test, for example `test_b1_visitors_behind_proxy_are_counted_separately`.

## D1. Money

1. A payment is fulfilled once when webhook and callback arrive at the same time.
2. A webhook with a wrong signature changes nothing.
3. An amount that differs by one paisa is not fulfilled and creates a task.
4. A payment for an order that was closed in the meantime becomes a refund request.
5. The sum of refunds cannot be larger than the payment, also with two requests at once.
6. A manager cannot approve more than the limit and nobody approves an own request.
7. Refund of a class pack with 3 of 8 credits used gives back the right value.
8. A credit note has its own number, and no number is missing after an error.
9. Numbers start again on 1 April, and at 11.59 pm on 31 March the old year is used, in Indian time.
10. A tax change changes new orders only.
11. Change of plan in the middle of the month, on the last day and on 29 February.
12. An autopay charge that fails three times ends the access after the days of grace, not before.
13. Every price on the site is equal to the price at the provider and on the invoice.

## D2. Access

1. For each new address and each of the six roles: allowed, 403, 404 or login.
2. The kiosk cookie opens only the kiosk.
3. A blocked kiosk stops at the next request.
4. A two-step code works once. A code of the last step is accepted, an older one is not.
5. A manager cannot give himself or others a higher role.
6. An invitation works once and ends after 7 days.
7. The `next` address never leads to another site.
8. Hidden and blocked posts are missing in feed, comments, search, export and share pictures.
9. A trainer loses access to data on the day the work with the client ends.

## D3. Classes and gym

1. Two people take the last place at the same moment. One gets it, the other is on the waitlist.
2. Moving a class finds conflicts with the studio, the trainer and personal training.
3. The usual class is booked by the normal rules, also when the plan has ended.
4. A guest pass is valid on one day, for one person, once.
5. A QR code is refused after 90 seconds, and works without a connection on the phone before.
6. The quiet alert is sent once a day at most, and not in quiet hours.
7. Special opening hours are shown in the list, on the branch page and in the structured data.

## D4. Training and health

1. A program with an active knee injury contains no exercise that loads the knee, also after "Machine is busy".
2. A corrected set changes the record back when the record was wrong.
3. Sets from flight mode arrive once, in the right order, also after a change and a removal.
4. Plates for 72.5 kg with a 20 kg bar are 25 and 1.25 on each side. If these plates do not exist, the nearest possible weight is offered.
5. Zone points for a given list of values are equal to the calculation by hand.
6. No page offers a calorie target under the safe floor.
7. The posture page sends no picture without the choice of the member. Check the network requests.

## D5. Look and language

1. No element is wider than the screen at 320, 360, 390, 768, 1024, 1440 and 1920 pixels.
2. No contrast finding in both themes on all pages.
3. No old colour in the files.
4. All public and member pages in Hindi contain no text from the English list.
5. A price never shows paise on public pages.
6. Units keep small letters.
7. By hand: the site in a private window, with blocked `localStorage`, without JavaScript (reading, enquiry and login must work), and printed.
8. By hand: one real iPhone and one cheap Android phone, outdoors with a weak connection, with wet fingers and with one hand.

## D6. Messages

1. A failed email is tried again and then appears on the dashboard.
2. Nobody gets the same reminder twice, also when the command runs twice at once.
3. Offers go only to people who agreed, and one click ends them.
4. WhatsApp messages use only active templates.
5. No message leaves during quiet hours, except payment and safety.

---

# Appendix E. Start now

Assistant: when you have read this file, answer with these five points and nothing else, then begin Phase 0.

1. One sentence that says what GainzFit is and what this work will reach.
2. The three findings that you consider the most dangerous.
3. What you will not touch.
4. Anything in this file that contradicts the code you see.
5. The plan for Phase 0 in at most ten lines.
