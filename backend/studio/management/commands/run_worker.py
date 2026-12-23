from django.core.management.base import BaseCommand

from studio.worker import process_outbox


class Command(BaseCommand):
    help = "Process pending outbox events once."

    def handle(self, *args, **options):
        result = process_outbox()
        self.stdout.write(self.style.SUCCESS(str(result)))
