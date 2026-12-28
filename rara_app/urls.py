"""
URL configuration for rara_app project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from tienda import views
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views

from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from tienda.sitemaps import ProductoViewSitemap, CategoriaViewSitemap, StaticViewSitemap, BlogPostViewSitemap

ROBOTS_TXT_CONTENT = (
    "User-agent: *\n"
    "Allow: /\n"
    "Disallow: /panel/\n"
    "Disallow: /carrito/\n"
    "Disallow: /checkout/\n"
    "Disallow: /evaluar-compra/\n"
    "Disallow: /evaluar-producto/\n"
    "Disallow: /api/\n\n"
    "Sitemap: https://www.raratienda.cl/sitemap.xml\n"
)


def robots_txt_view(request):
    """Respuesta estática en memoria (0 plantillas, 0 context_processors, 0 consultas SQL a Neon)."""
    return HttpResponse(ROBOTS_TXT_CONTENT, content_type="text/plain; charset=utf-8")


def healthz_view(request):
    """Healthcheck liviano sin tocar PostgreSQL (ideal para Render / UptimeRobot sin despertar Neon)."""
    return HttpResponse("ok", content_type="text/plain; charset=utf-8")


sitemaps = {
    'productos': ProductoViewSitemap,
    'categorias': CategoriaViewSitemap,
    'blog': BlogPostViewSitemap,
    'static': StaticViewSitemap,
}

urlpatterns = [
    path('healthz/', healthz_view, name='healthz'),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
    path('robots.txt', robots_txt_view, name='robots_txt'),
    path('phytotoma-rara/', admin.site.urls),
    path('planificador/', include('planificador.urls')),
    path('', include('tienda.urls')),

]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)