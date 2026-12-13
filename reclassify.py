# -*- coding: utf-8 -*-
"""Vuelve a aplicar el control de calidad a TODOS los anuncios ya guardados (por ejemplo despues de
mejorar las reglas) y actualiza hidden_reason donde cambia. No borra nada: solo oculta o vuelve a mostrar."""
import collections
import os

from db import SupabaseDB
from quality import classify


RESTORE_SHORT_TERM_URLS = ['https://thinkspain.com/es/alquiler-viviendas/8695831', 'https://thinkspain.com/es/alquiler-viviendas/8697216', 'https://thinkspain.com/es/alquiler-viviendas/8697568', 'https://thinkspain.com/es/alquiler-viviendas/9616142', 'https://thinkspain.com/es/alquiler-viviendas/9807449', 'https://www.aproperties.es/barcelona/diagonal-mar/atico-de-200-m2-con-terraza-aparcamiento-piscina-y-sea-views-en-alquiler-en-diagonal-mar-barcelona', 'https://www.aproperties.es/barcelona/eixample-dreta/piso-de-128-m2-con-terraza-aparcamiento-piscina-y-vistas-en-alquiler-en-eixample-dreta-barcelona', 'https://www.aproperties.es/barcelona/eixample-dreta/piso-de-150-m2-con-terraza-aparcamiento-piscina-y-sea-views-en-alquiler-en-eixample-dreta-barcelona', 'https://www.aproperties.es/barcelona/eixample-dreta/piso-de-178-m2-en-alquiler-en-eixample-dreta-barcelona', 'https://www.aproperties.es/barcelona/eixample-dreta/piso-de-208-m2-con-terraza-y-vistas-en-alquiler-en-eixample-dreta-barcelona', 'https://www.aproperties.es/barcelona/eixample-esquerra/piso-de-625-m2-con-terraza-y-vistas-en-alquiler-en-eixample-esquerra-barcelona', 'https://www.aproperties.es/barcelona/el-gotic/piso-de-125-m2-con-terraza-piscina-y-vistas-en-alquiler-en-el-gotic-barcelona', 'https://www.aproperties.es/barcelona/el-gotic/piso-de-156-m2-con-terraza-en-alquiler-en-el-gotic-barcelona', 'https://www.aproperties.es/barcelona/el-gotic/piso-de-156-m2-con-terraza-piscina-y-vistas-en-alquiler-en-el-gotic-barcelona', 'https://www.aproperties.es/barcelona/el-gotic/piso-de-234-m2-con-terraza-y-vistas-en-alquiler-en-el-gotic-barcelona', 'https://www.aproperties.es/barcelona/el-poblenou/piso-de-30-m2-con-terraza-piscina-y-sea-views-en-alquiler-en-el-poblenou-barcelona', 'https://www.aproperties.es/barcelona/vila-de-gracia/piso-de-190-m2-con-terraza-y-vistas-en-alquiler-en-vila-de-gracia-barcelona', 'https://www.aproperties.es/barcelona/vila-de-gracia/piso-de-230-m2-con-terraza-y-vistas-en-alquiler-en-vila-de-gracia-barcelona']


def main():
    db = SupabaseDB(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    rows, start = [], 0
    while True:
        page = db._req("GET", "listings", {"select": "key,source,url,title,zone,barrio,price,m2,beds,hidden_reason,first_seen_at",
                                           "order": "key", "limit": "1000", "offset": str(start)})
        rows += page
        if len(page) < 1000:
            break
        start += 1000
    changes = collections.Counter()
    # Corrige un error de la primera pasada: estos anuncios eran de corta estancia (dato que no se guarda
    # en la base y por eso no se puede recalcular) y quedaron visibles.
    for u in RESTORE_SHORT_TERM_URLS:
        db._req("PATCH", "listings", {"url": f"eq.{u}", "hidden_reason": "is.null"}, {"hidden_reason": "short_term"},
                prefer="return=minimal")
    for r in rows:
        old = r.get("hidden_reason")
        new = classify(dict(r)).get("hidden_reason")
        if r.get("url") in RESTORE_SHORT_TERM_URLS:
            continue
        # Solo se OCULTAN anuncios que estaban visibles (o se corrige un "room" mal puesto). Nunca se destapa
        # lo que otra regla ya habia ocultado: algunos motivos (corta estancia) no se pueden recalcular.
        if not ((old is None and new is not None) or (old == "room" and new is None)):
            continue
        if new != old:
            db._req("PATCH", "listings", {"key": f"eq.{r['key']}"}, {"hidden_reason": new}, prefer="return=minimal")
            changes[f"{old} -> {new}"] += 1
            r["hidden_reason"] = new
            print(f"  {old} -> {new} | {r.get('source')} | {(r.get('title') or '')[:60]} | {r.get('url')}")
    # gemelos: el mismo piso publicado por dos fuentes. Se queda el que se vio primero y el otro se oculta.
    from twins import is_twin
    keep = []
    for r in sorted((x for x in rows if not x.get("hidden_reason")), key=lambda x: x.get("first_seen_at") or ""):
        if any(is_twin(r, k) for k in keep):
            db._req("PATCH", "listings", {"key": f"eq.{r['key']}"}, {"hidden_reason": "duplicate"}, prefer="return=minimal")
            changes["None -> duplicate"] += 1
            print(f"  gemelo oculto | {r.get('source')} | {r.get('price')} € {r.get('m2')} m2 | {r.get('url')}")
        else:
            keep.append(r)
    # fichas calcadas repetidas en barrios distintos (anuncios falsos)
    from scam_pattern import firma, firmas_sospechosas
    vivos = [x for x in rows if not x.get("hidden_reason")]
    sosp = firmas_sospechosas(vivos)
    for r in vivos:
        if firma(r) in sosp:
            db._req("PATCH", "listings", {"key": f"eq.{r['key']}"}, {"hidden_reason": "suspicious_pattern"}, prefer="return=minimal")
            changes["None -> suspicious_pattern"] += 1
            print(f"  ficha repetida oculta | {r.get('source')} | {r.get('price')} € {r.get('m2')} m2 | {r.get('barrio')} | {r.get('url')}")
    print(f"\n[reclasificar] revisados: {len(rows)} | cambiados: {sum(changes.values())} | detalle: {dict(changes)}")


if __name__ == "__main__":
    main()
