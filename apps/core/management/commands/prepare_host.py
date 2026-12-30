import os
import secrets
from importlib import import_module
from types import SimpleNamespace

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.accounts.models import User
from apps.administration.samples import clear_samples
from apps.core.models import Branch

from .seed_demo import ORDER


class Command(BaseCommand):
    help = (
        "Runs at each deployment: updates the tables and the exercise library. On an "
        "empty site it also makes the first admin and the starter content."
    )

    def handle(self, *args, **options):
        call_command("migrate", interactive=False, stdout=self.stdout)
        call_command("load_exercises", stdout=self.stdout)
        self.make_first_admin()
        if os.environ.get("CLEAR_MEMBERS_BEFORE"):
            call_command(
                "clear_members",
                before=os.environ["CLEAR_MEMBERS_BEFORE"],
                yes=os.environ.get("CLEAR_MEMBERS_SURE") == "yes",
                stdout=self.stdout,
            )
        if os.environ.get("STARTER_CONTENT") == "True" and not Branch.objects.exists():
            self.load_starter_content()

    def make_first_admin(self):
        if User.objects.filter(role=User.Role.ADMIN, is_active=True).exists():
            return
        email = os.environ.get("FIRST_ADMIN_EMAIL")
        password = os.environ.get("FIRST_ADMIN_PASSWORD")
        if not (email and password):
            raise CommandError(
                "There is no admin yet. Set FIRST_ADMIN_EMAIL and FIRST_ADMIN_PASSWORD."
            )
        User.objects.create_superuser(email, password)
        self.stdout.write("First admin made")

    def load_starter_content(self):
        """Branches, plans, timetable, trainers, articles and shop, without people.

        The sample people exist only inside this transaction, so nobody can log in as
        one. The sample trainers stay, with a random password that nobody knows.
        """
        settings.EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
        ctx = SimpleNamespace(password=secrets.token_urlsafe(32))
        with transaction.atomic():
            for app in ORDER:
                import_module(f"apps.{app}.demo").load(ctx)
            # The sample people are about to go, so drop the emails waiting for them.
            connection.run_on_commit.clear()
            clear_samples()
        self.stdout.write("Starter content loaded")
