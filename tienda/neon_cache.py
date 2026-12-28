"""
Caché en RAM e invalidación automática por señales + Buffer de analíticas en memoria
para minimizar horas de cómputo (CU-hrs) y tráfico en Neon Serverless PostgreSQL.

Objetivos:
1. Permitir que Neon entre realmente en suspensión (`scale-to-zero` a los 5 min) cuando
   solo navegan bots, monitores de salud, jugadores de minijuegos o visitantes leyendo el catálogo.
2. Invalidar al instante la caché de memoria cuando se crea/edita un producto, pedido,
   categoría, reseña, artículo de blog o configuración en `/panel/`.
3. Acumular visitas diarias (`MetricaDiaria`) y vistas de producto (`MetricaProducto`) en RAM
   y volcarlas en lote a lo sumo cada 30 minutos durante tráfico humano real (o al abrir `/panel/`),
   sin despertar jamás PostgreSQL por visitas de bots/crawlers.
"""
import atexit
from collections import defaultdict
import os
import threading
import time

from django.core.cache import cache
from django.db.models import F
from django.db.models.signals import post_delete, post_save

CACHE_TTL_CATALOG = int(os.environ.get("RARA_CACHE_TTL_SECONDS", "1800"))  # 30 min
ANALYTICS_FLUSH_INTERVAL = int(os.environ.get("RARA_ANALYTICS_FLUSH_SECONDS", "1800"))  # 30 min

KEY_CONFIG = "rara:config_sitio:v1"
KEY_CATS_NAV = "rara:categorias_nav:v1"
KEY_CATS_ALL = "rara:categorias_all:v1"
KEY_CATALOGO = "rara:productos_disp:v1"
KEY_BLOG_PUB = "rara:blog_pub:v1"
KEY_HOME_EXTRAS = "rara:home_extras:v1"
KEY_RANKING_PREFIX = "rara:ranking:v1:"

_analytics_lock = threading.Lock()
_daily_human_buffer: dict = defaultdict(int)
_daily_bot_buffer: dict = defaultdict(int)
_product_views_buffer: dict = defaultdict(int)
_last_flush_monotonic = time.monotonic()


def is_crawler_user_agent(user_agent: str, detector=None) -> bool:
    ua = user_agent or ""
    if detector is not None:
        try:
            if detector.isCrawler(ua):
                return True
        except Exception:
            pass
    ua_low = ua.lower()
    bot_tokens = (
        "bot",
        "spider",
        "crawl",
        "slurp",
        "uptimerobot",
        "render/",
        "headless",
        "Lighthouse",
        "facebookexternalhit",
        "whatsapp",
        "python-requests",
        "curl/",
        "go-http-client",
    )
    return any(tok.lower() in ua_low for tok in bot_tokens)


# ==============================================================================
# Lecturas cacheadas en RAM con invalidación automática
# ==============================================================================

def get_config_sitio_cached():
    from .models import ConfiguracionSitio

    cached = cache.get(KEY_CONFIG)
    if cached is not None:
        return cached
    obj = ConfiguracionSitio.get_solo()
    cache.set(KEY_CONFIG, obj, CACHE_TTL_CATALOG)
    return obj


def get_categorias_nav_cached():
    from .models import Categoria

    cached = cache.get(KEY_CATS_NAV)
    if cached is not None:
        return cached
    cats = list(
        Categoria.objects.filter(producto__disponible=True)
        .distinct()
        .order_by("nombre")
    )
    cache.set(KEY_CATS_NAV, cats, CACHE_TTL_CATALOG)
    return cats


def get_catalogo_disponible_cached():
    from .models import Producto

    cached = cache.get(KEY_CATALOGO)
    if cached is not None:
        return cached
    productos = list(
        Producto.objects.filter(disponible=True)
        .select_related("categoria")
        .prefetch_related("imagenes_adicionales")
    )
    cache.set(KEY_CATALOGO, productos, CACHE_TTL_CATALOG)
    return productos


def get_categorias_all_cached():
    from .models import Categoria

    cached = cache.get(KEY_CATS_ALL)
    if cached is not None:
        return cached
    cats = list(Categoria.objects.all().order_by("nombre"))
    cache.set(KEY_CATS_ALL, cats, CACHE_TTL_CATALOG)
    return cats


def get_blog_publicados_cached():
    from .models import BlogPost

    cached = cache.get(KEY_BLOG_PUB)
    if cached is not None:
        return cached
    posts = list(BlogPost.objects.filter(publicado=True).order_by("-fecha_creacion"))
    cache.set(KEY_BLOG_PUB, posts, CACHE_TTL_CATALOG)
    return posts


def get_home_extras_cached():
    from .models import ResenaProducto

    cached = cache.get(KEY_HOME_EXTRAS)
    if cached is not None:
        return cached
    data = {
        "resenas": list(
            ResenaProducto.objects.filter(aprobado=True)
            .select_related("producto")[:8]
        ),
        "ultimas_entradas_blog": get_blog_publicados_cached()[:3],
    }
    cache.set(KEY_HOME_EXTRAS, data, CACHE_TTL_CATALOG)
    return data


def invalidate_config_cache(*args, **kwargs):
    cache.delete(KEY_CONFIG)


def invalidate_blog_caches(*args, **kwargs):
    cache.delete_many([KEY_BLOG_PUB, KEY_HOME_EXTRAS])


def invalidate_review_caches(*args, **kwargs):
    cache.delete(KEY_HOME_EXTRAS)


def invalidate_store_caches(*args, **kwargs):
    cache.delete_many([
        KEY_CATS_NAV,
        KEY_CATS_ALL,
        KEY_CATALOGO,
        KEY_HOME_EXTRAS,
    ])


def invalidate_ranking_cache(*args, **kwargs):
    from .models import PuntajeJuego

    keys = [f"{KEY_RANKING_PREFIX}{slug}" for slug, _ in PuntajeJuego.JUEGO_CHOICES]
    cache.delete_many(keys)


def register_cache_invalidation_signals():
    from .models import (
        BlogPost,
        Categoria,
        ConfiguracionSitio,
        ImagenProducto,
        ItemPedido,
        Pedido,
        Producto,
        PuntajeJuego,
        ResenaProducto,
    )

    post_save.connect(
        invalidate_config_cache,
        sender=ConfiguracionSitio,
        dispatch_uid="rara_inv_save_ConfiguracionSitio",
    )
    post_delete.connect(
        invalidate_config_cache,
        sender=ConfiguracionSitio,
        dispatch_uid="rara_inv_del_ConfiguracionSitio",
    )

    post_save.connect(
        invalidate_blog_caches,
        sender=BlogPost,
        dispatch_uid="rara_inv_save_BlogPost",
    )
    post_delete.connect(
        invalidate_blog_caches,
        sender=BlogPost,
        dispatch_uid="rara_inv_del_BlogPost",
    )

    post_save.connect(
        invalidate_review_caches,
        sender=ResenaProducto,
        dispatch_uid="rara_inv_save_ResenaProducto",
    )
    post_delete.connect(
        invalidate_review_caches,
        sender=ResenaProducto,
        dispatch_uid="rara_inv_del_ResenaProducto",
    )

    catalog_models = (
        Categoria,
        Producto,
        ImagenProducto,
        Pedido,
        ItemPedido,
    )
    for mdl in catalog_models:
        post_save.connect(
            invalidate_store_caches,
            sender=mdl,
            dispatch_uid=f"rara_inv_save_{mdl.__name__}",
        )
        post_delete.connect(
            invalidate_store_caches,
            sender=mdl,
            dispatch_uid=f"rara_inv_del_{mdl.__name__}",
        )

    post_save.connect(
        invalidate_ranking_cache,
        sender=PuntajeJuego,
        dispatch_uid="rara_inv_save_PuntajeJuego",
    )
    post_delete.connect(
        invalidate_ranking_cache,
        sender=PuntajeJuego,
        dispatch_uid="rara_inv_del_PuntajeJuego",
    )


# ==============================================================================
# Buffer en RAM para Analíticas (evita escrituras por petición en Neon)
# ==============================================================================

def record_daily_visit_buffered(fecha, *, is_bot: bool, allow_periodic_flush: bool = False):
    with _analytics_lock:
        if is_bot:
            _daily_bot_buffer[fecha] += 1
        else:
            _daily_human_buffer[fecha] += 1
        elapsed = time.monotonic() - _last_flush_monotonic

    if allow_periodic_flush and not is_bot and elapsed >= ANALYTICS_FLUSH_INTERVAL:
        flush_analytics_buffer(quiet=True)


def record_product_view_buffered(producto_id: int, fecha):
    with _analytics_lock:
        _product_views_buffer[(fecha, int(producto_id))] += 1


def clear_analytics_buffer():
    """Limpia los buffers en memoria y reinicia el reloj de volcado (útil para tests)."""
    global _last_flush_monotonic
    with _analytics_lock:
        _daily_human_buffer.clear()
        _daily_bot_buffer.clear()
        _product_views_buffer.clear()
        _last_flush_monotonic = time.monotonic()


def flush_analytics_buffer(*, quiet: bool = False) -> bool:
    """Vuelca en lote a la base de datos todas las métricas acumuladas en RAM."""
    global _last_flush_monotonic

    with _analytics_lock:
        if not _daily_human_buffer and not _daily_bot_buffer and not _product_views_buffer:
            _last_flush_monotonic = time.monotonic()
            return False

        humans_snap = dict(_daily_human_buffer)
        bots_snap = dict(_daily_bot_buffer)
        prods_snap = dict(_product_views_buffer)

        _daily_human_buffer.clear()
        _daily_bot_buffer.clear()
        _product_views_buffer.clear()
        _last_flush_monotonic = time.monotonic()

    try:
        from .models import MetricaDiaria, MetricaProducto

        fechas = set(humans_snap.keys()) | set(bots_snap.keys())
        for fecha in fechas:
            h_inc = humans_snap.get(fecha, 0)
            b_inc = bots_snap.get(fecha, 0)
            if h_inc <= 0 and b_inc <= 0:
                continue
            metrica, _ = MetricaDiaria.objects.get_or_create(fecha=fecha)
            updates = {}
            if h_inc > 0:
                updates["visitas_humanos"] = F("visitas_humanos") + h_inc
            if b_inc > 0:
                updates["visitas_bots"] = F("visitas_bots") + b_inc
            MetricaDiaria.objects.filter(id=metrica.id).update(**updates)

        for (fecha, prod_id), v_inc in prods_snap.items():
            if v_inc <= 0:
                continue
            mp, _ = MetricaProducto.objects.get_or_create(producto_id=prod_id, fecha=fecha)
            MetricaProducto.objects.filter(id=mp.id).update(vistas=F("vistas") + v_inc)

        return True
    except Exception:
        # Si la BD estuviera temporalmente inaccesible, reintegramos los conteos en RAM sin perderlos
        with _analytics_lock:
            for k, v in humans_snap.items():
                _daily_human_buffer[k] += v
            for k, v in bots_snap.items():
                _daily_bot_buffer[k] += v
            for k, v in prods_snap.items():
                _product_views_buffer[k] += v
        if not quiet:
            raise
        return False


atexit.register(lambda: flush_analytics_buffer(quiet=True))
