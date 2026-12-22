# GainzFit

One Django platform for a gym: memberships, classes, coaching, workouts, nutrition and the staff back office.
It is being built one week at a time over 12 weeks.

**Status: Week 1 of 12 is done.** The project is set up and the home page works. The features below are planned, not built yet.

![GainzFit home page on a desktop](docs/home-desktop.png)

<img src="docs/home-mobile.png" width="260" alt="GainzFit home page on a phone">

## Built with

- Python 3.10+ and Django 5.2, using Django templates, forms, views and the ORM (no separate REST API)
- SQLite
- Bootstrap 5.3 and HTMX 2

## Working now

- 22 registered apps, each with its own URLs
- Custom user model with five roles: member, trainer, front desk, branch manager and admin
- User management in the Django admin
- Responsive home page, with animations that switch off for reduced motion
- 8 automated tests

## Roadmap

| Week | Apps | What gets built |
| --- | --- | --- |
| 1 ✅ | all | Project setup, base template, home page, tests |
| 2 | core, accounts | Email login, sign-up, roles, branch finder, information pages |
| 3 | members, trainers | Member dashboard, QR code, goals, trainer directory |
| 4 | enquiries, tours | Enquiries, lead pipeline, trial passes, tour booking |
| 5 | programs, exercises | Program finder, exercise library, workout of the day |
| 6 | training | Personal training packages, sessions, messages |
| 7 | classes, attendance | Timetable, spot booking, waitlist, QR check-in, crowd meter |
| 8 | billing | Plans, checkout, coupons, GST invoices |
| 9 | workouts, progress | Workout logger, personal records, measurements, habits |
| 10 | nutrition, assessments, tools | Food diary, posture check, rehab plans, calculators |
| 11 | community, store, blog, notifications | Challenges, shop, articles, reminders |
| 12 | administration | Reports, Hindi, installable app, launch |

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
python manage.py createsuperuser
python manage.py runserver
```

Open <http://127.0.0.1:8000/> for the site and <http://127.0.0.1:8000/admin/> for the admin.

## Test it

```powershell
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

## Layout

- `GainzFit/`: settings and project URLs
- `apps/`: 22 apps, one per feature. Only `core` and `accounts` have code so far; the rest are registered stubs
- `templates/`, `static/`: pages and front-end files
- `media/`: uploads (ignored by Git)
- `docs/`: screenshots

## Choices the spec left open

- The secret key is made with `secrets.token_urlsafe`. Django's own generator can start a key with `$`, which
  `django-environ` reads as a variable name.
- Links to pages from later weeks stay on the page and show a "coming soon" notice.
- The hero uses a drawn weight plate until there is a gym video to loop.
- Bootstrap and HTMX are pinned to exact versions with integrity hashes.
