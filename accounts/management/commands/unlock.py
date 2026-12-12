from django.core.management.base import BaseCommand

from accounts import security


class Command(BaseCommand):
    help = "Clear login lockouts: all of them, or only for one email."

    def add_arguments(self, parser):
        parser.add_argument("email", nargs="?")

    def handle(self, *args, email=None, **options):
        security.unlock(email)
        self.stdout.write("Lockouts cleared.")
