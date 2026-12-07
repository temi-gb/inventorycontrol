from django.apps import AppConfig, apps
from django.db.models.signals import post_migrate


class ControlConfig(AppConfig):
    name = "control"

    def ready(self):
        from control.roles import sync_roles

        # post_migrate is only sent for apps that have models, and we want to run once after every app's
        # permissions can exist, so hang the role sync on the last app with models.
        last = [c for c in apps.get_app_configs() if c.models_module][-1]
        post_migrate.connect(sync_roles, sender=last, dispatch_uid="control.sync_roles")
