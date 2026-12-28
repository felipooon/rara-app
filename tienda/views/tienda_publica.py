import random
import unicodedata

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import models
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.http import require_GET

from ..forms import ResenaForm
from ..models import BlogPost, Categoria, Pedido, Producto, ResenaProducto
from ..neon_cache import (
    get_blog_publicados_cached,
    get_catalogo_disponible_cached,
    get_categorias_all_cached,
    get_categorias_nav_cached,
    get_home_extras_cached,
    is_crawler_user_agent,
    record_product_view_buffered,
)


def aplicar_ordenamiento(queryset, orden):
    if orden in ('precio_asc', 'precio_desc'):
        annotated = queryset.annotate(
            precio_efectivo=models.Case(
                models.When(en_oferta=True, precio_oferta__isnull=False, then=models.F('precio_oferta')),
                default=models.F('precio'),
                output_field=models.IntegerField()
            )
        )
        if orden == 'precio_asc':
            return annotated.order_by('precio_efectivo')
        elif orden == 'precio_desc':
            return annotated.order_by('-precio_efectivo')
    elif orden == 'nombre':
        return queryset.order_by('nombre')
    elif orden == 'recientes':
        return queryset.order_by('-id')
    return queryset


def _ordenar_productos_en_memoria(productos_list, orden):
    productos = list(productos_list)
    if orden == 'precio_asc':
        return sorted(productos, key=lambda p: p.precio_actual)
    if orden == 'precio_desc':
        return sorted(productos, key=lambda p: p.precio_actual, reverse=True)
    if orden == 'nombre':
        return sorted(productos, key=lambda p: (p.nombre or '').lower())
    if orden == 'recientes':
        return sorted(productos, key=lambda p: p.id, reverse=True)
    return productos


def _registrar_vista_producto_si_humano(request, producto_id: int):
    if request.method != 'GET':
        return
    ua = request.META.get('HTTP_USER_AGENT', '')
    if is_crawler_user_agent(ua):
        return
    record_product_view_buffered(producto_id, timezone.localdate())


def index(request):
    categorias = get_categorias_nav_cached()
    orden = request.GET.get('orden', '')
    catalogo = get_catalogo_disponible_cached()
    productos = _ordenar_productos_en_memoria(catalogo, orden)
    productos_destacados = random.sample(catalogo, min(8, len(catalogo))) if catalogo else []
    extras = get_home_extras_cached()

    return render(request, "index.html", {
        "categorias": categorias,
        "productos": productos,
        "productos_destacados": productos_destacados,
        "resenas": extras["resenas"],
        "ultimas_entradas_blog": extras["ultimas_entradas_blog"],
        "orden_actual": orden,
    })


def terminos_condiciones(request):
    return render(request, "terminos.html")


def categoria_detail(request, slug):
    categoria = next((c for c in get_categorias_all_cached() if c.slug == slug), None)
    if categoria is None:
        categoria = get_object_or_404(Categoria, slug=slug)
    orden = request.GET.get('orden', '')

    catalogo = get_catalogo_disponible_cached()
    productos = [p for p in catalogo if p.categoria_id == categoria.id]
    productos = _ordenar_productos_en_memoria(productos, orden)

    return render(request, "categoria.html", {
        "categoria": categoria,
        "productos": productos,
        "orden_actual": orden,
    })


def quitar_tildes(s):
    if not s:
        return ""
    return ''.join(c for c in unicodedata.normalize('NFD', str(s)) if unicodedata.category(c) != 'Mn')


@require_GET
def api_buscar_productos(request):
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse({'productos': []})

    q_low = q.lower()
    q_norm = quitar_tildes(q_low)
    catalogo = get_catalogo_disponible_cached()

    productos = []
    for p in catalogo:
        texto = f"{p.nombre or ''} {p.descripcion or ''}".lower()
        if q_low in texto or (q_norm and q_norm in quitar_tildes(texto)):
            productos.append(p)
            if len(productos) >= 6:
                break

    data = []
    for p in productos:
        data.append({
            'id': p.id,
            'nombre': p.nombre,
            'precio': f"${p.precio:,}".replace(',', '.'),
            'precio_actual': f"${p.precio_actual:,}".replace(',', '.'),
            'en_oferta': p.tiene_descuento,
            'descuento_porcentaje': p.porcentaje_descuento,
            'url': p.get_absolute_url(),
            'imagen': p.imagen.url if p.imagen else ''
        })
    return JsonResponse({'productos': data})


def _obtener_producto_por_slug_o_id(slug=None, prod_id=None):
    catalogo = get_catalogo_disponible_cached()
    if slug is not None:
        encontrado = next((p for p in catalogo if p.slug == slug), None)
        if encontrado is not None:
            return encontrado
        return get_object_or_404(
            Producto.objects.select_related('categoria').prefetch_related('imagenes_adicionales'),
            slug=slug,
        )
    if prod_id is not None:
        encontrado = next((p for p in catalogo if p.id == int(prod_id)), None)
        if encontrado is not None:
            return encontrado
        return get_object_or_404(
            Producto.objects.select_related('categoria').prefetch_related('imagenes_adicionales'),
            id=prod_id,
        )
    return None


def producto_detail(request, slug=None, id=None):
    if slug:
        if slug.isdigit():
            target_id = int(slug)
            producto = next((p for p in get_catalogo_disponible_cached() if p.id == target_id), None)
            if producto is None:
                producto = (
                    Producto.objects.select_related('categoria')
                    .prefetch_related('imagenes_adicionales')
                    .filter(id=target_id)
                    .first()
                )
            if producto:
                if producto.slug and producto.slug != slug:
                    return redirect(producto.get_absolute_url(), permanent=True)
                _registrar_vista_producto_si_humano(request, producto.id)
                return render(request, "producto_detail.html", {"producto": producto})
        producto = _obtener_producto_por_slug_o_id(slug=slug)
    elif id:
        producto = _obtener_producto_por_slug_o_id(prod_id=id)
        if producto.slug:
            return redirect(producto.get_absolute_url(), permanent=True)
    else:
        return redirect('index')

    resenas = producto.resenas.filter(aprobado=True)
    resena_form = ResenaForm()

    _registrar_vista_producto_si_humano(request, producto.id)

    return render(request, "producto_detail.html", {
        "producto": producto,
        "resenas": resenas,
        "resena_form": resena_form,
    })


def producto_detail_by_id(request, id):
    producto = _obtener_producto_por_slug_o_id(prod_id=id)
    if producto.slug:
        return redirect(producto.get_absolute_url(), permanent=True)

    _registrar_vista_producto_si_humano(request, producto.id)

    return render(request, "producto_detail.html", {
        "producto": producto
    })


def blog_list(request):
    posts_list = get_blog_publicados_cached()
    paginator = Paginator(posts_list, 6)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    return render(request, "blog/blog_list.html", {"page_obj": page_obj})


def blog_detail(request, slug):
    posts_pub = get_blog_publicados_cached()
    post = next((b for b in posts_pub if b.slug == slug), None)
    if post is None:
        post = get_object_or_404(BlogPost, slug=slug, publicado=True)
    otros_posts = [b for b in posts_pub if b.id != post.id][:3]

    # Búsqueda en memoria de productos relacionados por palabras clave (0 consultas SQL)
    contenido_limpio = strip_tags(post.contenido or '')
    texto_completo = f"{post.titulo} {post.resumen or ''} {contenido_limpio}".lower()

    stop_words = {
        'para', 'como', 'esta', 'este', 'entre', 'sobre', 'desde', 'hasta', 'nuestra', 'nuestro',
        'chile', 'artesanal', 'con', 'del', 'los', 'las', 'que', 'por', 'una', 'uno', 'unos', 'unas',
        'donde', 'pero', 'mas', 'menos', 'cada', 'todo', 'todos', 'toda', 'todas', 'tambien', 'estos', 'estas',
    }

    palabras_raw = [p.strip('.,;:!?()""\'«»-') for p in texto_completo.split() if len(p.strip('.,;:!?()""\'«»-')) > 3]

    palabras_clave = set()
    for p in palabras_raw:
        if p not in stop_words:
            palabras_clave.add(p)
            p_sin_tilde = quitar_tildes(p)
            if p_sin_tilde and p_sin_tilde not in stop_words:
                palabras_clave.add(p_sin_tilde)

    catalogo = get_catalogo_disponible_cached()
    productos_relacionados = []
    if palabras_clave and catalogo:
        for prod in catalogo:
            cat_nombre = prod.categoria.nombre if prod.categoria_id and prod.categoria else ''
            haystack = quitar_tildes(
                f"{prod.nombre or ''} {prod.descripcion or ''} {cat_nombre} "
                f"{prod.especie_nombre_comun or ''} {prod.especie_nombre_cientifico or ''} "
                f"{prod.especie_habitat or ''} {prod.especie_dato_curioso or ''}".lower()
            )
            if any(kw in haystack for kw in palabras_clave):
                productos_relacionados.append(prod)
                if len(productos_relacionados) >= 4:
                    break

    if len(productos_relacionados) < 4 and catalogo:
        ids_existentes = {p.id for p in productos_relacionados}
        restantes = [p for p in catalogo if p.id not in ids_existentes]
        faltantes = 4 - len(productos_relacionados)
        if restantes:
            productos_relacionados.extend(random.sample(restantes, min(faltantes, len(restantes))))

    return render(request, "blog/blog_detail.html", {
        "post": post,
        "otros_posts": otros_posts,
        "productos_destacados": productos_relacionados,
    })


def evaluar_compra(request, token):
    pedido = get_object_or_404(Pedido, token_resena=token)
    items = pedido.items.select_related('producto').all()
    
    if request.method == 'POST':
        resenas_creadas = 0
        for item in items:
            prod_id = item.producto.id
            calif_key = f"calificacion_{prod_id}"
            coment_key = f"comentario_{prod_id}"
            
            if calif_key in request.POST:
                try:
                    calificacion = int(request.POST.get(calif_key, 5))
                except ValueError:
                    calificacion = 5
                comentario = request.POST.get(coment_key, '').strip()
                
                if comentario:
                    ResenaProducto.objects.create(
                        producto=item.producto,
                        pedido=pedido,
                        nombre_cliente=pedido.nombre_completo,
                        email_cliente=pedido.email,
                        calificacion=calificacion,
                        comentario=comentario,
                        comprador_verificado=True,
                        aprobado=True
                    )
                    resenas_creadas += 1

        if resenas_creadas > 0:
            return render(request, "evaluaciones/evaluar_exito.html", {"pedido": pedido, "resenas_creadas": resenas_creadas})
        else:
            messages.warning(request, "Por favor escribe al menos un comentario en tu calificación.")

    return render(request, "evaluaciones/evaluar_compra.html", {"pedido": pedido, "items": items})


def evaluar_producto_directo(request, id):
    producto = get_object_or_404(Producto, id=id)
    
    if request.method == 'POST':
        nombre_cliente = request.POST.get('nombre_cliente', '').strip()
        email_cliente = request.POST.get('email_cliente', '').strip()
        try:
            calificacion = int(request.POST.get('calificacion', 5))
        except ValueError:
            calificacion = 5
        comentario = request.POST.get('comentario', '').strip()
        
        if nombre_cliente and comentario:
            ResenaProducto.objects.create(
                producto=producto,
                nombre_cliente=nombre_cliente,
                email_cliente=email_cliente,
                calificacion=calificacion,
                comentario=comentario,
                comprador_verificado=True,
                aprobado=True
            )
            return render(request, "evaluaciones/evaluar_producto_exito.html", {"producto": producto, "nombre_cliente": nombre_cliente})
        else:
            messages.warning(request, "Por favor completa tu nombre y comentario.")

    return render(request, "evaluaciones/evaluar_producto_directo.html", {"producto": producto})


def agregar_resena(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    if request.method == 'POST':
        form = ResenaForm(request.POST)
        if form.is_valid():
            resena = form.save(commit=False)
            resena.producto = producto
            resena.save()
            messages.success(request, "¡Gracias por tu reseña! Ha sido publicada.")
        else:
            messages.error(request, "Por favor revisa los campos ingresados en tu reseña.")
    return redirect(producto.get_absolute_url())


@require_GET
def api_destacados_random(request):
    badges_pool = ['✨ Recomendado', '🔥 Tendencia', '🌟 Selección Rara', '🌿 Favorito', '🎨 Arte Local', '🦉 Novedad Rara', '💖 Destacado', '⭐ Recomendación']
    random.shuffle(badges_pool)
    catalogo = get_catalogo_disponible_cached()
    productos = random.sample(catalogo, min(8, len(catalogo))) if catalogo else []

    data = []
    for idx, p in enumerate(productos):
        data.append({
            'id': p.id,
            'nombre': p.nombre,
            'precio': f"{p.precio:,}".replace(',', '.'),
            'precio_actual': f"{p.precio_actual:,}".replace(',', '.'),
            'en_oferta': p.tiene_descuento,
            'descuento_porcentaje': p.porcentaje_descuento,
            'url': p.get_absolute_url(),
            'imagen': p.get_imagen_url_absoluta,
            'badge': badges_pool[idx % len(badges_pool)]
        })
    return JsonResponse({'productos': data})
