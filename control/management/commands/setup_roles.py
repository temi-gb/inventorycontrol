from django.core.management.base import BaseCommand

from control.roles import ROLES, sync_roles


class Command(BaseCommand):
    help = "Create or refresh the Viewer / Operator / Manager role groups."

    def handle(self, *args, **options):
        sync_roles()
        self.stdout.write(self.style.SUCCESS(f"Roles ready: {', '.join(ROLES)}"))
