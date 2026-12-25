#!/usr/bin/env python3
"""Build the static site into dist/ from data/legacy.json and data/youtube.json."""
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from common import MONTH_NAMES, clean, esc, iso, parse_date, pretty_date, pretty_range, slugify
from other_channels import parse_other

ROOT = Path(__file__).resolve().parent.parent  # the generator: its scripts and shared assets
# SITE_ROOT builds another site with this generator: that folder's data/, static/ and legacy_files/ are used,
# and the site is written to its dist/. Danielandrevelationseminars.com is built this way.
SITE = Path(os.environ.get("SITE_ROOT", ROOT)).resolve()
# `build.py --netflix` writes an alternative streaming-style design to dist-netflix/
NETFLIX = "--netflix" in sys.argv
DIST = SITE / ("dist-netflix" if NETFLIX else "dist")
CONFIG = json.loads((SITE / "data" / "config.json").read_text())
SPEAKERS = json.loads((SITE / "data" / "speakers.json").read_text())
# SITE_BASE serves the site from a sub-folder, e.g. "/themidnightcry.co.uk" for the github.io preview.
BASE = os.environ.get("SITE_BASE", CONFIG.get("base", "")).rstrip("/")
KEEP = SPEAKERS["keep"]  # the only speakers shown, with the pattern that finds each in a title
GAP_DAYS = 4  # talks under the same heading further apart than this become separate events


def url(path=""):
    return f"{BASE}/{path}"


def static_file(name):
    """A site's own static/ file wins over the generator's file of the same name."""
    own = SITE / "static" / name
    return own if own.exists() else ROOT / "static" / name


def asset(name):
    """Address of a file in static/, tagged with its contents so browsers never show a stale copy."""
    import hashlib
    digest = hashlib.sha1(static_file(name).read_bytes()).hexdigest()[:8]
    return url(f"assets/{name}?v={digest}")


def speaker_name(raw):
    name = re.sub(r"\s+", " ", raw or "").strip(" .-")
    return SPEAKERS["aliases"].get(name, name)


def speaker_names(raw):
    """A talk can credit several people: 'All ICM Presenters: Elena, Carolina, Terrie'."""
    raw = (raw or "").split(":")[-1]
    return [speaker_name(n) for n in re.split(r",|\band\b|&", raw) if n.strip(" .-")]


# ---------- legacy events ----------

_DATE_BITS = re.compile(
    r"\b\d{1,2}(?:st|nd|rd|th)?\b|\b(?:" + "|".join(MONTH_NAMES) + r")\b|\b20\d\d\b|\bSpring\b", re.I)


def legacy_title(event, speakers):
    """What's left of the old heading once speaker, date and place are removed, e.g. a topic or 'School of the Prophets'."""
    rest = event["title"]
    for name in speakers + ["Elder", "Eld."]:
        rest = rest.replace(name, " ")
    for part in re.split(r",\s*", event["location"]):
        if part:
            rest = re.sub(re.escape(part), " ", rest, flags=re.I)
    rest = _DATE_BITS.sub(" ", rest)
    rest = re.sub(r"\band\b", " ", rest)
    rest = re.sub(r"\s+", " ", re.sub(r"[\s.,:/–-]+(?=\s|$)|(?<=\s)[.,:/–-]+", " ", " " + rest + " ")).strip(" .,:-/")
    rest = re.sub(r"\(\s*\)", "", rest).strip()
    return rest if len(re.sub(r"[^A-Za-z]", "", rest)) >= 4 else ""


def fix_year(date, event):
    """The old pages sometimes typed the wrong year on a talk ("19/2/22" on a February 2023 page). Keep the
    talk's day and month, and take whichever year puts it nearer the event's own date; a gathering that runs
    over New Year keeps its December and January dates as they are."""
    start = parse_date(event["date"])
    if not (date and date[1] and date[2] and start and start[1]):
        return date
    import datetime
    begin = datetime.date(event["year"], start[1], start[2] or 1)  # the year the page is filed under
    def distance(year):
        try:
            return abs((datetime.date(year, date[1], date[2]) - begin).days)
        except ValueError:
            return 10 ** 6
    best = min((date[0], event["year"] - 1, event["year"], event["year"] + 1), key=distance)
    return (best, date[1], date[2])


def load_legacy():
    events = []
    for e in json.loads((SITE / "data" / "legacy.json").read_text()):
        speakers = [n for n in SPEAKERS["legacy_names"] if n in e["title"] or n.replace("ä", "a") in e["title"]]
        section = speaker_name(e["section"])
        if not speakers and section in SPEAKERS["legacy_names"]:
            speakers = [section]
        if not speakers:
            speakers = [name for prefix, name in SPEAKERS["legacy_prefixes"].items() if e["slug"].startswith(prefix)][:1]
        if not speakers and e["slug"] in SPEAKERS.get("legacy_pages", {}):
            speakers = [SPEAKERS["legacy_pages"][e["slug"]]]
        talks = []
        for t in e["talks"]:
            title, date_text = t["title"], ""
            n = re.match(r"(\d+)[.)]\s*", title)
            if n:
                title = title[n.end():]
            d = re.search(r"\s*-?\s*\(([^()]*\d[^()]*)\)\s*$", title)
            lead = re.match(r"\((\d{1,2}[./-]\d{1,2}[./-]\d{2,4})\s*([^()]*)\)[.\s]*", title)  # "(17/2/18 Morning 1) The Will"
            if d and parse_date(d.group(1), e["year"]) and parse_date(d.group(1), e["year"])[1]:
                date_text = pretty_date(fix_year(parse_date(d.group(1), e["year"]), e))
                title = title[:d.start()]
            elif lead and parse_date(lead.group(1)) and parse_date(lead.group(1))[2]:
                date_text = pretty_date(fix_year(parse_date(lead.group(1)), e))
                title = title[lead.end():] + (f" ({lead.group(2).strip(' .')})" if lead.group(2).strip(" .") else "")
            talks.append({"n": n.group(1) if n else "", "title": title.strip(" .-") or "Untitled",
                          "speaker": "", "speakers": [], "date_text": date_text, "videos": t["videos"], "docs": t["docs"]})
        topic = legacy_title(e, speakers)
        events.append({
            "slug": e["slug"], "source": "legacy", "sort": e["date"], "order": -e["order"], "year": e["year"],
            "title": topic or e["location"] or e["title"],
            "location": e["location"] if topic else "",
            "date_text": (e["label"].rsplit(" - ", 1)[0] if e["location"] else e["label"]).strip(" ,"),
            "speakers": speakers, "talks": talks, "docs": e["docs"], "related": e["related"],
            "annotated": e["annotated"],
        })
    return events


# ---------- channel videos ----------

_TITLE = re.compile(r"^(?:(?P<n>\d{1,3})[.)]?\s+(?!-))?(?P<body>.*?)\s*\((?P<date>[^()]*\d{4})\)?\s*(?P<tag>[^()]*)\)?$")


def parse_video(v):
    """Split a channel title like '2. Opposition vs. Context - Parminder Biant (2 Oct 2026) TIN UK'."""
    title = re.sub(r"\s+", " ", v["title"].replace("\xa0", " ")).strip()
    head = []
    for line in (v.get("description") or "").replace("\xa0", " ").split("\n"):
        line = line.strip()
        if not line or line.startswith("http"):
            break
        head.append(line)
    # uploads follow a template: speaker / date / event / title
    templated = len(head) >= 3 and parse_date(head[1]) and parse_date(head[1])[1]
    m = _TITLE.match(title)
    n, body, tag, date = "", title, "", None
    if m:
        n, body, tag = m.group("n") or "", m.group("body"), m.group("tag").strip()
        date = parse_date(m.group("date"))
    else:
        lead = re.match(r"(\d+)[.)]?\s+", title)
        if lead:
            n, body = lead.group(1), title[lead.end():]
        date = parse_date(title)
    if not date or not date[2]:
        date = (parse_date(head[1]) if templated else None) or parse_date(v.get("published", ""))
    parts = re.split(r"\s+-\s*|\s*-\s+", body)
    speaker = head[0] if templated else (parts[-1] if len(parts) > 1 else "")
    credit = parts[-1].lower()
    if len(parts) > 1 and (not templated or "speakers" in credit or len(credit) <= 4
                           or any(w[:4] in credit for w in speaker.lower().split())):
        body = body[:body.rindex(parts[-1])].rstrip(" -")
    series = ""
    if templated and len(head) >= 4:
        series = re.sub(r"^(20\d\d\s+)+", "", head[2]).strip()
    return {"id": v["id"], "n": n, "title": body.strip(" .-") or title, "speakers": speaker_names(speaker),
            "date": date, "tag": re.sub(r"\s+", " ", tag.strip(" )-")), "series": series,
            "published": v.get("published", "")}


def ordinal(date):
    import datetime
    return datetime.date(*date).toordinal() if date and date[1] and date[2] else 0


def apart(a, b):
    """Whether two videos under one heading belong to separate events.

    Full dates are compared by the gap between them. A date missing its day can't be measured, so it only
    stays with videos dated exactly as vaguely ("2019" with "2019"); without this a video dated just "2019"
    once joined a 2017 event, putting Tyler's and Terrie's later presentations under 2017.
    """
    if ordinal(a) and ordinal(b):
        return abs(ordinal(b) - ordinal(a)) > GAP_DAYS
    return tuple(a) != tuple(b)


def same_title(a, b):
    """Two channels rarely word a title identically, so allow one to contain the other or differ slightly."""
    if a == b:
        return True
    if min(len(a), len(b)) >= 8 and (a in b or b in a):
        return True
    return min(len(a), len(b)) >= 6 and SequenceMatcher(None, a, b).ratio() >= 0.82


def title_words(title):
    """A title boiled down to comparable words: 'Q&A Session - 2P' and 'Questions and Answers, Part 2' agree."""
    text = re.sub(r"\([^)]*\)", " ", title.lower())
    text = re.sub(r"questions?\s*(?:&|and)?\s*answers?|q\s*(?:&|and)\s*a\b", " qa ", text)
    text = re.sub(r"\b(?:part|pt|partie)\.?\s*(\d)\b|\b(\d)\s*p\b|\b(\d)\s*(?:ème|ere|è|e)\s*partie",
                  lambda m: f" part{m.group(1) or m.group(2) or m.group(3)} ", text)
    words = re.findall(r"[a-z0-9]+", text)
    return {w if w.startswith("part") else w[:6] for w in words} - {"the", "a", "an", "of", "and", "to", "in", "is", "sessio"}


_PART = re.compile(r"\b(?:part|pt|partie|p)\.?\s*(\d+|one|two|three|i{1,3})\b|\b(\d)\s*p\b|\b(\d)\s*(?:ème|ere|è)"
                   r"|[-–]\s*(i{1,3}|\d)\s*$")


def part_number(title):
    """'(Part 2)', 'pt.2', '2P', 'Part Two' and a trailing '- II' all mean part 2."""
    m = _PART.search(title.lower())
    found = next((g for g in m.groups() if g), "") if m else ""
    return {"one": "1", "two": "2", "three": "3", "i": "1", "ii": "2", "iii": "3"}.get(found, found)


def different_parts(a, b):
    return bool(part_number(a) and part_number(b) and part_number(a) != part_number(b))


def same_talk(a, b):
    """Looser than same_title; only for two videos already known to share a day and a speaker."""
    a, b = title_words(a), title_words(b)
    parts = [{w for w in x if w.startswith("part")} for x in (a, b)]
    if not a or not b or (parts[0] and parts[1] and parts[0] != parts[1]):
        return False
    return a <= b or b <= a or len(a & b) / len(a | b) >= 0.5


def load_channel(legacy):
    """Turn the followed channels' uploads into events, leaving out what the site already has.

    Only English presentations by the kept speakers are used. Channels are taken in the order they are
    listed in config.json, so when several carry the same presentation the earliest listed copy wins; a
    presentation already on an imported page stays there, and takes the main channel's video if it has one.
    """
    channels = {c["handle"]: c for c in CONFIG["channels"]}
    order = list(channels)
    primary = order[0]
    parsed, tally = [], Counter()
    # a site without its own catalogue uses the generator's, which the weekly job keeps up to date
    catalogue = SITE / "data" / "youtube.json"
    # English titles for videos titled in another language, used only to spot a presentation already on the site
    found = [d / "translations.json" for d in (SITE / "data", ROOT / "data") if (d / "translations.json").exists()]
    translations = json.loads(found[0].read_text()) if found else {}
    for v in json.loads((catalogue if catalogue.exists() else ROOT / "data" / "youtube.json").read_text()):
        handle = v.get("channel", primary)
        if handle not in channels:
            continue  # a channel this site doesn't follow (sites can share one catalogue)
        if handle == primary:
            p = {**parse_video(v), "channel": handle}
            if re.search(r"spanish only|chinese translation|biling", v["title"], re.I):
                p = None
            elif not set(p["speakers"]) & set(KEEP):
                # a title that breaks the usual template can still name a kept speaker
                named = [name for name, pattern in KEEP.items() if re.search(pattern, v["title"])]
                p = {**p, "speakers": named} if named else None
        else:
            p = parse_other(v, channels[handle], KEEP)
        if p and v["id"] in translations:
            p["match_title"] = translations[v["id"]]
        if p:
            parsed.append(p)
        else:
            tally["other speakers or not English"] += 1

    # "TL" can be Tess or Terrie Lambert. Where a title only gives the initials, go by who is named in
    # full at the same gathering; failing that, Tess until she stopped presenting and Terrie afterwards.
    named = defaultdict(set)
    for p in parsed:
        for name in set(p["speakers"]) - p.get("guessed", set()):
            named[ordinal(p["date"])].add(name)
    for e in legacy:
        for t in e["talks"]:
            date = parse_date(t["date_text"]) if t["date_text"] else None
            if date and date[2]:
                named[ordinal(date)].update(e["speakers"])
    for p in parsed:
        for name, rule in SPEAKERS.get("stopped", {}).items():
            if name not in p["speakers"]:
                continue
            day = ordinal(p["date"])
            nearby = set().union(*(named[day + d] for d in range(-3, 4))) if day else set()
            initials_only = name in p.get("guessed", set())
            if iso(p["date"]) > rule["last_date"] or (initials_only and rule["afterwards"] in nearby and name not in nearby):
                p["speakers"] = list(dict.fromkeys(rule["afterwards"] if n == name else n for n in p["speakers"]))
                tally[f"{name} corrected to {rule['afterwards']}"] += 1
    parsed.sort(key=lambda p: order.index(p["channel"]))

    ids = {vid for e in legacy for t in e["talks"] for vid in t["videos"]}
    by_date, by_year = defaultdict(list), defaultdict(list)
    for e in legacy:
        for t in e["talks"]:
            date = parse_date(t["date_text"]) if t["date_text"] else None
            key = talk_key(t["title"])
            if date and date[2]:
                by_date[ordinal(date)].append((key, t, set(e["speakers"]), t["title"], None))
            by_year[e["year"]].append((key, t, bool(date and date[2]), t["title"], None, set(e["speakers"])))

    def existing(p):
        p = {**p, "title": p.get("match_title") or p["title"]}  # compare in English
        key, dated = talk_key(p["title"]), bool(p["date"][2])
        if dated:
            day = ordinal(p["date"])
            for offset in (0, -1, 1):  # channels sometimes disagree by a day
                for other, talk, speakers, title, channel in by_date[day + offset]:
                    if channel == p["channel"] or different_parts(p["title"], title):
                        continue  # a channel doesn't post the same presentation twice
                    shared = speakers & set(p["speakers"])
                    if same_title(key, other) or (shared and not offset and same_talk(p["title"], title)) \
                            or (shared and title_words(p["title"]) == title_words(title)):
                        return talk, True
        if len(key) >= 10:  # too many short titles ("Q&A", "Part 2") repeat within a year to match on year alone
            for other, talk, other_dated, title, channel, speakers in by_year[p["date"][0]]:
                # matching on the year alone is loose, so it also needs the same speaker: another speaker's
                # "Compare and Contrast" that year is a different presentation
                if channel != p["channel"] and not (dated and other_dated) and same_title(key, other) \
                        and speakers & set(p["speakers"]) and not different_parts(p["title"], title):
                    return talk, True
        return None, False

    groups, swapped = defaultdict(list), set()
    for p in parsed:
        talk, found = (None, True) if p["id"] in ids else existing(p)
        if found:
            if talk and p["channel"] == primary and len(talk["videos"]) == 1 and id(talk) not in swapped:
                talk["videos"] = [p["id"]]
                swapped.add(id(talk))
            tally["already in the catalogue"] += 1
            continue
        english = p.get("match_title") or p["title"]
        key = talk_key(english)
        if p["date"][2]:
            by_date[ordinal(p["date"])].append((key, None, set(p["speakers"]), english, p["channel"]))
        by_year[p["date"][0]].append((key, None, bool(p["date"][2]), english, p["channel"], set(p["speakers"])))
        tally[channels[p["channel"]]["name"]] += 1
        heading = p["tag"] or p["series"] or ", ".join(p["speakers"]) or "Other"
        p["heading"] = heading
        groups[re.sub(r"[^a-z0-9]", "", heading.lower())].append(p)

    # Another channel may name the same gathering differently ("CM TIN - Wales" for the main channel's
    # "TIN UK"). A video joins the main channel's event when the days line up and the names share a word.
    def name_words(text):
        return set(re.findall(r"[a-z0-9]{3,}", text.lower())) - {
            "camp", "meeting", "sabbath", "school", "prophets", "the", "and", "ministry", "zoom", "english"}
    for key in list(groups):
        for p in [p for p in groups[key] if p["channel"] != primary]:
            day = ordinal(p["date"])
            home = next((other for other, videos in groups.items() if other != key and any(
                q["channel"] == primary and day and abs(ordinal(q["date"]) - day) <= 1
                and name_words(q["heading"]) & name_words(p["heading"]) for q in videos)), None)
            if home:
                groups[key].remove(p)
                groups[home].append({**p, "n": ""})  # its number belonged to the other channel's sequence
                tally["joined to a main-channel event"] += 1

    events = []
    for group in groups.values():
        if not group:
            continue
        # other channels number their uploads differently, so theirs follow the main channel's each day
        group.sort(key=lambda v: (iso(v["date"]), v["channel"] != primary, int(v["n"] or 0),
                                  re.sub(r"\W+", "", re.sub(r"\d", "", v["title"].lower())), part_number(v["title"]),
                                  v["published"]))
        cluster = []
        for v in group + [None]:
            if v is None or (cluster and apart(cluster[-1]["date"], v["date"])):
                events.append(channel_event(cluster))
                cluster = []
            if v:
                cluster.append(v)
    taken = Counter()
    for e in sorted(events, key=lambda e: e["sort"]):
        taken[e["slug"]] += 1
        if taken[e["slug"]] > 1:
            e["slug"] += f"-{taken[e['slug']]}"
    return events, tally


_MONTH = r"(?:" + "|".join(f"{m}|{m[:3]}" for m in MONTH_NAMES) + r"|Sept)\.?"
_DAYS = r"\d{1,2}(?:\s*-\s*\d{1,2})?"
_SERIES_DATES = re.compile(
    rf"\b(?:{_DAYS}\s*{_MONTH}|{_MONTH}\s*{_DAYS}|{_MONTH})(?:\s*-\s*(?:{_DAYS}\s*{_MONTH}|{_MONTH}\s*{_DAYS}))?"
    rf"(?:,?\s*20\d\d)?(?=\W|$)|,?\s*\b20\d\d\b")
_EXPAND = [(r"\bCM\b", "Camp Meeting"), (r"\bSo[tT]P\b", "School of the Prophets")]


def series_name(text):
    """'2025 May 21-24 IPR USA California CM' -> 'IPR USA California Camp Meeting'."""
    text = _SERIES_DATES.sub(" ", text)
    for short, full in _EXPAND:
        text = re.sub(short, full, text)
    return re.sub(r"\s+", " ", text).strip(" ,-")


def channel_event(cluster):
    first, last = cluster[0], cluster[-1]
    tag = Counter(v["tag"] for v in cluster if v["tag"]).most_common(1)
    series = Counter(v["series"] for v in cluster if v["series"]).most_common(1)
    speakers = [s for s, _ in Counter(s for v in cluster for s in v["speakers"] if s in KEEP).most_common()]
    place = tag[0][0] if tag else ""
    name = series_name(series[0][0]) if series else ""
    words = lambda text: set(re.findall(r"[a-z0-9&]+", text.lower()))
    if place and not words(place) <= words(name):
        # the heading doesn't name the place ("Sunday Law Tour"), so lead with the place
        title, extra = place, name if 0 < len(name.split()) <= 4 else ""
    else:
        # with no event name, a site of several speakers names the speaker; a one-speaker site, the first talk
        who = first["title"] if len(KEEP) == 1 else ", ".join(speakers[:2])
        title, extra = name or place or who or "Recordings", ""
    return {
        "slug": f"{iso(first['date'])}-{slugify(place or name or title)}"[:70].strip("-"), "source": "channel",
        "sort": iso(first["date"]), "order": 0, "year": first["date"][0],
        "title": title, "location": extra,
        "date_text": pretty_range(first["date"], last["date"]), "speakers": speakers,
        "talks": [{"n": v["n"], "title": v["title"], "speaker": ", ".join(v["speakers"]),
                   "speakers": v["speakers"], "date_text": pretty_date(v["date"]),
                   "videos": [v["id"]], "docs": []} for v in cluster],
        "docs": [], "related": [], "annotated": False,
    }


def talk_key(title):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", title.lower()))


# ---------- rendering ----------

ICONS = {
    "search": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    "play": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l11-6.5z" fill="currentColor" stroke="none"/></svg>',
    "theme": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/></svg>',
    "doc": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7z"/><path d="M14 3v4h4M9 13h6M9 17h6"/></svg>',
}


# A live flame laid over the still one in the lantern photograph. Three nested tongues sway at different
# speeds, and a slowly shifting distortion keeps their edges from ever repeating exactly.
FLAME = """<svg class="flame" viewBox="0 0 60 130" aria-hidden="true">
  <defs>
    <linearGradient id="f-outer" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0" stop-color="#ff7a18" stop-opacity=".95"/><stop offset=".55" stop-color="#ff9d2e" stop-opacity=".8"/>
      <stop offset="1" stop-color="#ffb347" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="f-inner" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0" stop-color="#ffd257"/><stop offset=".7" stop-color="#ffe9a3" stop-opacity=".9"/>
      <stop offset="1" stop-color="#fff3c4" stop-opacity="0"/>
    </linearGradient>
    <filter id="f-waver" x="-60%" y="-30%" width="220%" height="150%">
      <feTurbulence type="fractalNoise" baseFrequency="0.035 0.09" numOctaves="2" seed="7" result="n">
        <animate attributeName="baseFrequency" dur="5s" repeatCount="indefinite"
                 values="0.035 0.09;0.05 0.14;0.03 0.11;0.045 0.08;0.035 0.09"/>
      </feTurbulence>
      <feDisplacementMap in="SourceGraphic" in2="n" scale="9" xChannelSelector="R" yChannelSelector="G"/>
      <feGaussianBlur stdDeviation="2.2"/>
    </filter>
  </defs>
  <g filter="url(#f-waver)">
    <path class="f f1" fill="url(#f-outer)" d="M30 128C9 119 5 88 18 62 24 49 29 30 30 6c3 24 9 42 14 56 12 26 7 57-14 66z"/>
    <path class="f f2" fill="url(#f-inner)" d="M30 127C17 121 14 100 22 82c4-9 7-22 8-38 2 16 5 29 9 38 8 18 4 39-9 45z"/>
    <path class="f f3" fill="#fffbe6" d="M30 126c-7-4-9-15-5-25 2-6 4-13 5-21 1 8 3 15 5 21 4 10 2 21-5 25z"/>
  </g>
</svg>"""


def night_sky(seed=1844):
    """The home page banner: a photograph of the night sky with a layer of slowly twinkling stars drawn over it.

    The stars sit in the same places on every build, since the seed is fixed, and keep to the right-hand
    side where the photograph's Milky Way is, leaving the sky behind the title still.
    """
    import random
    rng = random.Random(seed)
    w, h = 1600, 680
    tints = ["#ffffff", "#ffffff", "#dfe8ff", "#c9d8ff", "#fff1d6"]
    small = "".join(
        f'<circle class="tw" cx="{x:.0f}" cy="{y:.0f}" r="{rng.choice([.8, 1, 1.2, 1.5])}" fill="{rng.choice(tints)}" '
        f'style="animation-delay:-{rng.randint(0, 70) / 10}s;animation-duration:{rng.choice([4, 5, 6, 7])}s"/>'
        for x, y in ((w * (1 - rng.random() ** 1.7 * .95), h * rng.uniform(.03, .7)) for _ in range(70)))
    bright = "".join(
        f'<g class="tw" style="animation-delay:-{rng.randint(0, 70) / 10}s;animation-duration:{rng.choice([5, 7, 8])}s">'
        f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r * 4:.1f}" fill="{c}" opacity=".18" filter="url(#soft)"/>'
        f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" fill="{c}"/></g>'
        for x, y, r, c in ((rng.uniform(w * .45, w - 30), rng.uniform(20, h * .6), rng.uniform(1.6, 2.4), rng.choice(tints))
                           for _ in range(12)))
    return f"""<div class="sky-photo" style="background-image:url({asset('sky.webp')})"></div>
  <svg class="sky" viewBox="0 0 {w} {h}" preserveAspectRatio="xMaxYMin slice" aria-hidden="true">
    <defs><filter id="soft" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="4"/></filter></defs>
    {small}
    {bright}
  </svg>"""


def page(title, body, current=None, description="", bar_search=True, over_hero=False):
    nav = CONFIG.get("nav") or [("", "Home"), ("archive/", "Archive"), ("speakers/", "Speakers"), ("resources/", "Resources")]
    links = "".join(
        f'<a href="{url(p)}"{" aria-current=\"page\"" if p == current else ""}>{label}</a>' for p, label in nav)
    full = f"{title} · {CONFIG['site_name']}" if title else CONFIG["site_name"]
    # pages with their own large search box don't repeat it in the top bar
    search = f"""<form class="bar-search" action="{url('search/')}" role="search">
      <label class="sr" for="q-bar">Search presentations</label>
      {ICONS['search']}<input id="q-bar" name="q" type="search" placeholder="Search presentations…" autocomplete="off">
    </form>""" if bar_search else ""
    return f"""<!doctype html>
<html lang="en"{' class="nf" data-theme="dark"' if NETFLIX else ''}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full)}</title>
<meta name="description" content="{esc(description or CONFIG.get('description', 'An archive of Bible prophecy presentations, catalogued by year, event and speaker.'))}">
{'' if NETFLIX else '<script>try{var t=localStorage.getItem("theme");if(t)document.documentElement.dataset.theme=t}catch(e){}</script>'}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="icon" type="image/svg+xml" href="{url('favicon.svg')}">
<link rel="stylesheet" href="{asset('style.css')}">
{f'<link rel="stylesheet" href="{asset("netflix.css")}">' if NETFLIX else ''}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header{' over-hero' if over_hero else ''}">
  <div class="wrap bar">
    <a class="brand" href="{url()}">{esc(CONFIG['site_name'])}</a>
    <nav aria-label="Main">{links}</nav>
    {search}
    <button class="icon-btn" id="theme-toggle" type="button" aria-label="Switch between light and dark theme">{ICONS['theme']}</button>
  </div>
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
  <div class="wrap">
    <p>New recordings are added automatically from the <a href="{CONFIG['channel_url']}">{esc(CONFIG['channel_name'])}</a> YouTube channel and {len(CONFIG['channels']) - 1} related channels.</p>
    {"".join(f"<p>{line}</p>\n    " for line in CONFIG.get("footer_lines", []))}<p class="muted">{esc(CONFIG['site_name'])} · an archive since {CONFIG.get('since', 2012)}</p>
  </div>
</footer>
<script src="{asset('app.js')}" defer></script>
</body>
</html>
"""


def write(path, content):
    target = DIST / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def plural(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def speaker_links(names, limit=3):
    shown = [f'<a href="{url("speakers/" + slugify(n) + "/")}">{esc(n)}</a>' for n in names[:limit]]
    if len(names) > limit:
        shown.append(f"+{len(names) - limit} more")
    return ", ".join(shown)


def card(e):
    first = e["talks"][0]
    teaser = esc(first["title"])
    if len(e["talks"]) > 1:
        teaser += f' <span class="muted">+ {len(e["talks"]) - 1} more</span>'
    place = f'<span class="place">{esc(e["location"])}</span>' if e["location"] else ""
    speakers = f'<p class="card-speakers">{speaker_links(e["speakers"])}</p>' if e["speakers"] else ""
    return f"""<article class="card" data-speakers="{esc('|'.join(e['speakers']))}">
  <a class="thumb" href="{url('events/' + e['slug'] + '/')}" tabindex="-1" aria-hidden="true">
    <img src="https://i.ytimg.com/vi/{first['videos'][0]}/mqdefault.jpg" alt="" loading="lazy" width="320" height="180">
    <span class="count">{ICONS['play']}{len(e['talks'])}</span>
  </a>
  <div class="card-body">
    <p class="eyebrow">{esc(e['date_text'])}{place}</p>
    <h3><a href="{url('events/' + e['slug'] + '/')}">{esc(e['title'])}</a></h3>
    <p class="teaser">{teaser}</p>
    {speakers}
  </div>
</article>"""


def event_page(e, by_slug):
    rows = []
    for i, t in enumerate(e["talks"], 1):
        meta = " · ".join(x for x in [esc(t["speaker"]), esc(t["date_text"])] if x)
        docs = "".join(f'<a class="doc" href="{url(esc(d["href"]))}">{ICONS["doc"]}{esc(d["label"])}</a>' for d in t["docs"])
        parts = "".join(
            f'<a class="part" href="https://www.youtube.com/watch?v={vid}" data-video="{vid}">Part {j}</a>'
            for j, vid in enumerate(t["videos"], 1)) if len(t["videos"]) > 1 else ""
        rows.append(f"""<li class="talk" id="talk-{i}" data-speakers="{esc('|'.join(t['speakers'] or e['speakers']))}">
  <a class="talk-link" href="https://www.youtube.com/watch?v={t['videos'][0]}" data-video="{t['videos'][0]}">
    <span class="num">{esc(t['n'] or str(i))}</span>
    <span class="talk-text"><span class="talk-title">{esc(t['title'])}</span>{f'<span class="talk-meta">{meta}</span>' if meta else ''}</span>
  </a>
  {f'<div class="talk-extra">{parts}{docs}</div>' if parts or docs else ''}
</li>""")
    first = e["talks"][0]["videos"][0]
    facts = [esc(e["date_text"])]
    if e["location"]:
        facts.append(esc(e["location"]))
    facts.append(plural(len(e["talks"]), "presentation"))
    if len(e["speakers"]) > 1 and any(t["speakers"] for t in e["talks"]):
        # several speakers: the names narrow the list to that person's presentations in this event
        count = Counter(n for t in e["talks"] for n in t["speakers"])
        speakers = '<button type="button" class="chip is-on" data-talk-filter="">Everyone</button>' + "".join(
            f'<button type="button" class="chip" data-talk-filter="{esc(n)}" '
            f'data-page="{url("speakers/" + slugify(n) + "/")}">{esc(n)} <span class="muted">{count[n]}</span></button>'
            for n in e["speakers"]) + '<a class="more-by" id="more-by" hidden></a>'
    else:
        speakers = "".join(
            f'<a class="chip" href="{url("speakers/" + slugify(n) + "/")}">{esc(n)}</a>' for n in e["speakers"])
    docs = "".join(f'<a class="doc" href="{url(esc(d["href"]))}">{ICONS["doc"]}{esc(d["label"])}</a>' for d in e["docs"])
    related = "".join(
        f'<a class="chip" href="{url("events/" + r["slug"] + "/")}">{esc(r["label"])}</a>'
        for r in e["related"] if r["slug"] in by_slug)
    body = f"""<div class="wrap event">
  <p class="crumbs"><a href="{url('archive/')}">Archive</a> / <a href="{url(f'archive/{e["year"]}/')}">{e['year']}</a></p>
  <h1>{esc(e['title'])}</h1>
  <p class="facts">{' · '.join(facts)}</p>
  {f'<div class="chips">{speakers}</div>' if speakers else ''}
  <div class="watch">
    <div class="player-col">
      <div class="player" id="player" data-video="{first}">
        <button type="button" class="poster" aria-label="Play {esc(e['talks'][0]['title'])}">
          <img src="https://i.ytimg.com/vi/{first}/hqdefault.jpg" alt="">
          <span class="play-btn">{ICONS['play']}</span>
        </button>
      </div>
      <p class="now" id="now"><span class="muted">Now showing</span> <strong>{esc(e['talks'][0]['title'])}</strong></p>
      {f'<div class="event-docs"><h2>Notes</h2>{docs}</div>' if docs else ''}
      {f'<div class="event-docs"><h2>Continues in</h2><div class="chips">{related}</div></div>' if related else ''}
    </div>
    <ol class="talks">
{chr(10).join(rows)}
    </ol>
  </div>
</div>"""
    return page(e["title"], body, description=f"{e['title']}, {e['date_text']}. {plural(len(e['talks']), 'presentation')}.")


def row(title, events, more=""):
    """A horizontally scrolling shelf of event cards."""
    link = f'<a href="{more}">See all</a>' if more else ""
    return f"""<section class="shelf">
  <div class="block-head"><h2>{esc(title)}</h2>{link}</div>
  <div class="shelf-track">
    <button type="button" class="shelf-btn prev" aria-label="Scroll back">‹</button>
    <div class="row">{"".join(card(e) for e in events)}</div>
    <button type="button" class="shelf-btn next" aria-label="Scroll forward">›</button>
  </div>
</section>"""


def netflix_home(events, by_year, by_speaker, ranked, years, total_talks):
    feature = next(e for e in events if len(e["talks"]) >= 4)
    first = feature["talks"][0]["videos"][0]
    link = url("events/" + feature["slug"] + "/")
    shelves = [row("Latest", events[:18], url(f"archive/{years[0]}/")),
               row("Camp meetings and schools", [e for e in events if len(e["talks"]) >= 6][:18])]
    for n in ranked[:6]:
        shelves.append(row(n, by_speaker[n][:18], url("speakers/" + slugify(n) + "/")))
    for y in years[1:5]:
        shelves.append(row(f"From {y}", by_year[y][:18], url(f"archive/{y}/")))
    facts = " · ".join(x for x in [esc(feature["date_text"]), plural(len(feature["talks"]), "presentation")] if x)
    return page("", f"""<section class="billboard" style="background-image:url(https://i.ytimg.com/vi/{first}/maxresdefault.jpg),url(https://i.ytimg.com/vi/{first}/hqdefault.jpg)">
  <div class="wrap">
    <p class="eyebrow">Latest event</p>
    <h1>{esc(feature['title'])}</h1>
    <p class="facts">{facts}</p>
    <p class="lede">{esc(", ".join(feature['speakers'][:4]))}. Starts with “{esc(feature['talks'][0]['title'])}”.</p>
    <div class="billboard-actions">
      <a class="btn primary" href="{link}">{ICONS['play']}Play</a>
      <a class="btn" href="{url('archive/')}">Browse {total_talks:,} presentations</a>
    </div>
  </div>
</section>
<div class="wrap shelves">{"".join(shelves)}</div>""", "")


def grid(events):
    return f'<div class="grid">{"".join(card(e) for e in events)}</div>'


def year_page(year, events, years):
    """A year reads like a calendar, January first; the archive and home page still lead with the newest."""
    months = defaultdict(list)
    for e in reversed(events):  # events arrive newest first
        months[int(e["sort"][5:7] or 0)].append(e)
    sections = "".join(
        f'<section class="month"><h2>{MONTH_NAMES[m - 1] if m else "Undated"}</h2>{grid(months[m])}</section>'
        for m in sorted(months, key=lambda m: m or 13))  # events without a month go last
    names = Counter(n for e in events for n in e["speakers"])
    filters = "".join(
        f'<button type="button" class="chip" data-filter="{esc(n)}">{esc(n)} <span class="muted">{c}</span></button>'
        for n, c in names.most_common(8)) if len(names) > 1 else ""
    body = f"""<div class="wrap">
  <header class="page-head">
    <p class="eyebrow">Archive</p>
    <h1>{year}</h1>
    <p class="facts">{plural(len(events), 'event')} · {plural(sum(len(e['talks']) for e in events), 'presentation')}</p>
  </header>
  {year_tabs(years, year)}
  {f'<div class="chips filters" aria-label="Filter by speaker"><button type="button" class="chip is-on" data-filter="">Everyone</button>{filters}</div>' if filters else ''}
  {sections}
</div>"""
    return page(str(year), body, "archive/")


def year_tabs(years, current=None):
    return '<nav class="years" aria-label="Years">' + "".join(
        f'<a href="{url(f"archive/{y}/")}"{" aria-current=\"page\"" if y == current else ""}>{y}</a>'
        for y in years) + "</nav>"


def main():
    imported = load_legacy()
    for e in imported:
        e["speakers"] = [n for n in e["speakers"] if n in KEEP]
    legacy = [e for e in imported if e["speakers"]]
    channel, tally = load_channel(legacy)
    # A gathering lasts days or weeks, not months: an event whose videos are further apart has swallowed another one.
    # Flag it in the build log (and on GitHub's run page) rather than publish it silently.
    for e in channel:
        days = [ordinal(parse_date(t["date_text"])) for t in e["talks"] if t["date_text"]]
        days = [d for d in days if d]
        if days and max(days) - min(days) > 90:  # schools can run five or six weeks
            print(f"::warning::Event {e['slug']} spans {max(days) - min(days)} days; check how its videos are dated")
    events = sorted(legacy + channel, key=lambda e: (e["sort"], e["order"]), reverse=True)
    by_slug = {e["slug"]: e for e in events}
    assert len(by_slug) == len(events), "duplicate event slugs"

    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(ROOT / "static", DIST / "assets")
    if SITE != ROOT and (SITE / "static").exists():
        shutil.copytree(SITE / "static", DIST / "assets", dirs_exist_ok=True)
    shutil.move(DIST / "assets" / "favicon.svg", DIST / "favicon.svg")  # browsers look for it at the site root
    if (SITE / "legacy_files").exists():
        shutil.copytree(SITE / "legacy_files", DIST, dirs_exist_ok=True)

    by_year = defaultdict(list)
    by_speaker = defaultdict(list)
    for e in events:
        by_year[e["year"]].append(e)
        for n in e["speakers"]:
            by_speaker[n].append(e)
        write(f"events/{e['slug']}/index.html", event_page(e, by_slug))
    years = sorted(by_year, reverse=True)
    total_talks = sum(len(e["talks"]) for e in events)

    for y in years:
        write(f"archive/{y}/index.html", year_page(y, by_year[y], years))
    tiles = "".join(
        f'<a class="tile" href="{url(f"archive/{y}/")}"><strong>{y}</strong><span>{plural(len(by_year[y]), "event")}</span></a>'
        for y in years)
    write("archive/index.html", page("Archive", f"""<div class="wrap">
  <header class="page-head"><p class="eyebrow">Archive</p><h1>Every year, back to {CONFIG.get('since', 2012)}</h1>
  <p class="facts">{plural(len(events), 'event')} · {plural(total_talks, 'presentation')}</p></header>
  <div class="tiles">{tiles}</div></div>""", "archive/"))

    # speakers
    def talks_by(name):
        return sum(1 for e in by_speaker[name] for t in e["talks"] if not t["speakers"] or name in t["speakers"])
    ranked = sorted(by_speaker, key=lambda n: (-talks_by(n), n))
    speaker_tiles = "".join(
        f'<a class="tile" href="{url("speakers/" + slugify(n) + "/")}"><strong>{esc(n)}</strong>'
        f'<span>{plural(talks_by(n), "presentation")}</span></a>' for n in ranked)
    write("speakers/index.html", page("Speakers", f"""<div class="wrap">
  <header class="page-head"><p class="eyebrow">Speakers</p><h1>Browse by speaker</h1>
  <p class="facts">{plural(len(ranked), 'speaker')}</p></header>
  <div class="tiles">{speaker_tiles}</div></div>""", "speakers/"))
    for n in ranked:
        groups = defaultdict(list)
        for e in by_speaker[n]:
            groups[e["year"]].append(e)
        years_spoken = sorted(groups, reverse=True)
        sections = "".join(f'<section class="month"><h2>{y}</h2>{grid(groups[y])}</section>' for y in years_spoken)

        # every presentation by this speaker, newest first, each with the event it was given at
        def rows(e):
            where = e["title"] + (f", {e['location']}" if e["location"] else "")
            return "".join(f"""<li data-text="{esc((t['title'] + ' ' + where + ' ' + str(e['year'])).lower())}">
  <span class="p-date">{esc(t['date_text'] or e['date_text'])}</span>
  <a class="p-title" href="{url('events/' + e['slug'] + '/')}#talk-{i}">{esc(t['title'])}</a>
  <a class="p-event" href="{url('events/' + e['slug'] + '/')}">{esc(where)}</a>
</li>""" for i, t in enumerate(e["talks"], 1) if not t["speakers"] or n in t["speakers"])
        listing = "".join(
            f'<section class="month" id="y{y}"><h2>{y}</h2><ol class="p-list">{"".join(rows(e) for e in groups[y])}</ol></section>'
            for y in years_spoken)
        jump = "".join(f'<a href="#y{y}">{y}</a>' for y in years_spoken)
        write(f"speakers/{slugify(n)}/index.html", page(n, f"""<div class="wrap">
  <header class="page-head"><p class="eyebrow"><a href="{url('speakers/')}">Speakers</a></p><h1>{esc(n)}</h1>
  <p class="facts">{plural(talks_by(n), 'presentation')} across {plural(len(by_speaker[n]), 'event')}</p></header>
  <div class="views" role="tablist" aria-label="How to list">
    <button type="button" class="chip is-on" role="tab" aria-selected="true" data-view="presentations">All presentations <span class="muted">{talks_by(n):,}</span></button>
    <button type="button" class="chip" role="tab" aria-selected="false" data-view="events">By event <span class="muted">{len(by_speaker[n]):,}</span></button>
  </div>
  <section class="view" id="view-presentations">
    <div class="p-tools">
      <label class="sr" for="p-find">Find a presentation by {esc(n)}</label>
      <input id="p-find" type="search" placeholder="Find a presentation by title, event or year" autocomplete="off">
      <nav class="years" aria-label="Jump to year">{jump}</nav>
    </div>
    <p class="facts" id="p-none" hidden>No presentations match.</p>
    {listing}
  </section>
  <section class="view" id="view-events" hidden>{sections}</section>
</div>""", "speakers/"))

    # home
    lantern = f"""<div class="hero-art"><div class="lamp">
    <img src="{asset('lantern.webp')}" alt="" width="460" height="900">
    {FLAME}
  </div></div>""" if CONFIG.get("lantern", True) else ""
    lede = CONFIG.get("lede", "{talks:,} recorded presentations from {events:,} meetings, camp meetings and schools\n"
                              "      since {first}, catalogued by year, event and speaker.").format(
        talks=total_talks, events=len(events), first=min(years))
    speakers_block = f"""
  <section class="block">
    <div class="block-head"><h2>Speakers</h2><a href="{url('speakers/')}">All {len(ranked)} speakers →</a></div>
    <div class="chips">{{top}}</div>
  </section>""" if len(ranked) > 1 else ""
    top = "".join(f'<a class="chip" href="{url("speakers/" + slugify(n) + "/")}">{esc(n)} '
                  f'<span class="muted">{talks_by(n)}</span></a>' for n in ranked[:14])
    write("index.html", page("", f"""<section class="hero">
  {night_sky()}
  {lantern}
  <div class="wrap">
    <h1>{esc(CONFIG.get('motto') or CONFIG['site_name'])}</h1>
    <p class="lede">{lede}</p>
    <form class="hero-search" action="{url('search/')}" role="search">
      <label class="sr" for="q-hero">Search presentations</label>
      {ICONS['search']}<input id="q-hero" name="q" type="search" placeholder="Search by title, speaker or place" autocomplete="off">
      <button type="submit">Search</button>
    </form>
  </div>
</section>
<div class="wrap">
  <section class="block">
    <div class="block-head"><h2>Latest</h2><a href="{url(f'archive/{years[0]}/')}">All of {years[0]} →</a></div>
    {grid(events[:8])}
  </section>{speakers_block.replace("{top}", top)}
  <section class="block">
    <div class="block-head"><h2>Browse by year</h2></div>
    <div class="tiles">{tiles}</div>
  </section>
</div>""", "", bar_search=False, over_hero=True))

    if NETFLIX:
        write("index.html", netflix_home(events, by_year, by_speaker, ranked, years, total_talks))

    # search
    index = [[t["title"], t["speaker"] or ", ".join(e["speakers"]), t["date_text"] or e["date_text"],
              e["title"] + (f", {e['location']}" if e["location"] else ""), e["slug"], i, t["videos"][0]]
             for e in events for i, t in enumerate(e["talks"], 1)]
    write("assets/search.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    write("search/index.html", page("Search", f"""<div class="wrap">
  <header class="page-head"><p class="eyebrow">Search</p><h1>Search {total_talks:,} presentations</h1></header>
  <form class="hero-search on-page" role="search" id="search-form">
    <label class="sr" for="q">Search presentations</label>
    {ICONS['search']}<input id="q" name="q" type="search" placeholder="Search by title, speaker or place" autocomplete="off" autofocus>
  </form>
  <p class="facts" id="search-status" aria-live="polite"></p>
  <ol class="results" id="results" data-index="{url('assets/search.json')}" data-events="{url('events/')}"></ol>
</div>""", bar_search=False))

    # resources
    resources = json.loads((SITE / "data" / "resources.json").read_text())
    def resource(item):
        href = item["href"] if item["href"].startswith("http") else url(item["href"])
        note = f'<span class="muted"> ({esc(item["note"])})</span>' if item.get("note") else ""
        return f'<li><a href="{esc(href)}">{esc(item["label"])}</a>{note}</li>'
    blocks = "".join(
        f'<section class="block"><div class="block-head"><h2>{esc(g["title"])}</h2></div>'
        f'<ul class="link-list">{"".join(resource(i) for i in g["items"])}</ul></section>' for g in resources)
    # with nothing listed in resources.json, the page says it is being put together
    heading = "Notes and related sites" if resources else "Under construction"
    blocks = blocks or '<section class="block"><p>This page is being rebuilt. Please check back soon.</p></section>'
    write("resources/index.html", page("Resources", f"""<div class="wrap">
  <header class="page-head"><p class="eyebrow">Resources</p><h1>{heading}</h1></header>
  {blocks}</div>""", "resources/"))

    contact = CONFIG.get("contact")
    if contact:
        email = esc(contact["email"])
        write("contact/index.html", page("Contact", f"""<div class="wrap">
  <header class="page-head"><p class="eyebrow">Contact</p><h1>Contact</h1></header>
  <section class="block"><p>{esc(contact["text"])}</p><p><a href="mailto:{email}">{email}</a></p></section></div>""", "contact/"))

    # old addresses keep working
    def redirect(old, new):
        write(old, f'<!doctype html><meta charset="utf-8"><title>Moved</title>'
                   f'<link rel="canonical" href="{url(new)}"><meta http-equiv="refresh" content="0; url={url(new)}">'
                   f'<p>This page has moved to <a href="{url(new)}">{url(new)}</a>.</p>')
    for e in legacy:
        redirect(f"{e['slug']}.html", f"events/{e['slug']}/")
    if CONFIG.get("year_redirects", True):
        for y in range(2012, max(years) + 1):
            redirect(f"{y}.html", f"archive/{y}/" if y in by_year else "archive/")
    for old, new in CONFIG.get("redirects", {"newvideos.html": "", "links.html": "resources/"}).items():
        redirect(old, new)

    print(f"{len(events)} events ({len(legacy)} from the old site, {len(channel)} from the channel), "
          f"{total_talks} presentations, {len(ranked)} speakers; {len(imported) - len(legacy)} old pages left out")
    for reason, count in tally.most_common():
        print(f"  {count:5}  {reason}")


if __name__ == "__main__":
    main()
