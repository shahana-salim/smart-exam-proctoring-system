from django.core.management.base import BaseCommand

from examinations.attempts import Attempt, expire


class Command(BaseCommand):
    help = 'Finalize overdue examination attempts'

    def handle(self, **options):
        self.stdout.write(str(expire(Attempt.objects.all())))
