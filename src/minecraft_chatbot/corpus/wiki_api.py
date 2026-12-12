import hashlib
import json
import os
import time

import requests

from minecraft_chatbot import config

API_URL = "https://minecraft.wiki/api.php"


CONTACT = os.environ.get("MC_RAG_CONTACT", "https://github.com/Amailys/minecraft-chatbot")
HEADERS = {"User-Agent": f"mc-rag-learning-project/0.1 ({CONTACT})"}

CACHE_DIR = config.API_CACHE_DIR
MIN_DELAY = 0.5  # seconds between two real requests
_last_call = 0.0

def api_get(params):
    global _last_call
    params = {**params, "format": "json", "formatversion": 2}
    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{key}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    wait = MIN_DELAY - (time.monotonic() - _last_call)
    if wait > 0:
        time.sleep(wait)
    r = requests.get(API_URL, params=params, headers=HEADERS, timeout=30)
    _last_call = time.monotonic()
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    cache_file.write_text(json.dumps(data), encoding="utf-8")
    return data


def category_members(category, namespace=0):
    titles = []
    params = {
        "action": "query",
        "list": "categorymembers",
        "cmtitle": category,
        "cmlimit": "max",
        "cmnamespace": namespace,
        "cmtype": "page",
    }
    while True:
        data = api_get(params)
        titles += [m["title"] for m in data["query"]["categorymembers"]]
        if "continue" not in data:
            break
        params.update(data["continue"])
    return titles

def get_wikitext(title):
    return api_get({"action": "parse", "page": title,
                    "prop": "wikitext", "redirects": 1})["parse"]["wikitext"]


def expand(text):
    data = api_get({"action": "expandtemplates", "text": text, "prop": "wikitext"})
    return data["expandtemplates"]["wikitext"]

def check_titles(titles):
    """Return {title: ('ok'|'redirect'|'missing', final_title)}."""
    result = {}
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        data = api_get({"action": "query", "titles": "|".join(batch), "redirects": 1})
        q = data["query"]
        redirects = {r["from"]: r["to"] for r in q.get("redirects", [])}
        missing = {p["title"] for p in q["pages"] if p.get("missing")}
        for t in batch:
            final = redirects.get(t, t)
            if final in missing:
                result[t] = ("missing", final)
            elif t in redirects:
                result[t] = ("redirect", final)
            else:
                result[t] = ("ok", final)
    return result


def fetch_page(title):
    data = api_get({"action": "parse", "page": title,
                    "prop": "wikitext|revid", "redirects": 1})["parse"]
    return {"title": data["title"], "revid": data["revid"],
            "wikitext": data["wikitext"]}