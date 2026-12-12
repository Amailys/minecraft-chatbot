"""Clean the raw wiki pages and cut them into chunks (data/processed/chunks.jsonl)."""
import json
import random
from collections import Counter

from minecraft_chatbot import config
from minecraft_chatbot.corpus.clean import clean_text
from minecraft_chatbot.corpus.sections import split_flat, keep_sections, group_level2

MAX_CHARS = 2000
MIN_CHARS = 200     # a last piece shorter than this is merged into the previous one
MIN_PIECE = 30      # a subsection shorter than this is ignored (empty shell)
OUT = config.CHUNKS_PATH


def clean_title(t):
    """Strip wiki markup from a title: ''Java Edition'' -> Java Edition."""
    return clean_text(t, tables=False).replace("\n", " ").strip()


def strip_heading(level, text):
    """Remove the '== X ==' heading line (the "Page > Section" prefix replaces it)."""
    if level == 0:
        return text
    parts = text.split("\n", 1)
    return parts[1] if len(parts) > 1 else ""


def pack(units, max_chars, sep):
    """Group consecutive pieces without exceeding max_chars."""
    out, cur = [], ""
    for u in units:
        if not cur:
            cur = u
        elif len(cur) + len(sep) + len(u) <= max_chars:
            cur += sep + u
        else:
            out.append(cur)
            cur = u
    if cur:
        out.append(cur)
    return out


def split_lines(para, max_chars):
    """Oversized paragraph (e.g. a big table): split it by lines."""
    lines = []
    for line in para.split("\n"):
        while len(line) > max_chars:          # giant line: hard cut
            lines.append(line[:max_chars])
            line = line[max_chars:]
        lines.append(line)
    return pack(lines, max_chars, "\n")


def split_text(text, max_chars):
    """Split an oversized text at paragraphs, then at lines if needed."""
    units = []
    for para in text.split("\n\n"):
        if len(para) <= max_chars:
            units.append(para)
        else:
            units.extend(split_lines(para, max_chars))
    return pack(units, max_chars, "\n\n")


def build_pieces(members):
    """A piece = (path [group, subsection, ...], cleaned text)."""
    stack, pieces = [], []
    for level, title, text in members:
        stack = [s for s in stack if s[0] < level]
        stack.append((level, clean_title(title)))
        body = clean_text(strip_heading(level, text))
        if len(body) >= MIN_PIECE:
            pieces.append(([t for _, t in stack], body))
    return pieces


def group_chunks(pieces):
    """Return a list of (text, [included subsections])."""
    items = []   # (subsection or '', rendered text)
    for path, body in pieces:
        sub = " > ".join(path[1:])
        head = f"[{sub}]\n" if sub else ""
        if len(head) + len(body) <= MAX_CHARS:
            items.append((sub, head + body))
        else:
            for part in split_text(body, MAX_CHARS - len(head)):
                items.append((sub, head + part))

    chunks, cur, subs = [], "", []
    for sub, rendered in items:
        if not cur:
            cur, subs = rendered, ([sub] if sub else [])
        elif len(cur) + 2 + len(rendered) <= MAX_CHARS:
            cur += "\n\n" + rendered
            if sub and sub not in subs:
                subs.append(sub)
        else:
            chunks.append((cur, subs))
            cur, subs = rendered, ([sub] if sub else [])
    if cur:
        chunks.append((cur, subs))

    # Last chunk too small: merge it into the previous one (25% tolerance)
    if len(chunks) > 1 and len(chunks[-1][0]) < MIN_CHARS:
        last, last_subs = chunks.pop()
        prev, prev_subs = chunks[-1]
        if len(prev) + 2 + len(last) <= MAX_CHARS * 1.25:
            chunks[-1] = (prev + "\n\n" + last,
                          prev_subs + [s for s in last_subs if s not in prev_subs])
        else:
            chunks.append((last, last_subs))
    return chunks


def main(argv=None):
    records = []
    for f in sorted(config.RAW_PAGES_DIR.glob("*.json")):
        page = json.loads(f.read_text(encoding="utf-8"))
        title = page["title"]
        slug = title.replace(" ", "_").replace("/", "_")
        url = "https://minecraft.wiki/w/" + title.replace(" ", "_")
        n = 0
        for gtitle, members in group_level2(keep_sections(split_flat(page["wikitext"]))):
            gname = clean_title(gtitle)
            for body, subs in group_chunks(build_pieces(members)):
                n += 1
                records.append({
                    "id": f"{slug}-{n:03d}",
                    "page": title,
                    "revid": page["revid"],
                    "url": url,
                    "section": gname,
                    "subsections": subs,
                    "text": f"{title} > {gname}\n{body}",
                })

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    # Report
    sizes = sorted(len(r["text"]) for r in records)
    n = len(sizes)
    print("chunks:", n, "| pages:", len({r["page"] for r in records}))
    print("size - min:", sizes[0], "| p10:", sizes[int(n * .1)], "| median:", sizes[n // 2],
          "| p90:", sizes[int(n * .9)], "| max:", sizes[-1])
    print("chunks < 200 chars:", sum(1 for s in sizes if s < 200),
          "| > 2000 chars:", sum(1 for s in sizes if s > 2000))
    print("most frequent sections:", Counter(r["section"] for r in records).most_common(8))
    print("pages with the most chunks:", Counter(r["page"] for r in records).most_common(6))

    print("=" * 20, "Villager: chunk list")
    for r in records:
        if r["page"] == "Villager":
            print(f"{len(r['text']):>6}  {r['id']}  {r['section']}  {r['subsections'][:3]}")

    print("=" * 20, "Zombie: one full chunk (Drops)")
    for r in records:
        if r["page"] == "Zombie" and r["section"] == "Drops":
            print(r["text"][:1500])
            break

    print("=" * 20, "4 random chunks")
    random.seed(0)
    for r in random.sample(records, 4):
        print("-" * 20, r["id"], f"({len(r['text'])} chars)")
        print(r["text"][:600])


if __name__ == "__main__":
    main()
