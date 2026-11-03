from django.apps import AppConfig
from django.conf import settings


class MyappConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'myapp'

    def ready(self):
        # Test and end-to-end settings run the app against in-memory fakes of Firebase and Redis
        if getattr(settings, 'ALUMNIHUB_FAKE_FIREBASE', False):
            from .testing import compat, fakes, seed
            fakes.install()
            compat.apply()
            if getattr(settings, 'ALUMNIHUB_SEED_DEMO', False):
                seed.load()
