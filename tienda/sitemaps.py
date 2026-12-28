from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from .neon_cache import (
    get_blog_publicados_cached,
    get_catalogo_disponible_cached,
    get_categorias_all_cached,
)


class ProductoViewSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.9

    def items(self):
        return get_catalogo_disponible_cached()


class CategoriaViewSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return get_categorias_all_cached()


class BlogPostViewSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return get_blog_publicados_cached()


class StaticViewSitemap(Sitemap):
    priority = 0.7
    changefreq = 'weekly'

    def items(self):
        return ['index', 'menu_juegos', 'blog_list', 'terminos']

    def location(self, item):
        return reverse(item)
