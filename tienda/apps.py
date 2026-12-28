from django.apps import AppConfig


class TiendaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'tienda'

    def ready(self):
        from .neon_cache import register_cache_invalidation_signals

        register_cache_invalidation_signals()
