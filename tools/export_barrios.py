# -*- coding: utf-8 -*-
"""Genera landing/barrios.js desde barrios.py (la landing no tiene su propia copia a mano).
Uso: python tools/export_barrios.py"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from barrios import DISTRICTS, BARRIOS_BY_DISTRICT  # noqa: E402

# Atajos de la landing: nombres con los que la gente piensa la zona.
PRESETS = [
    {"label": "Poblenou (toda la zona)", "barrios": [
        "El Poblenou", "El Parc i la Llacuna del Poblenou", "La Vila Olímpica del Poblenou",
        "Diagonal Mar i el Front Marítim del Poblenou", "Provençals del Poblenou"]},
    {"label": "El Clot y Camp de l'Arpa", "barrios": ["El Clot", "El Camp de l'Arpa del Clot"]},
    {"label": "Eixample (todo)", "barrios": list(BARRIOS_BY_DISTRICT["Eixample"])},
    {"label": "Gràcia (toda)", "barrios": list(BARRIOS_BY_DISTRICT["Gràcia"])},
    {"label": "Sagrada Família", "barrios": ["La Sagrada Família"]},
    {"label": "Sant Antoni", "barrios": ["Sant Antoni"]},
    {"label": "El Born y la Ribera", "barrios": ["Sant Pere, Santa Caterina i la Ribera"]},
    {"label": "Barceloneta", "barrios": ["La Barceloneta"]},
    {"label": "Poble-sec", "barrios": ["El Poble-sec"]},
]

data = {"districts": [{"name": d, "barrios": BARRIOS_BY_DISTRICT[d]} for d in DISTRICTS], "presets": PRESETS}
out = os.path.join(os.path.dirname(__file__), "..", "landing", "barrios.js")
with open(out, "w", encoding="utf-8") as f:
    f.write("// Generado por tools/export_barrios.py. No editar a mano.\nwindow.BARRIOS = ")
    json.dump(data, f, ensure_ascii=False, indent=1)
    f.write(";\n")
print("ok", out)
