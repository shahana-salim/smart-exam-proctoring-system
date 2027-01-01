from django.core.management.base import BaseCommand

from examinations.evaluation import recover
from examinations.attempts import Attempt, expire


class Command(BaseCommand):
    help = 'Finalize overdue attempts and retry missing academic evaluations'

    def handle(self, **options):
        self.stdout.write(str(expire(Attempt.objects.all())))
        failed = recover(Attempt.objects.all())
        if failed:
            self.stderr.write(f'{failed} evaluations still pending')
