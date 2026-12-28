from .carrito import Carrito
from .neon_cache import get_categorias_nav_cached, get_config_sitio_cached


def carrito_global(request):
    """Procesador de contexto global para el Carrito de Compras (sin escrituras de sesión en lectura)."""
    return {
        'carrito': Carrito(request)
    }


def configuracion_sitio(request):
    """Procesador de contexto global servido desde caché en RAM (0 consultas SQL recurrentes a Neon)."""
    try:
        config = get_config_sitio_cached()
    except Exception:
        config = None
    try:
        categorias_nav = get_categorias_nav_cached()
    except Exception:
        categorias_nav = []
    return {
        'config_sitio': config,
        'categorias_nav': categorias_nav,
    }
