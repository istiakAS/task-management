from django.core.management.base import BaseCommand
from users.roles import ROLE_DEFINITIONS, sync_roles_and_permissions


class Command(BaseCommand):
    help = 'Create/update standard TaskMaster role Groups and sync their permissions.'

    def handle(self, *args, **options):
        sync_roles_and_permissions()
        role_names = ', '.join(role['name'] for role in ROLE_DEFINITIONS)
        self.stdout.write(self.style.SUCCESS(f'Synced roles: {role_names}'))
