import re
import mwparserfromhell
from minecraft_chatbot.corpus.wiki_api import expand

KEEP_RAW = set()

EDITIONS = {"je": "Java Edition", "java": "Java Edition",
            "be": "Bedrock Edition", "bedrock": "Bedrock Edition"}

SHOW_ARG1 = {"blocklink", "entitylink", "itemlink", "biomelink", "envlink",
             "effectlink", "control", "ctrl", "cd"}

SPRITES = {"blocksprite", "itemsprite", "entitysprite"}

# Templates whose rendering is a plain number (computed by the wiki)
EXPAND_TEMPLATES = {"convert", "hardness values", "breaking time"}

# Templates that produce table rows: expanded BEFORE the tables are parsed
PRE_EXPAND = {"enchantlevelstablerow"}

CONTAINERS = {"columns-list"}
CONTAINER_IGNORED_KEYS = {"colwidth", "cols", "class", "style"}

INFOBOX_FAMILIES = {"infobox item", "infobox block", "infobox entity"}
INFOBOX_LABELS = {
    "othernames": "Other names",
    "description": "Description",
    "mobtype": "Mob type",
    "behavior": "Behavior",
    "health": "Health",
    "armor": "Armor",
    "armortoughness": "Armor toughness",
    "damage": "Attack damage",
    "attackdamage": "Attack damage",
    "attackspeed": "Attack speed",
    "attackrange": "Attack range",
    "sweepdamage": "Sweeping damage",
    "projectiledamage": "Projectile damage",
    "chargetime": "Charge time",
    "inaccuracy": "Inaccuracy",
    "firerate": "Fire rate",
    "usecooldown": "Use cooldown",
    "speed": "Speed",
    "knockbackresistance": "Knockback resistance",
    "size": "Size",
    "durability": "Durability",
    "enchantability": "Enchantability",
    "miningefficiency": "Mining efficiency",
    "miningefficiencyweapon": "Mining efficiency (as a weapon)",
    "mininglevel": "Mining level",
    "tool": "Tool",
    "hardness": "Hardness",
    "transparent": "Transparent",
    "light": "Light",
    "flammable": "Flammable",
    "lavasusceptible": "Lava susceptible",
    "waterloggable": "Waterloggable",
    "renewable": "Renewable",
    "stackable": "Stackable",
    "rarity": "Rarity",
    "usableitems": "Usable items",
    "equipment": "Equipment",
    "spawn": "Spawns",
}

REF_RE = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", re.DOTALL | re.IGNORECASE)
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
HTML_RE = re.compile(
    r"</?(?:abbr|small|sup|sub|span|div|code|nowiki|center|big|hr|samp)\b[^>]*/?>",
    re.IGNORECASE)
ARMOR_DUP_RE = re.compile(r"\b(armor points)(\s+armor points)+", re.IGNORECASE)
IN_RE = re.compile(r"(?<=[a-z,] )In (?=(?:Java|Bedrock) Edition)")
GRID_RE = re.compile(r"^[abc][123]$")
QTY_RE = re.compile(r"^(.*?),\s*(\d+)$")

GALLERY_RE = re.compile(r"<gallery\b[^>]*>(.*?)</gallery>", re.DOTALL | re.IGNORECASE)
GAL_FILE_RE = re.compile(r"^\s*(?:File:|Image:)?[^|\n]+\.(?:png|gif|jpe?g|webp|svg)\s*\|?",
                         re.IGNORECASE)
GAL_MIN_CHARS = 15      # caption kept if it has at least 15 characters outside templates

TABLE_START = re.compile(r"(?m)^[ \t:]*\{\|")
TABLE_END = re.compile(r"(?m)^[ \t]*\|\}")
CELL_ATTR_RE = re.compile(
    r'^\s*(?:(?:rowspan|colspan|style|class|scope|width|align|valign|data-sort-value)'
    r'\s*=\s*(?:"[^"]*"|[^\s|]*)\s*)+\|(?!\|)')
SPAN_RE = re.compile(r'(rowspan|colspan)\s*=\s*"?(\d+)"?', re.IGNORECASE)


def edition(value):
    v = str(value).strip()
    return EDITIONS.get(v.lower(), v)


# Recipe helpers

def split_alts(s):
    """'Coal; Charcoal' -> ['Coal', 'Charcoal']. Strips the '{...}' braces."""
    return [x.strip().strip("{}").strip() for x in s.split(";") if x.strip()]


def fmt_alts(alts):
    """One option -> as is; several -> '(A / B)'."""
    return alts[0] if len(alts) == 1 else "(" + " / ".join(alts) + ")"


def fmt_result(item):
    """'Coal,9' -> '9 Coal'. Without a written quantity, keep the name alone."""
    m = QTY_RE.match(item.strip())
    return f"{m.group(2)} {m.group(1).strip()}" if m else item.strip()


def split_params(t):
    """Return (dict of named parameters in lowercase, list of positional ones)."""
    named, positional = {}, []
    for p in t.params:
        val = str(p.value).strip()
        if p.showkey:
            named[str(p.name).strip().lower()] = val
        else:
            positional.append(val)
    return named, positional


def variants(alts, outs, label):
    """Several results + a list of the same length: pair them by position
    (assumption, checked on Bed and Smithing); otherwise a single line."""
    n = len(outs)
    if n > 1 and any(len(a) == n for a in alts):
        lines = [f"{label} ({n} variants):"]
        for i in range(n):
            ing = " + ".join(a[i] if len(a) == n else fmt_alts(a) for a in alts)
            lines.append(f"{ing} -> {outs[i]}")
        return lines
    return [f"{label}: " + " + ".join(fmt_alts(a) for a in alts)
            + " -> " + fmt_alts(outs)]


def convert_crafting(t):
    named, positional = split_params(t)
    outs = split_alts(named.get("output", ""))
    cells = {k: v for k, v in named.items() if GRID_RE.match(k) and v}

    if cells:
        cols = [ord(k[0]) - ord("a") for k in cells]
        rows = [int(k[1]) - 1 for k in cells]
        c0, c1, r0, r1 = min(cols), max(cols), min(rows), max(rows)
        lines = [f"Crafting recipe (shaped, {c1 - c0 + 1} wide x {r1 - r0 + 1} tall):"]
        for r in range(r0, r1 + 1):
            row = [fmt_alts(split_alts(cells[f"{'abc'[c]}{r + 1}"]))
                   if f"{'abc'[c]}{r + 1}" in cells else "-"
                   for c in range(c0, c1 + 1)]
            lines.append(" | ".join(row))
        lines.append("Result: " + fmt_alts([fmt_result(o) for o in outs]))
    else:
        alts = [split_alts(x) for x in positional if x]
        n = len(outs)
        if n > 1 and any(len(a) == n for a in alts):
            lines = [f"Crafting recipes (shapeless, {n} variants):"]
            for i in range(n):
                ing = " + ".join(a[i] if len(a) == n else fmt_alts(a) for a in alts)
                lines.append(f"{ing} -> {fmt_result(outs[i])}")
        else:
            lines = ["Crafting recipe (shapeless): " + " + ".join(fmt_alts(a) for a in alts),
                     "Result: " + fmt_alts([fmt_result(o) for o in outs])]

    if named.get("showdescription") and named.get("description"):
        lines.append(f"Note: {named['description']}")
    return "\n" + "\n".join(lines) + "\n"


def convert_smelting(t):
    """Positional: input, output, experience (decimal comma)."""
    named, pos = split_params(t)
    if len(pos) < 2:
        return ""
    s = f"Smelting recipe: {fmt_alts(split_alts(pos[0]))} -> {fmt_alts(split_alts(pos[1]))}"
    if len(pos) > 2 and pos[2]:
        s += f" (experience: {pos[2].replace(',', '.')})"
    return "\n" + s + "\n"


def convert_smithing(t):
    """Positional: template, base, addition, result."""
    named, pos = split_params(t)
    if len(pos) < 4:
        return ""
    alts = [split_alts(x) for x in pos[:3]]
    lines = variants(alts, split_alts(pos[3]), "Smithing recipe")
    if named.get("showdescription") and named.get("description"):
        lines.append(f"Note: {named['description']}")
    return "\n" + "\n".join(lines) + "\n"


def convert_repairing(t):
    """Positional: damaged item, material (alternatives separated by ';'), result.
    The wiki rendering mentions the anvil, not the grindstone."""
    named, pos = split_params(t)
    if len(pos) < 3:
        return ""
    alts = [split_alts(pos[0]), split_alts(pos[1])]
    return "\n" + "\n".join(
        variants(alts, split_alts(pos[2]), "Repairing recipe (anvil)")) + "\n"


def convert_infobox(t):
    """Whitelisted parameters -> 'Key facts:'. Images and captions are ignored."""
    named, _ = split_params(t)
    lines = ["Key facts:"]
    for key, label in INFOBOX_LABELS.items():
        val = named.get(key, "").strip()
        if not val:
            continue
        if key == "armor" and val.isdigit():      # bare number in the infobox = armor points
            val += " armor points"
        lines.append(f"- {label}:\n{val}" if "\n" in val else f"- {label}: {val}")
    return "\n" + "\n".join(lines) + "\n"


# `notes=` labels of {{DropLine}}: the wiki turns them into sentences at render time
# (Lua module), so they are not in the wikitext. We translate them here, using the
# wording of the wiki footnotes (checked on Cow, Zombie, Ghast, Creeper and Spider).
DROP_NOTES = {
    "burn": "only when on fire or killed with a weapon enchanted with Fire Aspect",
    "not_burn": "only when not on fire and not killed with a weapon enchanted with Fire Aspect",
    "player": "only when killed by a player",
    "player_or_pet": "only when killed by a player or a tamed wolf",
    "charged_creeper": "only when killed by a charged creeper",
    "killed_by_skeleton": "only when killed by a skeleton, stray, bogged or parched (in Java Edition also a wither skeleton)",
    "random_disc": "the disc is randomly selected from 13, cat, blocks, chirp, far, mall, mellohi, stal, strad, ward, 11, and wait",
    "chicken_jockey": "only if it is a baby and is riding a chicken",
    "zombie_horseman": "only if riding a zombie horse (Java Edition) or spawned as a zombie horseman (Bedrock Edition)",
    "player_fireball": "only when killed by a player-deflected fireball",
}


def drop_condition(raw):
    """'player_or_pet,je_not_burn' -> 'only when killed by a player or a tamed wolf;
    Java Edition: only when not on fire and not killed with ...'. Unknown labels are kept as text."""
    out = []
    for tok in (x.strip() for x in raw.split(",") if x.strip()):
        prefix = ""
        if tok.startswith("je_"):
            tok, prefix = tok[3:], "Java Edition: "
        elif tok.startswith("be_"):
            tok, prefix = tok[3:], "Bedrock Edition: "
        out.append(prefix + DROP_NOTES.get(tok, tok.replace("_", " ")))
    return "; ".join(out)


def convert_droptable(t):
    """Keep the drop lines; the legend (notes=) becomes 'Conditions:'."""
    parts, legend = [], []
    for p in t.params:
        key = str(p.name).strip().lower()
        if p.showkey and key in CONTAINER_IGNORED_KEYS:
            continue
        if p.showkey and key == "notes":
            for line in str(p.value).splitlines():
                if "=>" in line:
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    base, _, suffix = k.rpartition(".")
                    if base and suffix.lower() in EDITIONS:
                        k = f"{base} ({EDITIONS[suffix.lower()]})"
                    legend.append(f"{k.replace('_', ' ')}: {v.strip()}")
            continue
        parts.append(str(p.value).strip())
    text = "\n".join(x for x in parts if x)
    if legend:
        text += "\nConditions:\n" + "\n".join("* " + x for x in legend)
    return text


# <gallery> blocks 

def convert_galleries(text):
    """Remove file names; keep captions that are long enough
    (captions that are only an edition template are dropped)."""
    def repl(m):
        caps = []
        for line in m.group(1).splitlines():
            cap = GAL_FILE_RE.sub("", line, count=1).strip()
            if len(re.sub(r"\{\{[^{}]*\}\}", "", cap).strip()) >= GAL_MIN_CHARS:
                caps.append(cap)
        return "\n" + "\n".join(caps) + "\n" if caps else ""
    return GALLERY_RE.sub(repl, text)


# Tables {| ... |} 

PRE_EXPAND_RE = re.compile(r"\{\{\s*EnchantlevelsTableRow\b[^{}]*\}\}", re.IGNORECASE)


def pre_expand(text):
    """Replace each {{EnchantlevelsTableRow ...}} with its rendering (table rows).
    A regex rather than the parser: templates inside a table are not top-level."""
    return PRE_EXPAND_RE.sub(lambda m: "\n" + expand(m.group(0)).strip() + "\n", text)


def table_spans(text):
    """Positions (start, end) of the top-level tables."""
    events = sorted([(m.start(), "s") for m in TABLE_START.finditer(text)] +
                    [(m.end(), "e") for m in TABLE_END.finditer(text)])
    spans, depth, start = [], 0, 0
    for pos, kind in events:
        if kind == "s":
            if depth == 0:
                start = pos
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                spans.append((start, pos))
    return spans


def split_cells(body):
    """Split a row on '||' or '!!', but not inside {{...}} / [[...]]."""
    parts, depth, i, last = [], 0, 0, 0
    while i < len(body):
        if body.startswith(("{{", "[["), i):
            depth += 1
            i += 2
        elif body.startswith(("}}", "]]"), i):
            depth -= 1
            i += 2
        elif depth <= 0 and body.startswith(("||", "!!"), i):
            parts.append(body[last:i])
            i += 2
            last = i
        else:
            i += 1
    parts.append(body[last:])
    return parts


SPAN_LEAD_RE = re.compile(
    r'^\s*((?:(?:rowspan|colspan)\s*=\s*"?\d+"?\s*)+)(.*)$',
    re.DOTALL | re.IGNORECASE)


def parse_cell(part):
    """'rowspan=4 |1' -> (4, 1, '1'). Also handles 'colspan=2 {{tc|..}}' (attribute
    glued to the content, no '|'). Returns (rowspan, colspan, raw content)."""
    m = CELL_ATTR_RE.match(part)
    if m:
        attrs, content = part[:m.end()], part[m.end():]
    else:
        m2 = SPAN_LEAD_RE.match(part)
        if m2:
            attrs, content = m2.group(1), m2.group(2)
        else:
            attrs, content = "", part
    rs = cs = 1
    for key, val in SPAN_RE.findall(attrs):
        if key.lower() == "rowspan":
            rs = max(1, int(val))
        else:
            cs = max(1, int(val))
    return rs, cs, content.strip()


def build_labels(block):
    """block: consecutive header rows (lists of texts).
    A row whose cells are all identical (colspan over the full width) is a title;
    the other rows are combined column by column."""
    titles, label_rows = [], []
    for vals in block:
        if len(vals) > 1 and vals[0] and len(set(vals)) == 1:
            titles.append(vals[0])
        else:
            label_rows.append(vals)
    width = max((len(v) for v in label_rows), default=0)
    labels = []
    for c in range(width):
        parts = []
        for v in label_rows:
            if c < len(v) and v[c] and v[c] not in parts:
                parts.append(v[c])
        labels.append(" - ".join(parts))
    return labels, titles


def format_row(vals, labels):
    if labels and len(vals) == len(labels):
        return " | ".join(f"{l}: {v}" if l else v for l, v in zip(labels, vals) if v)
    return " | ".join(v for v in vals if v)


def table_to_text(tb, dropped):
    """Build a grid (rowspan carried over to the next rows, header colspan repeated),
    then write each row as 'Header: value | ...'."""
    raw_rows, current, caption = [], [], ""

    def flush():
        nonlocal current
        if current:
            raw_rows.append(current)
        current = []

    for line in tb.splitlines()[1:]:
        s = line.strip()
        if s.startswith("|}"):
            break
        if s.startswith("|-"):
            flush()
            continue
        if s.startswith("|+"):
            caption = clean_text(s[2:], dropped, tables=False)
            continue
        if s.startswith("!") or s.startswith("|") or s.lower().startswith("{{tc"):
            header = s.startswith("!")
            body = s[1:] if (header or s.startswith("|")) else s
            for part in split_cells(body):
                rs, cs, content = parse_cell(part)
                current.append([header, rs, cs, content])
        elif current:                       # continuation of a multi-line cell
            current[-1][3] += " " + s
    flush()

    pending = {}      # column -> [remaining rows, is_header, text]
    grid = []
    for cells in raw_rows:
        queue, row, col = list(cells), [], 0
        while queue or any(c >= col and v[0] > 0 for c, v in pending.items()):
            if col in pending and pending[col][0] > 0:
                pending[col][0] -= 1
                row.append((pending[col][1], pending[col][2]))
                col += 1
                continue
            if not queue:                   # gap before a carried-over cell
                row.append((row[-1][0] if row else False, ""))
                col += 1
                continue
            h, rs, cs, raw = queue.pop(0)
            txt = clean_text(raw, dropped, tables=False).replace("\n", " ").strip()
            for k in range(cs):
                val = txt
                row.append((h, val))
                if rs > 1:
                    pending[col] = [rs - 1, h, val]
                col += 1
        grid.append(row)

    lines, block, labels = [], [], []
    for r in grid:
        if not r:
            continue
        vals = [t for _, t in r]
        if all(h for h, _ in r):
            block.append(vals)
            continue
        if block:
            labels, titles = build_labels(block)
            lines += [f"{t}:" for t in titles]
            block = []
        lines.append(format_row(vals, labels))
    if block and not lines:                 # table made only of header rows
        lines = [" | ".join(x for x in v if x) for v in block]

    head = "Table" + (f": {caption}" if caption else ":")
    return "\n" + "\n".join([head] + lines) + "\n"


def convert_tables(text, dropped):
    out, last = [], 0
    for start, end in table_spans(text):
        out.append(text[last:start])
        out.append(table_to_text(text[start:end], dropped))
        last = end
    out.append(text[last:])
    return "".join(out)


# Templates

def convert_template(t):
    """Return the replacement text, or None if the template must be removed."""
    name = str(t.name).strip().lower()

    def arg(i):
        return str(t.get(str(i)).value).strip() if t.has(str(i)) else ""

    def named(key):
        return str(t.get(key).value).strip() if t.has(key) else ""

    if name == "crafting":
        return convert_crafting(t)
    if name == "smelting":
        return convert_smelting(t)
    if name == "smithing":
        return convert_smithing(t)
    if name == "repairing":
        return convert_repairing(t)
    if name in INFOBOX_FAMILIES:
        return convert_infobox(t)
    if name == "droptable":
        return convert_droptable(t)
    if name in EXPAND_TEMPLATES:
        return expand(str(t)).strip()    # the wiki computes the rendering
    if name in SHOW_ARG1:
        return named("text") or arg(1)
    if name in SPRITES:
        return arg(1).replace("-", " ")
    if name == "slink":                  # assumption: shows the section name
        return arg(2) or arg(1)
    if name == "el":                     # assumption: edition header
        return EDITIONS.get(arg(1).lower(), arg(1))
    if name == "tc":                     # not seen in a real table
        return arg(2) or arg(1).capitalize()
    if name == "note":
        return f" ({arg(1)})" if arg(1) else ""
    if name == "more info":
        return None
    if name in CONTAINERS:
        parts = []
        for p in t.params:
            key = str(p.name).strip().lower()
            if p.showkey and key in CONTAINER_IGNORED_KEYS:
                continue
            parts.append(str(p.value).strip())
        return "\n".join(x for x in parts if x)
    if name == "hp":
        return f"{arg(1)} HP"
    if name == "armor":
        return f"{arg(1)} armor points"
    if name == "hunger":
        return f"{arg(1)} hunger points"
    if name == "xp":
        return f"{arg(1)}–{arg(2)} XP" if arg(2) else f"{arg(1)} XP"
    if name == "frac":
        if arg(3):                       # mixed number, untested
            return f"{arg(1)} {arg(2)}/{arg(3)}"
        return f"{arg(1)}/{arg(2)}"
    if name == "cmd":
        return "/" + arg(1)
    if name == "tooltipsprite":
        return arg(3)
    if name == "jebe":
        return f"Java Edition: {arg(1)}; Bedrock Edition: {arg(2)}"
    if name == "only":
        return f" ({edition(arg(1))} only)"
    if name == "in":
        return f"In {edition(arg(1))}"
    if name in ("je", "be"):
        return EDITIONS[name]
    if name == "upcoming":               # decision: drop these mentions
        return ""
    if name == "exclusive":
        pos = [str(p.value).strip() for p in t.params if not p.showkey]
        return f"({', '.join(edition(x) for x in pos)} exclusive)" if pos else "(exclusive)"
    if name == "drop":
        return "\n* " + (arg(2) or arg(1))
    if name == "dropline":
        s = named("name")
        if named("quantity"):
            s += f": {named('quantity')}"
        if named("lootingquantity"):
            s += f" (looting quantity: {named('lootingquantity')})"
        if named("notes"):
            s += f" ({drop_condition(named('notes'))})"
        return "\n* " + s
    return None


def clean_text(text, dropped=None, tables=True):
    """Clean a piece of wikitext. `dropped` (a Counter) counts the removed
    templates. `tables=False`: used for the content of table cells."""
    text = REF_RE.sub("", text)
    text = COMMENT_RE.sub("", text)
    text = convert_galleries(text)
    if tables:
        text = pre_expand(text)
        text = convert_tables(text, dropped)
    code = mwparserfromhell.parse(text)

    for t in reversed(code.filter_templates()):
        name = str(t.name).strip().lower()
        if name in KEEP_RAW:
            continue
        new = convert_template(t)
        if new is None:
            if dropped is not None:
                dropped[name] += 1
            new = ""
        code.replace(t, new)

    for link in reversed(code.filter_wikilinks()):
        title = str(link.title).strip()
        if title.lower().startswith(("file:", "image:", "category:")):
            code.replace(link, "")
        else:
            label = str(link.text).strip() if link.text else title.lstrip("#")
            code.replace(link, label)

    out = str(code)
    out = HTML_RE.sub("", out)
    out = re.sub(r"'{2,}", "", out)
    out = re.sub(r"<br\s*/?>", "; ", out, flags=re.IGNORECASE)
    out = re.sub(r":[ \t]*;", ":", out)
    out = re.sub(r"(;[ \t]*){2,}", "; ", out)
    out = re.sub(r"[ \t]+;", ";", out)
    out = re.sub(r";[ \t]*(?=\n|$)", "", out)
    out = ARMOR_DUP_RE.sub(r"\1", out)
    out = IN_RE.sub("in ", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()