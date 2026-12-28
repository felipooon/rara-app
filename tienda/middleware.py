from django.utils import timezone

from .neon_cache import is_crawler_user_agent, record_daily_visit_buffered

try:
    from crawlerdetect import CrawlerDetect

    crawler_detector = CrawlerDetect()
except ImportError:
    crawler_detector = None

IGNORED_PATH_PREFIXES = (
    '/admin/',
    '/phytotoma-rara/',
    '/static/',
    '/media/',
    '/panel/',
    '/api/',
    '/planificador/api/',
    '/webhook/',
    '/healthz',
    '/robots.txt',
    '/sitemap.xml',
    '/favicon.ico',
)


class AnaliticasMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Ignorar métodos sin cuerpo (HEAD/OPTIONS) y rutas técnicas, paneles, APIs o tiles de mapas
        if request.method not in ('GET', 'POST'):
            return response

        path = request.path
        if any(path.startswith(prefix) for prefix in IGNORED_PATH_PREFIXES):
            return response

        if response.status_code not in (200, 301, 302):
            return response

        user_agent = request.META.get('HTTP_USER_AGENT', '')
        es_bot = is_crawler_user_agent(user_agent, detector=crawler_detector)
        hoy = timezone.localdate()

        if es_bot:
            # Acumula en RAM sin despertar jamás Neon PostgreSQL durante visitas de bots
            record_daily_visit_buffered(hoy, is_bot=True, allow_periodic_flush=False)
        else:
            cookie_key = f'v_h_{hoy.strftime("%Y%m%d")}'
            if not request.COOKIES.get(cookie_key):
                record_daily_visit_buffered(hoy, is_bot=False, allow_periodic_flush=True)
                response.set_cookie(cookie_key, '1', max_age=86400, httponly=True, samesite='Lax')

        return response
