from django.apps import AppConfig
from django.db.models.signals import post_migrate


class UsersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'users'

    def ready(self):
        import users.signals
        from users.roles import sync_roles_and_permissions

        post_migrate.connect(sync_roles_and_permissions, sender=self)
