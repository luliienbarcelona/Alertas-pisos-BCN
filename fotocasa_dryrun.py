"""Prueba en seco de los lectores de portales (Fotocasa y pisos.com): no guarda nada."""
from collections import Counter
from quality import classify
from sources import fotocasa, pisoscom

for name, mod in (("Fotocasa", fotocasa), ("pisos.com", pisoscom)):
    print(f"\n######## {name}")
    ls = mod.scrape_all_zones(pages=2)
    for l in ls:
        classify(l)
    print("leidos:", len(ls), "| hidden:", dict(Counter(l["hidden_reason"] for l in ls)))
    print("con m2:", sum(1 for l in ls if l.get("m2")), "| con hab:", sum(1 for l in ls if l.get("beds") is not None),
          "| barrio=distrito/None:", sum(1 for l in ls if not l.get("barrio")))
    for l in ls[:6]:
        print(f" - {l['price']:.0f}€ {l['m2']}m2 {l['beds']}hab | {l.get('barrio')} | {l['hidden_reason']} | {l['title'][:90]}\n   {l['url']}")
