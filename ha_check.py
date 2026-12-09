import requests, collections
from config import REQUEST_HEADERS
from sources.fotocasa import URL, _page_items, parse_item
from quality import classify
n = collections.Counter(); shown = 0
for page in range(1, 6):
    items = _page_items(requests.get(URL + (f"/{page}" if page > 1 else "") + "?sortType=publicationDate", headers=REQUEST_HEADERS, timeout=30).text)
    for it in items:
        if (it.get("clientAlias") or "") != "HOUSINGANYWHERE": continue
        l = parse_item(it); classify(l)
        n[(l["hidden_reason"], bool(it.get("isTemporaryRental")))] += 1
        if shown < 4:
            shown += 1
            print(it["rawPrice"], it.get("dynamicFeatures"), "|", (it.get("description") or "")[:260].replace("\n", " "), "|", l["hidden_reason"])
print("por (hidden, temporal):", dict(n))
