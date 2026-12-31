# GainzFit

**Train hard. Track every rep. Run the whole gym from one website.**

GainzFit is a complete gym platform: a member picks a plan, books a class, logs a workout, sees which muscles worked and
counts the day's food, all in one place.
Trainers coach their clients, the front desk checks people in with a QR code, and managers see sales and new leads live.
Tap a muscle on the body map and you get the exercises that train it. Report an injury and your program changes with it.
It works on phones and computers, in dark and light mode, and it keeps your workout even when the internet is gone.

**Live website: <https://gainzfit.vercel.app>** (a demo: payments take no real money)

![GainzFit home page](docs/screenshots/home.webp)

## The project in numbers

| What | How many |
| --- | --- |
| Django apps | **25** |
| Database tables | **142**, all of them in the admin panel |
| Page addresses (URLs) | **236**, without the admin panel |
| HTML templates | **350** |
| Kinds of login | **5**: member, trainer, front desk, branch manager, admin |
| Exercises | **178**, with **57** muscles in **17** groups and **12** kinds of equipment |
| Foods with calories | **97**, mostly Indian |
| Calculators | **7** |
| Badges to earn | **11** |
| Kinds of email | **16** |
| Automatic tests | **1,184**, and **34** more in a real browser |
| Sample content | 6 branches, 6 trainers, 6 membership plans |

## Contents

[Tour with pictures](#tour-with-pictures) · [All 25 apps](#all-25-apps) · [How it works](#how-it-works) ·
[Admin panel](#admin-panel) · [Built with](#built-with) · [Run it](#run-it) · [Test it](#test-it) ·
[Continue with Google](#continue-with-google) · [Email](#email) · [Deploy on Vercel](#deploy-on-vercel) ·
[Not finished](#not-finished) · [Layout](#layout)

## Tour with pictures

All people, sales and phone numbers in the pictures are invented sample data.

---

### Training

#### Body map

![Body map with the chest switched on and the exercises for it](docs/screenshots/body-map.webp)

**Tap a muscle and see the exercises that train it.** The map shows the front and the back of the body. "Outer muscles" and
"Deep muscles" switch between two layers, and the buttons above the list pick one part, such as the upper chest. The same
map is used in the exercise library, in the workout history and when a member reports where it hurts.

Code: `apps/exercises`, shapes in `static/img/muscles/map.svg`

#### Exercise library

![Back squat page with steps and its muscles in orange](docs/screenshots/exercise.webp)

**Every exercise has its own page:** how to do it step by step, tips, common mistakes and its muscles on the map. The bright
colour is the main muscle, the darker one helps. The library has a search and filters for muscle, equipment and level.

Code: `apps/exercises`

#### Training programs

![Program finder with filters and program cards](docs/screenshots/programs.webp)

**A plan for every goal.** Filter by goal, level, days a week, length and equipment, or let the generator build a program. When
a member has an injury, exercises for that part of the body are swapped for safer ones. A program can be saved as a PDF.

Code: `apps/programs`

#### Workout history and muscle heat map

![Calendar with trained days and a body with the trained muscles](docs/screenshots/history.webp)

**See what you trained.** Green days in the calendar are finished workouts. The body on the right gets a stronger colour the
more sets a muscle had in the last 7 days, so a forgotten muscle is easy to find. Each workout shows its time, its sets and
the kilos lifted.

Code: `apps/workouts`

#### Strength level

![Strength level for bench press, squat and deadlift](docs/screenshots/strength.webp)

**How strong am I?** The best lifts are compared with body weight, from Beginner to Elite, and the page shows the next weight to
reach. The numbers are approximate guides, not a test.

Code: `apps/progress`

#### On the phone

| Dashboard | Workout logger | Check-in code | Payment |
| --- | --- | --- | --- |
| <img src="docs/screenshots/phone-dashboard.webp" width="200" alt="Member dashboard with today's workout"> | <img src="docs/screenshots/phone-logger.webp" width="200" alt="Logging a set, with the rest timer running"> | <img src="docs/screenshots/phone-code.webp" width="200" alt="QR code for the entrance"> | <img src="docs/screenshots/phone-pay.webp" width="200" alt="Payment window in test mode"> |

- **Dashboard:** today's workout, the membership and the next class. Exercises are already swapped when there is an injury.
- **Workout logger:** enter weight and reps, press "Save set", and the rest timer starts by itself. It works without internet
  and sends the sets later.
- **Check-in code:** the member shows this QR code at the entrance. It changes every 30 seconds, so a screenshot is useless.
- **Payment:** a practice window that looks like Razorpay, with UPI, cards, EMI, netbanking and wallets. It takes no money.

---

### Classes, plans and trainers

#### Class timetable

![Weekly timetable with coloured classes and free spots](docs/screenshots/timetable.webp)

**The whole week in one view.** Filter by branch, class, trainer or time of day, then book a spot. When a class is full, a
member can join the waitlist and gets the spot when somebody cancels. Late cancelling costs the credit or counts as a strike.

Code: `apps/classes`

#### Membership plans

![Three yearly plans with prices](docs/screenshots/plans.webp)

**Clear prices with GST.** Monthly or yearly, with a table that compares the plans. Members can use a coupon, invite a friend,
and freeze, transfer or cancel the membership online. Every payment gives a PDF invoice by email.

Code: `apps/billing`

#### Trainers

![Trainer cards with speciality and price](docs/screenshots/trainers.webp)

**Find a coach** by speciality, branch, language, price and rating. Each trainer has a page with free hours, packages and
reviews. The photos are examples, not real trainers.

Code: `apps/trainers`, `apps/training`

---

### Food, health and progress

#### Food diary

![Food diary with four rings and the water counter](docs/screenshots/diary.webp)

**What did I eat today?** The rings show calories, protein, carbs and fat against the member's own targets. Water is one tap.
There are also meal plans, recipes and an assistant that answers simple food questions from fixed rules.

Code: `apps/nutrition`

#### Progress charts

![Weight chart over 90 days](docs/screenshots/progress.webp)

**Small steps become a line.** Weight, body measurements, private photos, daily habits and a monthly recap. Steps, sleep and
weight from a watch can be imported as a file.

Code: `apps/progress`

#### Posture check

![Posture result with four angles](docs/screenshots/posture.webp)

**The camera measures four angles:** head, shoulders, hips and knees. The video stays on the device, only the angles are saved.
The result gives exercises to do. It is a training aid, not a medical test.

Code: `apps/assessments`, which also has fitness tests, the injury map and rehab plans

#### Calculators

![Seven calculators](docs/screenshots/tools.webp)

**Free for everybody:** daily calories, macros, BMI, body fat, one-rep max, heart-rate zones and water. Members can save their
results.

Code: `apps/tools`

---

### Community and shop

#### Community feed

![Posts of members with high-fives](docs/screenshots/feed.webp)

**Training is easier together.** Members share workouts and wins, give a high-five and comment. There are also challenges, a
leaderboard and a gym buddy finder.

Code: `apps/community`

#### Badges

![Eight earned badges](docs/screenshots/badges.webp)

**Badges arrive by themselves** for real training: the first workout, a streak of 7 days, 100 tonnes lifted. The page also
shows what is still to earn.

Code: `apps/community`

#### Shop

![Shop with products and prices](docs/screenshots/store.webp)

**Supplements, clothing and accessories,** delivered or picked up at a branch. The shop also has café pre-orders and gift
cards, and it knows when something is nearly sold out.

Code: `apps/store`

---

### For the team

#### Trainer's day

![Dashboard of a trainer](docs/screenshots/trainer.webp)

**Everything a trainer needs in the morning:** clients, requests to answer, sessions, classes, unread messages and what was earned
this month.

Code: `apps/trainers`, `apps/training`

#### Staff dashboard

![Staff dashboard with key figures and check-ins](docs/screenshots/staff.webp)

**The branch at a glance:** active members, check-ins and sales today, new leads, members who may leave and broken equipment.
Reports for sales, attendance and payroll can be saved as CSV.

Code: `apps/administration`

#### Lead pipeline

![Leads sorted by step](docs/screenshots/leads.webp)

**No interested visitor is forgotten.** Each enquiry is a card that moves from New to Converted. Drag it to the next step. The
card shows the phone number, who takes care of it and when to call.

Code: `apps/enquiries`

#### Admin panel

![Admin panel with sales figures and charts](docs/screenshots/admin-panel.webp)

**The control room for the owner:** sales, what was sold, active members and all 142 tables. By default it counts real sales only.
In this picture the sample data is switched on, and the yellow line says so. More under [Admin panel](#admin-panel).

Code: `apps/custom_admin`

---

### Login

#### Log in

![Login page with the Google button](docs/screenshots/login.webp)

**Three ways in:** Google, a password, or a code by email. Admins and managers also need a code from an authenticator app.

Code: `apps/accounts`, `apps/google_login`

## All 25 apps

Each app is one folder in `apps/` with its own tables, pages, rules and tests.

| App | What it does | Tables |
| --- | --- | --- |
| `core` | Home page, facilities, branches with map, contact, legal pages, site settings | 11 |
| `accounts` | Sign-up, login by password or email code, two-step login, roles, invitations | 7 |
| `google_login` | "Continue with Google" | 1 |
| `members` | Dashboard, profile, goals, health answers, check-in code, data export, account deletion | 5 |
| `trainers` | Trainer list and pages, reviews, weekly hours, trainer's dashboard | 5 |
| `training` | Personal training packages, sessions, clients, messages, weekly check-ins | 7 |
| `programs` | Program finder, generator and builder, workout of the day | 8 |
| `exercises` | Exercise library and body map | 4 |
| `workouts` | Workout logger, history, personal records, muscle heat map | 4 |
| `classes` | Timetable, bookings, waitlist, videos, sauna and recovery slots | 9 |
| `billing` | Plans, checkout, coupons, invoices, refunds, freeze, transfer, cancel | 13 |
| `razorpay_demo` | Practice payment window that takes no money | 3 |
| `attendance` | Check-in by QR, PIN or by hand, entrance tablet, crowd meter | 5 |
| `nutrition` | Food diary, meal plans, recipes, targets, food assistant | 7 |
| `progress` | Measurements, photos, habits, strength level, monthly recap, import | 5 |
| `assessments` | Fitness tests, posture check, injuries, rehab plans | 6 |
| `community` | Feed, challenges, leaderboard, badges, streaks, gym buddies | 9 |
| `store` | Shop, cart, café, gift cards, point of sale at the counter | 7 |
| `enquiries` | Enquiries, free trials, lead pipeline | 3 |
| `tours` | Gym tour booking and virtual tour | 4 |
| `blog` | Articles and newsletter | 5 |
| `notifications` | Messages in the app and by email, sent again when it fails | 4 |
| `tools` | Seven fitness calculators | 1 |
| `administration` | Staff dashboard, reports, payroll, roster, equipment, audit log | 7 |
| `custom_admin` | The admin panel at `/admin/` | 2 |

## How it works

```mermaid
flowchart LR
    A[Visitor] --> B[Free trial, tour or enquiry]
    A --> C[Sign up]
    B --> C
    C --> D[Choose a plan and pay]
    D --> E[Invoice by email]
    D --> F[Check in with QR]
    F --> G[Classes, workouts, coaching]
    G --> H[Progress, badges, food diary]
    D --> I[(Database)]
    F --> I
    G --> I
    I --> J[Staff dashboard and admin panel]
```

A page works like this: the browser asks for an address (`urls.py`), the view (`views.py`) checks who is asking, the rules
in `services.py` do the work, the tables (`models.py`) keep the data, and a template turns it into the page.

**Safety:** two-step login for admins and managers, limits on wrong passwords, private photos only for the member and their
trainer, an audit log of what staff change, and no secret keys in Git.

## Admin panel

<http://127.0.0.1:8000/admin/> is the panel for administrators. The app is `apps/custom_admin`, shown as "custom-admin"
(Python does not allow a hyphen in the name of a folder). It is built on Django's admin, with the design of the free
Rhombus template (MIT licence).

- **Overview:** sales, average per day, leads, active members, what was sold, sales by month, revenue, top trainers,
  tasks, latest sales, latest changes and products that run low. Each card can be taken away and put back.
- **Sales:** every payment with filters for dates, branch, kind and way to pay, refunds, GST, what was sold, and a CSV
  file of the chosen rows.
- **All 142 tables** of the website in one menu: look, search, filter, add, change, delete, see who changed what, and
  export chosen rows as CSV.
- **Reports:** attendance, retention and payroll. **Search:** people, sales, products and pages from every page.
- **Real figures only:** the panel leaves out the sales of sample accounts (`seed_demo` gives them addresses at
  `@example.com`) and payments of the test services (`razorpay_demo` and `dummy`), and says so. The button "Show sample data"
  counts them, for trying things out. Cash at the counter is always real.
- Only administrators get in, with the same login limits, two-step login and 30-minute rule as the website. Other staff
  use the staff area.
- To make an administrator: `python manage.py createsuperuser`.
- To change colours or styles: [apps/custom_admin/design/README.md](apps/custom_admin/design/README.md).

## Built with

| Part | Tool |
| --- | --- |
| Language and framework | Python 3.11 or newer, Django 5.2 (templates, forms, views and ORM, no separate REST API) |
| Pages | Bootstrap 5.3, HTMX 2, Chart.js for charts, Leaflet for the map |
| Admin panel | Hummingbird UI and Tailwind CSS 4, already built, so Node is not needed |
| Database | SQLite on your computer, Postgres (Neon) on Vercel |
| Documents | ReportLab for PDF invoices, qrcode for QR codes, Pillow for photos |
| Login | Google, email codes, authenticator app (pyotp) |
| Hosting | Vercel, a new version goes live with every push to `main` |

## Run it

```powershell
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS/Linux: cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Paste the printed key into `.env` after `SECRET_KEY=`, then:

```powershell
python manage.py migrate
python manage.py seed_demo       # optional: sample data and a login for every role
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. `seed_demo` prints the demo logins and their password. To start without sample data, run
`python manage.py load_exercises` (muscles and exercises) and `python manage.py createsuperuser`, and add branches and
plans at <http://127.0.0.1:8000/admin/>.

To take the sample people, sales and activity out again, run `python manage.py clear_demo` (make a copy of `db.sqlite3`
first). Branches, plans, timetable, trainers, exercises, articles and shop stay. To try the panel with members in every
branch, run `python manage.py test_members add --logins ..\logins.csv`: ten a branch with different memberships, their
passwords in that file only. `python manage.py test_members remove` takes them out; do that before the site goes online.

After you pull a newer version, run `python manage.py migrate` and `python manage.py load_exercises`. The second one adds
new muscles and exercises and leaves your own texts as they are.

On your own computer no money is taken and emails are printed in the terminal.

## Test it

```powershell
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

There are 1,184 tests. Every function in the apps is run by at least one of them.

Thirty-four more tests use the site in a real browser: the dummy payment window, the login with Google and the ten main tasks (find a gym, free day, join and pay, log in,
book, cancel, log a set, add food, report an injury, write to the trainer) on a phone and on a desktop. They need
Playwright and are skipped without it:

```powershell
pip install -r requirements-dev.txt
playwright install chromium
python manage.py test browser_tests
```

## Share the project

Never zip the folder itself: it holds `.env` (your secret keys), the database and private photos. This makes a clean
zip with only the files that are in Git:

```powershell
git archive -o ../gainzfit.zip HEAD
```

## Scheduled jobs

Run these with Windows Task Scheduler, cron or your host's scheduler.

| Command | How often | What it does |
| --- | --- | --- |
| `python manage.py send_due_reminders` | every 5 minutes | Sends class, tour and membership reminders and messages that had to wait, and starts planned GST rates |
| `python manage.py reconcile_payments` | every 30 minutes | Finds payments whose confirmation got lost, and delivers what was paid |
| `python manage.py auto_checkout` | every 15 minutes | Closes forgotten visits and records how busy each branch is |
| `python manage.py generate_class_sessions` | daily | Adds coming classes to the timetable and marks no-shows |
| `python manage.py expire_subscriptions` | daily | Ends memberships, finishes freezes and prepares renewals |

## Try a payment without money

Your own computer uses a dummy of Razorpay: choose a plan at <http://127.0.0.1:8000/billing/> and press "Pay". The window
has UPI, cards, EMI, netbanking, wallets and pay later. It says "Test Mode", takes no money and accepts only test cards.
All its code is in `apps/razorpay_demo`, explained in [its README](apps/razorpay_demo/README.md). For the real
Razorpay, set `PAYMENT_GATEWAY=razorpay` and the keys in `.env`. No other code changes.

## Continue with Google

The button is on the login and sign-up pages as soon as both keys are set. All its code is in `apps/google_login`.

1. At <https://console.developers.google.com/auth/clients>, create a client of the type "Web application".
2. Under "Authorized redirect URIs", add `http://127.0.0.1:8000/google/callback/` for your own computer and
   `https://your-domain/google/callback/` for the live site. The address must match exactly, with the last `/`.
3. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`, and on Vercel under Settings, Environment Variables. The
   secret is like a password: never in Git.

The table `GoogleAccount` stores which Google account opens which account here. New members still give their phone number
and birthday and agree to the terms. Managers and admins still need their second step.

## Email

Without the `EMAIL_...` lines in `.env`, emails are only printed in the window of the server. `.env.example` shows the lines
for Gmail. All emails are in `templates/emails` and share the design of `base.html`. To test the connection:
`python manage.py sendtestemail you@example.org`.

People get these by themselves: confirm your address, welcome, login code, new password, thank you with the PDF invoice after a
payment, thank you for a message or an enquiry, trial pass, gym tour, gift card, reminders and warnings about the account.
Sample and test addresses (`example.com`, `.test`, `.local`, `.vercel.app`) never get real email.

## Before going live

For Vercel, see [Deploy on Vercel](#deploy-on-vercel). For other hosts:

1. Choose a host with a permanent disk, because the database is one SQLite file. PythonAnywhere is a simple fit.
2. In `.env`, set `DEBUG=False`, a new `SECRET_KEY`, your domain in `ALLOWED_HOSTS`, `SITE_URL` and
   `CSRF_TRUSTED_ORIGINS`, `TRUSTED_PROXY_COUNT` (1 on most hosts) and your email server. `.env.example` lists every
   setting. When one is missing, the site does not start and says which.
3. Set `PAYMENT_GATEWAY=razorpay` and add your keys. In the Razorpay dashboard, add the webhook
   `https://your-domain/billing/webhook/razorpay/` with the events `payment.captured`, `payment.failed`, `order.paid`,
   `refund.processed`, `refund.failed` and `payment.dispute.*`, and put its secret in `RAZORPAY_WEBHOOK_SECRET`. The
   site refuses to start live with the test gateway, because that one accepts every payment.
4. Run `python manage.py migrate` and `python manage.py collectstatic` after each update. The site serves `/static/`
   itself, compressed. Let the host serve `/media/` from `media/`. **Never** serve `private_media/`: it holds progress photos and invoices.
5. Log in as the first admin. The site asks you to connect an authenticator app and shows ten recovery codes. Then
   invite your colleagues under "People". If you lose the phone and the codes, run
   `python manage.py reset_two_step you@example.com`.
6. Fill in the company, the contact for complaints and the delivery time in the site settings, and let a lawyer check
   the drafts under `/admin/core/legaldocument/`. Until somebody ticks "checked by a lawyer", each page says "Draft".
7. Set up the scheduled jobs, and back up the database, `media/` and `private_media/` every day.

## Deploy on Vercel

Vercel has no permanent disk, so there the site uses Postgres and keeps uploads in a table of that database. Private
files keep the same rules about who may see them. A photo or document can have 4 MB.

1. Import this repository in Vercel, then create a Neon database under **Storage** and connect it. It sets `DATABASE_URL`.
2. Add these environment variables:

| Name | Value |
| --- | --- |
| `SECRET_KEY` | a new key |
| `ALLOWED_HOSTS` | your address, for example `gainzfit.vercel.app` |
| `SITE_URL`, `CSRF_TRUSTED_ORIGINS` | the same with `https://` in front |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | optional, for [Continue with Google](#continue-with-google) |
| `CRON_SECRET` | a random text; opens the daily jobs for Vercel |
| `FIRST_ADMIN_EMAIL`, `FIRST_ADMIN_PASSWORD` | the first admin, only needed for the first deployment |
| `STARTER_CONTENT` | `True` for sample branches, plans, timetable, trainers, articles and shop, without sample people |
| `ALLOW_DUMMY_PAYMENTS` | `True` for a demo that takes no money, or the `RAZORPAY_...` settings instead |
| `EMAIL_...`, `DEFAULT_FROM_EMAIL` | your email server; without it nobody gets login codes or confirmations |

Each deployment runs `python manage.py prepare_host`, which updates the tables. Vercel starts the scheduled jobs once a
day at 2 am (`/cron/daily/`). On its free plan it cannot do that more often, so reminders go out once a day.

### Add an admin to the live site

Set `ADD_ADMIN_EMAIL` and `ADD_ADMIN_PASSWORD` on Vercel and deploy. An existing member with this email becomes an admin.
Then remove both. The first login asks for an authenticator app.

### Delete all members of the live site

`python manage.py clear_members --before 2026-12-30T18:00+05:30` only counts. With `--yes` it deletes every member who
joined before that moment, with their sales and activity. The team, the trainers and the gym stay. On Vercel, set
`CLEAR_MEMBERS_BEFORE` and deploy to count, add `CLEAR_MEMBERS_SURE` = `yes` and deploy to delete, then remove both.

## Pictures

The photos are free stock photos, not photos of a real GainzFit gym: the people are not members or trainers. Names and
licences are on the page `/photo-credits/` and in [docs/IMAGE_CREDITS.md](docs/IMAGE_CREDITS.md). Five shop goods are
still drawings. Upload your own photo for a branch, class, program, product, recipe, article or challenge at `/admin/`,
and the cards show it instead.

The moving background on the home page and the dashboards is explained in
[docs/BACKGROUND_VIDEO.md](docs/BACKGROUND_VIDEO.md).

## The complete guide

[docs/GainzFit-complete-guide.docx](docs/GainzFit-complete-guide.docx) explains the whole project for beginners: how it
was built, every app with its code, the background video, all libraries, and how to change and manage the code. It is a
Word file. On GitHub, open it and press the download button.

## Not finished

- **Payments:** the Razorpay code follows its checkout documentation but has not been run with a real account.
- **SMS and WhatsApp:** messages are written to the log until a provider is added in `apps/notifications/channels.py`.
- **AI meal photos and AI nutrition answers:** switched off until a service is connected. The nutrition assistant
  answers from fixed rules.
- **Hindi:** covers the menu, home page and footer. Other pages are in English.
- **Posture check:** the front view was tried on one still photo of a person; the side view only on calculated angles.
  It is a training aid, not a medical test.
- **Barcode scanning:** the 97 sample foods have no barcodes yet. Staff can add them in the admin.
- **Not tried on a real phone:** camera scanning, vibration, voice coach and sharing.
- **Content:** the gym must supply its own photos, videos, member stories and prices. All pages under `/legal/` are
  drafts that a lawyer must check.

## Layout

- `GainzFit/`: settings and project URLs
- `apps/`: 25 apps, one per feature, each with its own models, views, services and tests
- `templates/`, `static/`, `locale/`: pages, front-end files and the Hindi translation
- `media/`, `private_media/`: public and private uploads (ignored by Git)
- `browser_tests/`: the ten main tasks in a real browser
- `docs/`: `screenshots/`, the log of the upgrade, measurements and open questions
