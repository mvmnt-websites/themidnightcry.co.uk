"""Read videos from the channels that don't follow the main channel's title template.

Each channel words its titles differently, so instead of one pattern this finds the speaker's
name in the title and treats what is left as the presentation title and the occasion.
"""
import re

from common import MONTH_NAMES, parse_date

_MONTH = r"(?:" + "|".join(f"{m}|{m[:3]}" for m in MONTH_NAMES) + r"|Sept)[a-zé]*\.?"
_DATES = re.compile(
    rf"\(?\b\d{{1,2}}[./-]\d{{1,2}}[./-](?:\d{{4}}|\d{{2}})\b\)?"
    rf"|\b20\d\d-\d{{1,2}}-\d{{1,2}}(?!\d)"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH},?\s+20\d\d\b"
    rf"|\b{_MONTH}\s*\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d\d\b"
    rf"|\b20\d\d\s+{_MONTH}\s+\d{{1,2}}\b", re.I)
_SURNAMES = r"(?:Biant|Baint|Giant|Lambert|Robinson|Ben[ií]tez(?:\s+Pacheco)?|den\s+Heijer|Sen|Nyoni|Sena)\b"
_EDGES = r"[\s|:;,.\-–#]+"
_NUMBER = re.compile(r"^\(?#?(\d{1,2})[ab]?(?:/\d{1,2})?(?:[.)]+|\s+[-–])\s*|^(0\d)\s+")

_WORDS = {
    "en": "the of and to is in a for what how why we you not are from with on part vs be or who when it that this by "
          "as at an do does our your god his her their can will was has have no my its into about than law".split(),
    "fr": "le la les des du de et un une est pour que qui dans au aux en ne pas partie nous vous sur ou à l d ce "
          "ces son sa ses notre votre être sont avec par quel quelle comment pourquoi loi dieu ère ème".split(),
    "nl": "de het een van en in is niet deel voor op met wat hoe waarom wij naar der zijn over dat die te ons je uw "
          "wet aan bij als ook nog maar deze dit".split(),
    "es": "el los las del y un una es por para que parte o os as do da em um uma não é como en la de el reino "
          "ley dios parte su sus nos".split(),
}


def is_english(title, text, strict=False):
    """Whether a video is the English recording, judged from its title; `text` is the cleaned presentation title.

    `strict` is for a channel that mostly titles in another language: a title with no telling words is then
    taken as not English.
    """
    marked = title.lower()
    if re.search(r"biling|spanish only|chinese|fran[cç]ais|vostfr|portugu|español", marked):
        return False
    if re.search(r"\benglish\b|\banglais\b", marked):
        return True
    words = re.findall(r"[a-zà-ÿ']+", text.lower())
    score = {lang: sum(w in vocab for w in words) for lang, vocab in _WORDS.items()}
    other = max(score["fr"], score["nl"], score["es"])
    if re.search(r"[àâçéèêëîïôùûœãõíóúñ]", text.lower()) and score["en"] <= other:
        return False
    if strict and score["en"] == other:
        return bool(re.fullmatch(r"(Q\s?&\s?A|Daniel|Acts|Revelation)\b.*", text))
    return score["en"] >= other


def _letters(text):
    return len(re.sub(r"[^A-Za-zÀ-ÿ]", "", re.sub(r"\([^)]*\)", "", text)))


_FRENCH_MONTHS = dict(zip("janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(),
                          MONTH_NAMES))
_PREFIX = re.compile(r"^(?:APS|CSOTP|WSF|Canadian School)[^:]*?(?::|\s[-–])\s+", re.I)


def _tidy(text):
    text = re.sub(r"\(\s*\)", " ", text)
    text = re.sub(rf"^{_EDGES}|{_EDGES}$", "", text)
    text = re.sub(r"\s+by(\s+Elder)?$|\s+Elder$|^by:?\s+", "", text, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(rf"^{_EDGES}|{_EDGES}$", "", text)).strip()


def parse_other(video, channel, keep):
    """Return the same shape as build.parse_video, or None when the video isn't an English presentation by a kept speaker."""
    raw = re.sub(r"\s+", " ", re.sub(r"[\u200b-\u200f\u2060\xa0]", " ", video["title"])).strip()
    found = [(m.start(), name) for name, pattern in keep.items() for m in re.finditer(pattern, raw)]
    # names that were only given as initials ("TL"), which more than one speaker can share
    guessed = {name for name, pattern in keep.items()
               if all(re.fullmatch(r"[A-Z]{2}", m.group(0)) for m in re.finditer(pattern, raw)) and re.search(pattern, raw)}
    if channel.get("speakers"):  # a channel taken only for some of the kept speakers
        found = [(at, name) for at, name in found if name in channel["speakers"]]
    if not found or re.search(r"Review of|[’']s Study", raw):  # someone else discussing a kept speaker's work
        return None
    # An "interpreted" channel records English talks with live interpretation and titles them in the
    # interpreter's language, so the title can't show whether it's English; only its Spanish copies are left out.
    interpreted = channel.get("interpreted", False)
    if interpreted and re.search(r"espanhol|espa[ñn]ol|spanish", raw, re.I):
        return None
    speakers = list(dict.fromkeys(name for _, name in sorted(found)))
    eden = channel["handle"] == "EDENAEDEN"
    # Eden to Eden posts an English and a French or bilingual recording of the same presentation and labels
    # each; its unlabelled older uploads are French or translated as they go, so only the labelled ones count.
    if eden and not re.search(r"\benglish\b|\banglais\b", raw, re.I):
        return None

    # the date in the title wins, even a partial one; old series were uploaded years after they were given
    dated = re.sub("|".join(_FRENCH_MONTHS), lambda m: _FRENCH_MONTHS[m.group(0).lower()], raw, flags=re.I)
    date = parse_date(dated)
    published = parse_date(video.get("published", ""))
    # A title that only gives a year or a month ("APS 2019") takes its day from the upload date when that
    # falls in the same year and month; otherwise the video can't be placed next to the others of its event.
    if date and not date[2] and published and published[0] == date[0] and date[1] in (0, published[1]):
        date = published
    date = date or published
    if not date:
        return None
    # "(21/01/19)" on a video uploaded in January 2020 among others dated 2020: the year was typed as last
    # year's. When the following year puts the talk shortly before its upload, that is the year meant.
    if date[2] and published and published[2] and published[0] == date[0] + 1:
        import datetime
        try:
            lag = (datetime.date(*published) - datetime.date(date[0] + 1, date[1], date[2])).days
        except ValueError:
            lag = -1
        if 0 <= lag <= 40:
            date = (date[0] + 1, date[1], date[2])

    text = _DATES.sub(" ", raw)
    name = re.search(keep[speakers[0]], text)
    before, after = text[:name.start()], re.sub(rf"^\s*{_SURNAMES}", "", text[name.end():], flags=re.I)
    after = re.sub(r"^[\s|:;.\-–)(/]*(?:\d{1,2}\s*[|:.\-–)]\s*)?[\s|:;.\-–)(/]*", "", after)
    n = _NUMBER.match(raw)
    if eden:  # "Occasion : 2. PB : Title"
        n = re.search(r"(?<!\d)(\d{1,3})\s*[.)]?\s*[:\-–|]?\s*$", before)
    piped = _letters(before) >= 3 and before.rstrip().endswith("|")  # "Title | Speaker | where and when"
    if _letters(after) >= 3 and not piped and (eden or _letters(after) >= _letters(before)):
        title, occasion = after, before
    else:
        title, occasion = before, ""
    title = _tidy(_PREFIX.sub("", _tidy(_NUMBER.sub("", _tidy(title)))))
    halves = [h for h in re.split(r"\s+/\s+", title) if _letters(h) >= 3]
    if len(halves) == 2:  # "Dutch title / English title"
        lean = [sum(w in _WORDS["en"] for w in h.lower().split()) - sum(w in _WORDS["nl"] for w in h.lower().split())
                for h in halves]
        title = halves[0] if lean[0] > lean[1] else halves[1]
    title = _tidy(re.sub(r"\s*[-–]?\s*\bEnglish version\b", "", title.lstrip("]"), flags=re.I))
    # what was left of a bracketed date: "(17/2/18 manhã 1) A Vontade" -> "A Vontade"
    title = _tidy(re.sub(r"^[^()]{1,20}\)\s*", "", title))
    if (_letters(title) < 2 and not re.fullmatch(r"(1[89]|20)\d\d", title)) or not (interpreted or is_english(raw, title, strict=channel["handle"] == "DEBministries")):
        return None
    occasion = re.sub(r"\b(English|Anglais|version)\b|(?<!\d)\d{1,3}\s*[.)]?\s*$", " ", _tidy(occasion), flags=re.I)
    occasion = _tidy(re.sub(r"^[\s\d\-–:]+", "", _tidy(occasion)))
    occasion = re.sub(r"^(EAE|E2E)(\s+(France|Fr))?$", "E2E France", occasion)
    heading = channel.get("heading") or ""
    return {"id": video["id"], "n": (n.group(1) or "").lstrip("0") if n and n.group(1) else "", "title": title,
            "speakers": speakers, "guessed": guessed, "date": date, "tag": heading,
            "series": "" if heading else (occasion if _letters(occasion) >= 3 else "E2E France"),
            "published": video.get("published", ""), "channel": channel["handle"]}
