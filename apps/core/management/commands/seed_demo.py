import secrets
from importlib import import_module
from types import SimpleNamespace

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

ORDER = [
    "core",
    "accounts",
    "members",
    "trainers",
    "exercises",
    "programs",
    "enquiries",
    "tours",
    "nutrition",
    "tools",
    "billing",
    "training",
    "classes",
    "attendance",
    "workouts",
    "progress",
    "assessments",
    "community",
    "store",
    "blog",
    "notifications",
    "administration",
]


class Command(BaseCommand):
    help = "Fill the site with sample data and demo logins. Safe to run again."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password", help="Password for the demo logins (a random one if left out)"
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is only for development (DEBUG=True).")
        ctx = SimpleNamespace(password=options["password"] or secrets.token_urlsafe(9))
        # Sample payments and bookings must not send real messages.
        settings.EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
        with transaction.atomic():
            for app in ORDER:
                import_module(f"apps.{app}.demo").load(ctx)
                self.stdout.write(f"  {app}")
        self.stdout.write(
            self.style.SUCCESS("\nDemo data is ready. Log in at /accounts/login/")
        )
        for label, user in (
            ("Admin", ctx.staff["admin"]),
            ("Branch manager", ctx.staff["manager"]),
            ("Front desk", ctx.staff["front_desk"]),
            ("Trainer", ctx.trainers[0].user),
            ("Member", ctx.members[0].user),
        ):
            self.stdout.write(f"  {label:<15}{user.email}")
        self.stdout.write(f"  Password       {ctx.password}")
