from django.core.management.base import BaseCommand

from myapp.firebase_sessions import SessionStore


class Command(BaseCommand):
    help = "Delete expired sessions from the Firebase Realtime Database (run daily)"

    def handle(self, *args, **options):
        SessionStore.clear_expired()
        self.stdout.write(self.style.SUCCESS("Expired sessions removed"))
