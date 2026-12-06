# -*- coding: utf-8 -*-
"""
Catalogo de Barcelona: 10 distritos y 73 barrios oficiales, con los nombres
con los que aparecen en los anuncios (castellano, catalan, con o sin tilde).

Es la unica fuente de verdad para "en que barrio esta este piso". Lo usan
todos los scrapers (via sources/zone_match.py), el matching por usuario
(matching.py) y la landing (landing/barrios.json se genera desde aca con
tools/export_barrios.py).

Reglas de matching (ver find_zone):
- Se normaliza el texto (minusculas, sin tildes, sin apostrofos ni guiones).
- Se busca cada alias como palabra completa.
- Si hay varios, gana el alias mas largo (el mas especifico).
- Si solo aparece el distrito ("Eixample", "Gracia"), la zona es el distrito
  y el barrio queda en None: UNKNOWN != REJECT, el matching lo deja pasar a
  quien eligio ese distrito o algun barrio de ese distrito.
- Si el texto menciona un municipio vecino con nombre parecido (Sant Adria de
  Besos, Sant Antoni de Vilamajor...) no se considera Barcelona.
"""
import re
import unicodedata

# (distrito, barrio, [alias adicionales]). El nombre del barrio ya cuenta como alias.
_BARRIOS = [
    ("Ciutat Vella", "El Raval", ["raval"]),
    ("Ciutat Vella", "El Gòtic", ["barri gotic", "gotic", "barrio gotico"]),
    ("Ciutat Vella", "La Barceloneta", ["barceloneta"]),
    ("Ciutat Vella", "Sant Pere, Santa Caterina i la Ribera",
     ["sant pere", "santa caterina", "la ribera", "el born", "born"]),

    ("Eixample", "La Dreta de l'Eixample", ["dreta de l eixample", "dreta eixample"]),
    ("Eixample", "L'Antiga Esquerra de l'Eixample", ["antiga esquerra de l eixample"]),
    ("Eixample", "La Nova Esquerra de l'Eixample", ["nova esquerra de l eixample"]),
    ("Eixample", "Sant Antoni", []),
    ("Eixample", "Fort Pienc", []),
    ("Eixample", "La Sagrada Família", ["sagrada familia"]),

    ("Sants-Montjuïc", "El Poble-sec", ["poble sec"]),
    ("Sants-Montjuïc", "La Marina del Prat Vermell", ["prat vermell", "zona franca"]),
    ("Sants-Montjuïc", "La Marina de Port", ["marina de port"]),
    ("Sants-Montjuïc", "La Font de la Guatlla", ["font de la guatlla"]),
    ("Sants-Montjuïc", "Hostafrancs", []),
    ("Sants-Montjuïc", "La Bordeta", ["bordeta"]),
    ("Sants-Montjuïc", "Sants - Badal", ["badal"]),
    ("Sants-Montjuïc", "Sants", []),

    ("Les Corts", "Les Corts", []),
    ("Les Corts", "Pedralbes", []),
    ("Les Corts", "La Maternitat i Sant Ramon", ["maternitat"]),

    ("Sarrià-Sant Gervasi", "Sarrià", []),
    ("Sarrià-Sant Gervasi", "Les Tres Torres", ["tres torres"]),
    ("Sarrià-Sant Gervasi", "Sant Gervasi - La Bonanova", ["bonanova"]),
    ("Sarrià-Sant Gervasi", "Sant Gervasi - Galvany", ["galvany"]),
    ("Sarrià-Sant Gervasi", "El Putxet i el Farró", ["putxet", "farro"]),
    ("Sarrià-Sant Gervasi", "Vallvidrera, el Tibidabo i les Planes", ["vallvidrera", "tibidabo"]),

    ("Gràcia", "La Vila de Gràcia", ["vila de gracia"]),
    ("Gràcia", "El Camp d'en Grassot i Gràcia Nova", ["camp d en grassot", "gracia nova", "grassot"]),
    ("Gràcia", "La Salut", []),
    ("Gràcia", "Vallcarca i els Penitents", ["vallcarca", "penitents"]),
    ("Gràcia", "El Coll", []),

    ("Horta-Guinardó", "El Baix Guinardó", ["baix guinardo"]),
    ("Horta-Guinardó", "Can Baró", []),
    ("Horta-Guinardó", "El Guinardó", ["guinardo"]),
    ("Horta-Guinardó", "La Font d'en Fargues", ["font d en fargues"]),
    ("Horta-Guinardó", "El Carmel", ["carmel"]),
    ("Horta-Guinardó", "La Teixonera", ["teixonera"]),
    ("Horta-Guinardó", "Sant Genís dels Agudells", ["sant genis"]),
    ("Horta-Guinardó", "Montbau", []),
    ("Horta-Guinardó", "La Vall d'Hebron", ["vall d hebron"]),
    ("Horta-Guinardó", "La Clota", ["clota"]),
    ("Horta-Guinardó", "Horta", []),

    ("Nou Barris", "Vilapicina i la Torre Llobeta", ["vilapicina", "torre llobeta"]),
    ("Nou Barris", "El Turó de la Peira", ["turo de la peira"]),
    ("Nou Barris", "Can Peguera", []),
    ("Nou Barris", "La Guineueta", ["guineueta"]),
    ("Nou Barris", "Canyelles", []),
    ("Nou Barris", "Les Roquetes", ["roquetes"]),
    ("Nou Barris", "Verdun", []),
    ("Nou Barris", "La Prosperitat", ["prosperitat"]),
    ("Nou Barris", "La Trinitat Nova", ["trinitat nova"]),
    ("Nou Barris", "Torre Baró", []),
    ("Nou Barris", "Ciutat Meridiana", []),
    ("Nou Barris", "Vallbona", []),
    ("Nou Barris", "Porta", []),  # "porta" suelto es una palabra comun: se matchea solo con distrito (ver _BARRIO_ONLY_BY_FULL_NAME)

    ("Sant Andreu", "La Trinitat Vella", ["trinitat vella"]),
    ("Sant Andreu", "Baró de Viver", ["baro de viver"]),
    ("Sant Andreu", "El Bon Pastor", ["bon pastor"]),
    ("Sant Andreu", "Sant Andreu", []),
    ("Sant Andreu", "La Sagrera", ["sagrera"]),
    ("Sant Andreu", "El Congrés i els Indians", ["congres i els indians", "els indians"]),
    ("Sant Andreu", "Navas", []),

    ("Sant Martí", "El Camp de l'Arpa del Clot", ["camp de l arpa", "camp arpa"]),
    ("Sant Martí", "El Clot", ["clot"]),
    ("Sant Martí", "El Parc i la Llacuna del Poblenou", ["parc i la llacuna", "parc i llacuna", "la llacuna", "llacuna"]),
    ("Sant Martí", "La Vila Olímpica del Poblenou", ["vila olimpica"]),
    ("Sant Martí", "El Poblenou", ["poblenou", "poble nou"]),
    ("Sant Martí", "Diagonal Mar i el Front Marítim del Poblenou", ["diagonal mar", "front maritim"]),
    ("Sant Martí", "El Besòs i el Maresme", ["besos i el maresme", "maresme", "besos"]),
    ("Sant Martí", "Provençals del Poblenou", ["provencals del poblenou"]),
    ("Sant Martí", "Sant Martí de Provençals", ["sant marti de provencals"]),
    ("Sant Martí", "La Verneda i la Pau", ["verneda"]),
]

DISTRICTS = [
    "Ciutat Vella", "Eixample", "Sants-Montjuïc", "Les Corts",
    "Sarrià-Sant Gervasi", "Gràcia", "Horta-Guinardó", "Nou Barris",
    "Sant Andreu", "Sant Martí",
]

# Alias que apuntan a todo el distrito (el barrio queda sin determinar).
_DISTRICT_ALIASES = {
    "Ciutat Vella": ["ciutat vella", "ciudad vieja"],
    "Eixample": ["eixample", "ensanche", "esquerra de l eixample"],
    "Sants-Montjuïc": ["sants montjuic", "montjuic"],
    "Les Corts": [],
    "Sarrià-Sant Gervasi": ["sarria sant gervasi", "sant gervasi"],
    "Gràcia": ["gracia"],
    "Horta-Guinardó": ["horta guinardo"],
    "Nou Barris": ["nou barris"],
    "Sant Andreu": [],
    "Sant Martí": ["sant marti"],
}

# Alias demasiado genericos para usarlos sueltos: solo cuentan si aparecen
# como parte de una frase mas larga que ya esta en la lista de alias.
_BARRIO_ONLY_BY_FULL_NAME = {"Porta"}

# Si el texto contiene esto, el anuncio es de otro municipio.
_NOT_BARCELONA = [
    "sant adria de besos", "sant antoni de vilamajor", "sant andreu de la barca",
    "sant andreu de llavaneres", "sant marti sarroca", "sant marti vell",
    "sarria de ter", "horta de sant joan", "santa coloma de gramenet",
    "sant joan despi", "esplugues de llobregat", "hospitalet de llobregat",
    "l hospitalet", "badalona", "sant cugat", "castelldefels",
]

_PUNCT = re.compile(r"[’'`´\-–—/,.()·]+")
_SPACES = re.compile(r"\s+")


def normalize(s: str) -> str:
    s = "".join(
        c for c in unicodedata.normalize("NFD", str(s or ""))
        if unicodedata.category(c) != "Mn"
    ).lower()
    s = _PUNCT.sub(" ", s)
    return _SPACES.sub(" ", s).strip()


def slug(s: str) -> str:
    return normalize(s).replace(" ", "-")


# Estructuras derivadas
BARRIOS = [
    {"id": slug(b), "name": b, "district": d}
    for d, b, _ in _BARRIOS
]
DISTRICT_OF = {b["name"]: b["district"] for b in BARRIOS}
BARRIOS_BY_DISTRICT = {d: [b["name"] for b in BARRIOS if b["district"] == d] for d in DISTRICTS}


def _build_aliases():
    out = []  # (alias_normalizado, zona, distrito, barrio_o_None)
    for district, barrio, extra in _BARRIOS:
        names = [] if barrio in _BARRIO_ONLY_BY_FULL_NAME else [barrio]
        for alias in names + extra:
            out.append((normalize(alias), barrio, district, barrio))
    for district, aliases in _DISTRICT_ALIASES.items():
        for alias in aliases + [district]:
            out.append((normalize(alias), district, district, None))
    # Mas largo primero: gana el mas especifico.
    out.sort(key=lambda t: len(t[0]), reverse=True)
    return [(re.compile(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])"), z, d, b)
            for a, z, d, b in out if a]


_ALIASES = _build_aliases()


_STREET_RE = re.compile(
    r"\b(?:carrer|calle|c/|avinguda|avenida|avda\.?|passeig|paseo|plaça|plaza|travessera|ronda|rambla|gran via)\s+"
    r"(?:de la |del |de l'|de |d')?[^,\d\n]{1,50}", re.I)


def _without_streets(text: str) -> str:
    """Saca los nombres de calle ("Carrer de Sant Antoni Maria Claret" no es el barrio Sant Antoni)."""
    return _STREET_RE.sub(" ", str(text or ""))


def find_zone(text: str):
    """Devuelve (zona, distrito, barrio) o None.
    zona = nombre del barrio, o del distrito si el texto no dice el barrio.
    barrio es None cuando solo se pudo determinar el distrito.
    Primero se busca sin los nombres de calle; si asi no aparece nada, se busca en el texto completo."""
    cleaned = _without_streets(text)
    if cleaned != str(text or ""):
        found = _find_zone(cleaned)
        if found:
            return found
    return _find_zone(text)


def _find_zone(text: str):
    norm = normalize(text)
    if not norm:
        return None
    if any(bad in norm for bad in _NOT_BARCELONA):
        return None
    for rx, zone, district, barrio in _ALIASES:
        if rx.search(norm):
            return zone, district, barrio
    return None


def locate(zone: str):
    """Dado el nombre de zona guardado en un anuncio, devuelve (distrito, barrio)."""
    if zone in DISTRICT_OF:
        return DISTRICT_OF[zone], zone
    if zone in BARRIOS_BY_DISTRICT:
        return zone, None
    return None, None
