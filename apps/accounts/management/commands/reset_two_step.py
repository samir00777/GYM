from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.services import end_all_sessions, turn_off_two_factor


class Command(BaseCommand):
    help = "Removes the authenticator app of an account, when phone and codes are lost."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, email, **options):
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError("There is no account with this email.")
        turn_off_two_factor(user)
        end_all_sessions(user)
        self.stdout.write(f"{user.email} can connect a new phone at the next login.")
