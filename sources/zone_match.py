# -*- coding: utf-8 -*-
"""
Utilidad compartida para los scrapers: identifica a que barrio (o distrito)
de Barcelona pertenece un anuncio a partir del texto de la card. Toda la
logica y el catalogo viven en barrios.py; esto es la interfaz que ya usaban
las fuentes (match_zone) mas los helpers de HTML.
"""
from barrios import find_zone, normalize  # noqa: F401  (normalize se reexporta)


def match_zone(text: str):
    """Nombre del barrio (o del distrito, si el texto solo dice el distrito).
    None si no se puede ubicar en Barcelona."""
    found = find_zone(text)
    return found[0] if found else None


# Antes habia una etiqueta especial para "Sant Marti" sin barrio. Ahora
# match_zone ya devuelve el distrito en ese caso, asi que es lo mismo.
match_zone_or_district = match_zone


def ancestor_texts(tag, levels: int = 4):
    """Texto del tag y de sus contenedores padre, hasta `levels` niveles,
    empezando por el mas cercano (el propio tag). Sirve para cuando el
    precio o los m2 no estan dentro del <a> sino en un div que lo envuelve."""
    texts = []
    node = tag
    for _ in range(levels + 1):
        if node is None:
            break
        texts.append(node.get_text(" ", strip=True))
        node = getattr(node, "parent", None)
    return texts
