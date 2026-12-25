"""Helpers shared by the import and build scripts."""
import html
import re
import unicodedata

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
MONTH_NAMES = [m.capitalize() for m in MONTHS]
_MONTH_RE = "|".join(f"{m}|{m[:3]}" for m in MONTHS) + "|sept"


def month_number(text):
    return next(i + 1 for i, m in enumerate(MONTHS) if m.startswith(text.lower()[:3]))


def parse_date(text, default_year=None):
    """Return the first date found in free text as (year, month, day); month/day are 0 when unknown."""
    text = text or ""
    m = re.search(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})(?!\d)", text)  # 2026-10-03
    if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(3)) <= 31:
        return tuple(int(g) for g in m.groups())
    m = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})\b", text)  # 26-03-2022, 19/02/19, 2.11.19
    if m:
        d, mo, y = (int(g) for g in m.groups())
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return (y + 2000 if y < 100 else y, mo, d)
    year = re.search(r"\b(20[012]\d)\b", text)
    year = int(year.group(1)) if year else default_year
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*[-–]\s*\d{{1,2}}(?:st|nd|rd|th)?)?\s+({_MONTH_RE})\b", text, re.I)
    if m and year:
        return (year, month_number(m.group(2)), int(m.group(1)))
    m = re.search(rf"\b({_MONTH_RE})\b\.?\s*(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*[:/])", text, re.I)  # July 27, 2024
    if m and year and int(m.group(2)) <= 31:
        return (year, month_number(m.group(1)), int(m.group(2)))
    m = re.search(rf"\b({_MONTH_RE})\b", text, re.I)
    if m and year:
        return (year, month_number(m.group(1)), 0)
    return (year, 0, 0) if year else None


def iso(date):
    return "%04d-%02d-%02d" % date if date else ""


def pretty_date(date):
    if not date:
        return ""
    y, m, d = date
    if not m:
        return str(y)
    return f"{d} {MONTH_NAMES[m - 1]} {y}" if d else f"{MONTH_NAMES[m - 1]} {y}"


def pretty_range(start, end):
    if not end or end == start or not (start[2] and end[2]):
        return pretty_date(start)
    if start[:2] == end[:2]:
        return f"{start[2]}-{end[2]} {MONTH_NAMES[start[1] - 1]} {start[0]}"
    if start[0] == end[0]:
        return f"{start[2]} {MONTH_NAMES[start[1] - 1]} - {pretty_date(end)}"
    return f"{pretty_date(start)} - {pretty_date(end)}"


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def clean(text):
    """Strip tags and collapse whitespace from an HTML fragment."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


esc = html.escape
