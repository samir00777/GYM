# GainzFit

One Django platform for a gym: memberships, classes, coaching, workouts, nutrition and the staff back office.
It is built one week at a time over 12 weeks. **Week 1 (project setup) is done.**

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

## Choices the spec left open

- The secret key is made with `secrets.token_urlsafe`. Django's own generator can start a key with `$`, which
  `django-environ` reads as a variable name.
- Links to pages from later weeks stay on the page and show a "coming soon" notice.
- The hero uses a drawn weight plate until there is a gym video to loop.
- Bootstrap and HTMX are pinned to exact versions with integrity hashes.
