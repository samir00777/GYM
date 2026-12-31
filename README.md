# GainzFit

All-in-one gym management platform built with Django: memberships, classes, coaching, workouts and nutrition.

One website for members, trainers, front desk, branch managers and admins. It works on phones and computers, in dark
and light mode.

![GainzFit home page](docs/home-desktop.png)

| Member dashboard | Workout logger | Home on a phone |
| --- | --- | --- |
| <img src="docs/member-dashboard-mobile.png" width="240" alt="Member dashboard with today's workout"> | <img src="docs/workout-logger-mobile.png" width="240" alt="Logging a set with last time's weights shown"> | <img src="docs/home-mobile.png" width="240" alt="Home page on a phone"> |

| Class timetable | Staff dashboard |
| --- | --- |
| ![Weekly class timetable](docs/timetable.png) | ![Staff dashboard with key figures](docs/staff-dashboard.png) |
| **Progress charts** | **Lead pipeline** |
| ![Weight chart over 90 days](docs/progress.png) | ![Leads sorted by step](docs/leads.png) |

## The complete guide

[docs/GainzFit-complete-guide.docx](docs/GainzFit-complete-guide.docx) explains the whole project for beginners: how it
was built, every app with its code, the background video, all libraries, and how to change and manage the code. It is a
Word file. On GitHub, open it and press the download button.

## What it does

| For | Features | Apps |
| --- | --- | --- |
| Visitors | Facilities, coaching services, branch finder with map and crowd meter, plans, timetable, trainers, enquiries, free trials, tour booking, blog, calculators | core, trainers, enquiries, tours, blog, tools |
| Members | Login by password or email code, dashboard, goals, QR code that changes every 30 seconds and works offline, data export and account deletion | accounts, members |
| Membership | Checkout, coupons, GST invoices as PDF, freeze, transfer, cancel, referrals | billing |
| Training | Program finder, generator and builder, exercise library with body map, workout logger that works offline, personal records, workout of the day | programs, exercises, workouts |
| Classes | Spot booking, waitlist, class credits, sauna and recovery booking, videos | classes |
| Progress | Measurements, private photos, habits, strength level, wearable import, monthly recap | progress |
| Food and health | Food diary with Indian foods, meal plans, recipes, injury map, rehab plans, posture check | nutrition, assessments |
| Community | Feed, challenges, leaderboard, badges, streaks, gym buddies | community |
| Shop | Products, cart, café pre-orders, gift cards | store |
| Trainers | Clients, sessions, messages, weekly check-ins, class rosters, earnings | trainers, training |
| Staff | QR, PIN and manual check-in, tablets at the entrance without a login, lead pipeline, point of sale, reports with CSV export, payroll, roster, equipment, audit log, invitations and two-step login | attendance, enquiries, store, administration |
| Everyone | Reminders in the app and by email, installable app | notifications |

## Admin panel

<http://127.0.0.1:8000/admin/> is the panel for administrators. The app is `apps/custom_admin`, shown as "custom-admin"
(Python does not allow a hyphen in the name of a folder). It is built on Django's admin, with the design of the free
Rhombus template (MIT licence).

- **Overview:** sales, average per day, leads, active members, what was sold, sales by month, revenue, top trainers,
  tasks, latest sales, latest changes and products that run low. Each card can be taken away and put back.
- **Sales:** every payment with filters for dates, branch, kind and way to pay, refunds, GST, what was sold, and a CSV
  file of the chosen rows.
- **All 138 tables** of the website in one menu: look, search, filter, add, change, delete, see who changed what, and
  export chosen rows as CSV.
- **Reports:** attendance, retention and payroll. **Search:** people, sales, products and pages from every page.
- **Real figures only:** the panel leaves out the sales of sample accounts (`seed_demo` gives them addresses at
  `@example.com`) and payments of the test services (`razorpay_demo` and `dummy`), and says so. The button "Show sample data"
  counts them, for trying things out. Cash at the counter is always real.
- Only administrators get in, with the same login limits, two-step login and 30-minute rule as the website. Other staff
  use the staff area.
- To make an administrator: `python manage.py createsuperuser`.
- To change colours or styles: [apps/custom_admin/design/README.md](apps/custom_admin/design/README.md).

## Pictures

The photos are free stock photos, not photos of a real GainzFit gym: the people are not members or trainers. Names and
licences are on the page `/photo-credits/` and in [docs/IMAGE_CREDITS.md](docs/IMAGE_CREDITS.md). Five shop goods are
still drawings. Upload your own photo for a branch, class, program, product, recipe, article or challenge at `/admin/`,
and the cards show it instead.

The moving background on the home page and the dashboards is explained in
[docs/BACKGROUND_VIDEO.md](docs/BACKGROUND_VIDEO.md).

## Built with

Python 3.11, Django 5.2 (templates, forms, views and the ORM, no separate REST API), SQLite, Bootstrap 5.3, HTMX 2,
Chart.js and Leaflet. The admin panel uses Hummingbird UI and Tailwind CSS 4, already built, so Node is not needed to run
the project.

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
- `docs/`: screenshots, the log of the upgrade, measurements and open questions
