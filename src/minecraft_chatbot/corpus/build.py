"""Download the wiki pages listed in scope.py (cached) and save them as raw JSON files."""
import json

import mwparserfromhell

from minecraft_chatbot import config
from minecraft_chatbot.corpus.scope import build_scope
from minecraft_chatbot.corpus.wiki_api import fetch_page


def main(argv=None):
    raw_dir = config.RAW_PAGES_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)

    stats = []
    for title in build_scope():
        page = fetch_page(title)
        slug = page["title"].replace(" ", "_").replace("/", "_")
        (raw_dir / f"{slug}.json").write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
        code = mwparserfromhell.parse(page["wikitext"])
        n_sections = len([h for h in code.filter_headings() if h.level == 2])
        stats.append((page["title"], len(page["wikitext"]), n_sections))

    stats.sort(key=lambda s: s[1])
    print("10 smallest:", stats[:10])
    print("10 largest:", stats[-10:])
    print("total pages:", len(stats))


if __name__ == "__main__":
    main()
