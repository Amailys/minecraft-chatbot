import mwparserfromhell

EXCLUDED = {s.lower() for s in [
    "History", "Issues", "Trivia", "Gallery", "Navigation", "Sounds", "Videos",
    "References", "External links", "Achievements", "Advancements", "Notes",
    "See also", "Development", "Data values",
]}


def split_flat(wikitext):
    """Return [(level, title, text), ...] in order of appearance.
    The lead has level 0 and the title 'Lead'. Each section runs from its heading
    to the next heading, whatever its level (no nesting)."""
    code = mwparserfromhell.parse(wikitext)

    marks = []      # (position in the text, level, title)
    cursor = 0
    for h in code.filter_headings():
        raw = str(h)
        pos = wikitext.find(raw, cursor)
        if pos == -1:
            raise ValueError(f"heading not found in text: {raw!r}")
        marks.append((pos, h.level, str(h.title).strip()))
        cursor = pos + len(raw)

    first = marks[0][0] if marks else len(wikitext)
    sections = [(0, "Lead", wikitext[:first])]
    for i, (pos, level, title) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(wikitext)
        sections.append((level, title, wikitext[pos:end]))
    return sections


def keep_sections(sections):
    """Apply the blacklist: an excluded level-2 title excludes every deeper
    title up to the next level-2 one. The lead (level 0) is always kept."""
    kept, excluded = [], False
    for level, title, text in sections:
        if level == 2:
            excluded = title.lower() in EXCLUDED
        if level != 0 and excluded:
            continue
        kept.append((level, title, text))
    return kept


def group_level2(kept):
    """Group the flat sections: the lead (level 0) forms one group, and each
    level-2 heading starts a group that absorbs its subsections.
    Assumes the first element of `kept` is the lead."""
    groups = []   # [group_title, [(level, title, text), ...]]
    for level, title, text in kept:
        if level in (0, 2):
            groups.append([title, [(level, title, text)]])
        else:
            groups[-1][1].append((level, title, text))
    return groups