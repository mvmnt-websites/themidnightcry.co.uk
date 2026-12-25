#!/usr/bin/env python3
"""One-off import of the hand-written site (mirrored in legacy/) into data/legacy.json.

The year pages give each event its label, year and position; the event pages
give the talks, video ids and attached notes.
"""
import json
import re
from pathlib import Path

from common import clean, iso, parse_date

ROOT = Path(__file__).resolve().parent.parent
LEGACY = ROOT / "legacy"
YT = re.compile(r"youtube(?:-nocookie)?\.com/embed/([A-Za-z0-9_-]{11})")
TOKEN = re.compile(
    r"<b>(?P<bold>[^<]*)"
    r"|<iframe[^>]*youtube(?:-nocookie)?\.com/embed/(?P<yt>[A-Za-z0-9_-]{11})"
    r"|(?P<kind>[A-Za-z ]+):\s*<a\s+href=\"(?P<doc>[^\"]+\.(?:pdf|docx?|pptx?|mp3))\"[^>]*>(?P<doclabel>.*?)</a>"
    r"|<a\s+href=\"(?P<doc2>[^\"]+\.(?:pdf|docx?|pptx?|mp3))\"[^>]*>(?P<doclabel2>.*?)</a>"
    r"|<a\s+href=\"(?P<page>[a-z0-9]+\.html)\"[^>]*>(?P<pagelabel>.*?)</a>",
    re.I | re.S)


def body(name):
    raw = (LEGACY / name).read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:  # a few pages were saved as Windows-1252
        text = raw.decode("cp1252", errors="replace")
    text = text.replace("\xa0", " ")
    start = text.find('id="contentwide"')
    end = text.find('id="footer"')
    return text[start:end] if start >= 0 else ""


def read_year_pages():
    """Map event page -> {year, order, label, section, annotated} from the year index pages."""
    index = {}
    for path in sorted(LEGACY.glob("20[0-9][0-9].html")):
        year, section, order = int(path.stem), "", 0
        for line in body(path.name).splitlines():
            heading = re.fullmatch(r"\s*<p><b>([^<]+?)\.?</b></p>\s*", line)
            if heading:
                section = heading.group(1).strip()
                continue
            for href, label in re.findall(r'<a href="([a-z0-9]+\.html)"[^>]*>(.*?)</a>', line, re.I):
                if href == "newvideos.html" or re.fullmatch(r"\d{4}\.html", href):
                    continue
                order += 1
                index.setdefault(href, {"year": year, "order": order, "label": clean(label).rstrip("."),
                                        "section": section, "annotated": "[annotated]" in line})
    return index


def read_event(name):
    content = body(name)
    heading = re.search(r"<h2>(.*?)</h2>", content, re.S)
    event = {"title": clean(heading.group(1)).rstrip(".") if heading else name, "talks": [], "docs": [], "related": []}
    talk = None
    for m in TOKEN.finditer(content[heading.end() if heading else 0:]):
        if m.group("bold") is not None:
            talk = {"title": clean(m.group("bold")).rstrip("."), "videos": [], "docs": []}
        elif m.group("yt"):
            if talk is None:
                talk = {"title": "", "videos": [], "docs": []}
            if not talk["videos"]:
                event["talks"].append(talk)
            talk["videos"].append(m.group("yt"))
        elif m.group("doc") or m.group("doc2"):
            href = m.group("doc") or m.group("doc2")
            kind = clean(m.group("kind") or "")
            label = clean(m.group("doclabel") or m.group("doclabel2")).rstrip(".")
            doc = {"label": f"{kind}: {label}" if kind else label, "href": href}
            (talk["docs"] if talk is not None else event["docs"]).append(doc)
        elif m.group("page"):
            event["related"].append({"slug": m.group("page")[:-5], "label": clean(m.group("pagelabel")).rstrip(".")})
    # bold intro lines ("Tess Lambert." + email) never get a video, so they never became talks;
    # any notes that followed one belong to the event as a whole
    return event


# Pages the old site never linked from a year page, so they need their date and place given here.
UNLISTED = {
    "parminderbirmingham.html": (2017, "6th May 2017 - Birmingham, UK"),
    "tess102.html": (2022, "16th July 2022 - Fiji"),
    "timelines_beginners.html": (2015, "May 2015 - London, UK"),
}


def main():
    index = read_year_pages()
    for name, (year, label) in UNLISTED.items():
        index.setdefault(name, {"year": year, "order": 999, "label": label, "section": "", "annotated": False})
    events = []
    for name, meta in index.items():
        if not (LEGACY / name).exists():
            continue
        event = read_event(name)
        date = parse_date(meta["label"], meta["year"]) or (meta["year"], 0, 0)
        location = meta["label"].rsplit(" - ", 1)[1].strip() if " - " in meta["label"] else ""  # dates can contain " - " too
        events.append({"slug": name[:-5], "date": iso(date), **meta, "location": location, **event})
    out = ROOT / "data" / "legacy.json"
    out.write_text(json.dumps(events, ensure_ascii=False, indent=1) + "\n")
    talks = sum(len(e["talks"]) for e in events)
    videos = sum(len(t["videos"]) for e in events for t in e["talks"])
    print(f"{len(events)} events, {talks} talks, {videos} videos -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
