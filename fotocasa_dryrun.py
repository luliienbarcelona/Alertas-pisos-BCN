"""Prueba en seco del lector de Fotocasa: no guarda nada, solo muestra que lee y como lo clasifica."""
from collections import Counter
from quality import classify
from sources import fotocasa

ls = fotocasa.scrape_all_zones(pages=3)
print("leidos:", len(ls))
for l in ls:
    classify(l)
print("hidden_reason:", dict(Counter(l["hidden_reason"] for l in ls)))
print("con m2:", sum(1 for l in ls if l.get("m2")), "| con habitaciones:", sum(1 for l in ls if l.get("beds") is not None),
      "| temporada:", sum(1 for l in ls if l["is_short_term"]), "| silent_new (viejos):", sum(1 for l in ls if l["silent_new"]),
      "| sin barrio:", sum(1 for l in ls if not l.get("barrio")))
print("barrios:", dict(Counter(l.get("barrio") for l in ls).most_common(8)))
for l in ls[:8]:
    print(f" - {l['price']:.0f}€ {l['m2']}m2 {l['beds']}hab | {l.get('barrio')} | {l['hidden_reason']} | silent={l['silent_new']} | {l['title'][:70]}\n   {l['url']}")
