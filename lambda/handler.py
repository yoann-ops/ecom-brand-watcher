"""
Site / Brand monitor.

Strategy: read the Search API search-state from Next.js __NEXT_DATA__ in the
page HTML (page 0 is already there), then paginate by POSTing directly to
Search API for pages 1..nbPages-1.
"""

import gzip
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Dict, List, Set, Tuple

import boto3

SITE_BASE = os.environ.get("SITE_BASE", "")
PAGE_PATH = os.environ.get("SITE_PAGE_PATH", "")
SEARCH_APP_ID = os.environ.get("SEARCH_APP_ID", "")
SEARCH_API_KEY = os.environ.get("SEARCH_API_KEY", "")
TABLE_NAME = os.environ["DYNAMODB_TABLE"]
SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]
STATE_KEY = os.environ.get("STATE_KEY", "site-brand")
MAX_PAGES = int(os.environ.get("MAX_PAGES", "30"))

dynamodb = boto3.resource("dynamodb")
sns = boto3.client("sns")
table = dynamodb.Table(TABLE_NAME)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


def _read_body(resp) -> bytes:
    body = resp.read()
    enc = resp.headers.get("Content-Encoding", "").lower()
    if enc == "gzip":
        body = gzip.decompress(body)
    elif enc == "deflate":
        body = zlib.decompress(body)
    return body


def fetch_html(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
            "Accept": "text/html,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return _read_body(resp).decode("utf-8", errors="replace")


def search_api(index: str, params: str) -> dict:
    url = f"https://{SEARCH_APP_ID.lower()}-dsn.algolia.net/1/indexes/*/queries"
    body = json.dumps(
        {"requests": [{"indexName": index, "params": params}]}
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Search API-Application-Id": SEARCH_APP_ID,
            "X-Search API-API-Key": SEARCH_API_KEY,
            "Accept-Encoding": "gzip, deflate",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(_read_body(resp).decode("utf-8", errors="replace"))


def state_to_params(state: dict, page: int) -> str:
    p: Dict[str, str] = {
        "page": str(page),
        "hitsPerPage": str(state.get("hitsPerPage") or 72),
        "filters": state.get("filters") or "",
        "query": state.get("query") or "",
    }
    if state.get("ruleContexts"):
        p["ruleContexts"] = json.dumps(state["ruleContexts"])
    if state.get("analyticsTags"):
        p["analyticsTags"] = json.dumps(state["analyticsTags"])
    if state.get("userToken"):
        p["userToken"] = str(state["userToken"])
    if state.get("advancedSyntax") is not None:
        p["advancedSyntax"] = str(bool(state["advancedSyntax"])).lower()
    if state.get("analytics") is not None:
        p["analytics"] = str(bool(state["analytics"])).lower()
    if state.get("clickAnalytics") is not None:
        p["clickAnalytics"] = str(bool(state["clickAnalytics"])).lower()
    if state.get("maxValuesPerFacet"):
        p["maxValuesPerFacet"] = str(state["maxValuesPerFacet"])
    return urllib.parse.urlencode(p)


NEXT_DATA_RE = re.compile(
    r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.+?)</script>',
    re.DOTALL,
)


def parse_next_data(html: str) -> dict:
    m = NEXT_DATA_RE.search(html)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError as e:
        print(f"[WARN] Could not parse __NEXT_DATA__: {e}")
        return {}


def extract_initial(next_data: dict):
    page_props = (next_data.get("props") or {}).get("pageProps") or {}
    server_state = page_props.get("serverState") or {}
    initial_results = server_state.get("initialResults") or {}
    if not initial_results:
        raise RuntimeError("No initialResults in __NEXT_DATA__")
    index_name, blob = next(iter(initial_results.items()))
    state = blob.get("state") or {}
    results_list = blob.get("results") or []
    first = results_list[0] if results_list else {}
    page0_hits = first.get("hits") or []
    nb_hits = first.get("nbHits", 0)
    nb_pages = first.get("nbPages", 1)
    return index_name, state, page0_hits, nb_hits, nb_pages


def crawl_all_products() -> List[dict]:
    initial_url = SITE_BASE + PAGE_PATH
    print(f"[INFO] GET {initial_url}")
    html = fetch_html(initial_url)
    next_data = parse_next_data(html)
    if not next_data:
        raise RuntimeError("No __NEXT_DATA__ in HTML")

    index_name, state, page0_hits, nb_hits, nb_pages = extract_initial(next_data)
    print(
        f"[INFO] index={index_name} nbHits={nb_hits} nbPages={nb_pages} "
        f"hitsPerPage={state.get('hitsPerPage')}"
    )
    print(f"[INFO] Page 0 (HTML): {len(page0_hits)} hits")

    all_hits: List[dict] = list(page0_hits)
    seen_ids: Set[str] = {h["objectID"] for h in page0_hits if h.get("objectID")}

    last_page = min(nb_pages, MAX_PAGES)
    for page_num in range(1, last_page):
        params = state_to_params(state, page_num)
        try:
            data = search_api(index_name, params)
        except urllib.error.HTTPError as e:
            print(f"[ERROR] Search API HTTP {e.code} page {page_num}")
            break
        except urllib.error.URLError as e:
            print(f"[ERROR] Network error page {page_num}: {e}")
            break

        results_list = data.get("results") or []
        result = results_list[0] if results_list else {}
        hits = result.get("hits") or []
        if not hits:
            print(f"[INFO] Page {page_num}: empty - stopping")
            break

        new_hits = [
            h for h in hits
            if h.get("objectID") and h["objectID"] not in seen_ids
        ]
        for h in new_hits:
            seen_ids.add(h["objectID"])
        all_hits.extend(new_hits)

        print(
            f"[INFO] Page {page_num}: {len(hits)} hits "
            f"({len(new_hits)} new, total {len(all_hits)})"
        )

        if not new_hits:
            break

        time.sleep(0.15)

    print(f"[INFO] Total products crawled: {len(all_hits)}")
    return all_hits


def normalize(hit: dict) -> dict:
    pid = str(
        hit.get("objectID")
        or hit.get("woo_id")
        or hit.get("ot_product_id")
        or ""
    )
    name = hit.get("name") or "?"
    brand = hit.get("brand_name") or ""
    if not brand and isinstance(hit.get("brand"), dict):
        brand = hit["brand"].get("name") or ""
    price = hit.get("price")
    regular = hit.get("regular_price")
    discount_pct = None
    if (
        isinstance(price, (int, float))
        and isinstance(regular, (int, float))
        and regular > 0
        and price < regular
    ):
        discount_pct = round(100 * (1 - price / regular))
    slug = hit.get("slug") or ""
    url = f"{SITE_BASE}/p/{slug}" if slug else ""
    return {
        "id": pid,
        "name": str(name),
        "brand": str(brand or ""),
        "price": price,
        "regular_price": regular,
        "discount_pct": discount_pct,
        "url": url,
        "image": hit.get("image") or "",
        "sizes_label": hit.get("available_sizes_label") or "",
    }


def get_seen_ids() -> Set[str]:
    try:
        resp = table.get_item(Key={"key": STATE_KEY})
    except Exception as e:
        print(f"[WARN] DynamoDB get_item failed: {e}")
        return set()
    item = resp.get("Item") or {}
    return set(item.get("seen_ids") or [])


def save_seen_ids(ids: Set[str]) -> None:
    table.put_item(Item={"key": STATE_KEY, "seen_ids": sorted(ids)})


def build_message(new_products: List[dict]) -> Tuple[str, str]:
    n = len(new_products)
    subject = f"[Monitor] {n} nouveau(x) article(s) detecte(s)"
    lines = [
        f"{n} nouveau(x) article(s) detecte(s) :",
        "",
    ]
    for p in new_products[:50]:
        bullet = f"- {p['name']}"
        if isinstance(p["price"], (int, float)):
            bullet += f" - {p['price']:g} EUR"
            if p["regular_price"] and p["discount_pct"]:
                bullet += (
                    f" (au lieu de {p['regular_price']:g} EUR, "
                    f"-{p['discount_pct']}%)"
                )
        if p["sizes_label"]:
            bullet += f" - {p['sizes_label']}"
        lines.append(bullet)
        if p["url"]:
            lines.append(f"  {p['url']}")
    if n > 50:
        lines.append("")
        lines.append(f"... et {n - 50} de plus.")
    lines.append("")
    lines.append(f"Source : {SITE_BASE}{PAGE_PATH}")
    return subject[:100], "\n".join(lines)


def send_alert(new_products: List[dict]) -> None:
    subject, body = build_message(new_products)
    sns.publish(TopicArn=SNS_TOPIC_ARN, Subject=subject, Message=body)


def handler(event, context):
    raw_hits = crawl_all_products()
    if not raw_hits:
        print("[WARN] No products extracted. State NOT updated.")
        return {"status": "no_products", "count": 0}

    products: Dict[str, dict] = {}
    for hit in raw_hits:
        n = normalize(hit)
        if n["id"]:
            products[n["id"]] = n
    print(f"[INFO] Normalized {len(products)} unique products")

    previously_seen = get_seen_ids()
    current_ids = set(products.keys())

    if not previously_seen:
        save_seen_ids(current_ids)
        print(f"[INFO] First run - stored {len(current_ids)} ids, no alert sent.")
        return {"status": "first_run", "count": len(current_ids)}

    new_ids = current_ids - previously_seen
    if new_ids:
        new_products = [products[i] for i in new_ids]
        new_products.sort(key=lambda p: p["name"])
        send_alert(new_products)
        print(f"[INFO] Sent alert for {len(new_products)} new products")
    else:
        print("[INFO] No new products since last run")

    save_seen_ids(current_ids)
    return {"status": "ok", "new": len(new_ids), "total": len(current_ids)}
