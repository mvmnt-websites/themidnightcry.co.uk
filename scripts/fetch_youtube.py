#!/usr/bin/env python3
"""Fetch every followed channel's video list into data/youtube.json.

With YT_API_KEY set, uses the official YouTube Data API (what the scheduled
job should use). Without it, falls back to reading the public channel page,
which is fine for local work but can break whenever YouTube changes its markup.

Existing entries are kept, so a video that is later removed from the channel
stays in the catalogue until deleted by hand.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "youtube.json"
CONFIG = json.loads((ROOT / "data" / "config.json").read_text())
# The first channel listed is the preferred source when the same presentation is on several.
CHANNELS = CONFIG["channels"]
UA = "Mozilla/5.0 (themidnightcry.co.uk catalogue builder)"


def curl(url, body=None):
    # curl rather than urllib: python.org builds on macOS often ship without CA certs
    cmd = ["curl", "-sS", "--fail", "-A", UA, "-H", "Accept-Language: en-GB", "-H", "Cookie: SOCS=CAI"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", json.dumps(body)]
    return subprocess.run(cmd + [url], capture_output=True, text=True, timeout=90, check=True).stdout


def fetch_api(key, channel_id):
    uploads = "UU" + channel_id[2:]
    videos, token = [], ""
    while True:
        q = {"part": "snippet,contentDetails", "playlistId": uploads, "maxResults": 50, "key": key}
        if token:
            q["pageToken"] = token
        page = json.loads(curl("https://www.googleapis.com/youtube/v3/playlistItems?" + urllib.parse.urlencode(q)))
        for item in page["items"]:
            s = item["snippet"]
            videos.append({
                "id": item["contentDetails"]["videoId"],
                "title": s["title"],
                "published": item["contentDetails"].get("videoPublishedAt", s["publishedAt"])[:10],
                "description": s.get("description", ""),
            })
        token = page.get("nextPageToken")
        if not token:
            return videos


def _texts(node, acc):
    if isinstance(node, dict):
        if isinstance(node.get("content"), str):
            acc.append(node["content"])
        if isinstance(node.get("text"), str):
            acc.append(node["text"])
        for v in node.values():
            _texts(v, acc)
    elif isinstance(node, list):
        for v in node:
            _texts(v, acc)


def _collect(node, videos, tokens):
    if isinstance(node, dict):
        lock = node.get("lockupViewModel")
        if lock and "VIDEO" in lock.get("contentType", ""):
            texts = []
            _texts(lock, texts)
            duration = next((t for t in texts if re.fullmatch(r"(\d+:)?\d{1,2}:\d{2}", t)), None)
            title = next((t for t in texts if t != duration), None)
            if title:
                videos[lock["contentId"]] = {"id": lock["contentId"], "title": title, "duration": duration}
        if "continuationCommand" in node:
            tokens.append(node["continuationCommand"]["token"])
        for v in node.values():
            _collect(v, videos, tokens)
    elif isinstance(node, list):
        for v in node:
            _collect(v, videos, tokens)


def fetch_scrape(channel_id):
    html = curl(f"https://www.youtube.com/channel/{channel_id}/videos")
    key = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html).group(1)
    version = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html).group(1)
    data = json.loads(re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S).group(1))
    videos, tokens = {}, []
    _collect(data, videos, tokens)
    while tokens:
        token = max(tokens, key=len)  # the grid's paging token is far longer than the others
        tokens = []
        body = {"context": {"client": {"clientName": "WEB", "clientVersion": version, "hl": "en-GB", "gl": "GB"}},
                "continuation": token}
        before = len(videos)
        _collect(json.loads(curl(f"https://www.youtube.com/youtubei/v1/browse?key={key}&prettyPrint=false", body)),
                 videos, tokens)
        if len(videos) == before:
            break
        print(f"  {len(videos)} videos…", file=sys.stderr)
        time.sleep(0.25)
    return list(videos.values())


def scrape_details(video):
    """Fill in description and publish date, which the channel listing doesn't carry."""
    body = {"context": {"client": {"clientName": "WEB", "clientVersion": "2.20260101.00.00", "hl": "en-GB"}},
            "videoId": video["id"]}
    try:
        data = json.loads(curl("https://www.youtube.com/youtubei/v1/player?prettyPrint=false", body))
    except (subprocess.SubprocessError, ValueError):
        return
    details = data.get("videoDetails") or {}
    if "shortDescription" in details:
        video["description"] = details["shortDescription"]
        micro = data.get("microformat", {}).get("playerMicroformatRenderer", {})
        video["published"] = (micro.get("publishDate") or "")[:10]


def main():
    key = os.environ.get("YT_API_KEY")
    fetched = []
    for channel in CHANNELS:
        # YouTube sometimes answers an automated visitor with a page that has no video list. Try twice, then
        # leave the channel for next week: the catalogue keeps its videos, and the site is still published.
        for attempt in (1, 2):
            try:
                videos = fetch_api(key, channel["id"]) if key else fetch_scrape(channel["id"])
                break
            except Exception as error:  # noqa: BLE001  (any failure here only means "try again next week")
                print(f"{channel['name']}: attempt {attempt} failed ({type(error).__name__}: {error})", file=sys.stderr)
                videos = None
                time.sleep(20)
        if videos is None:
            print(f"::warning::{channel['name']} could not be read this time; its new videos will come next run")
            continue
        print(f"{channel['name']}: {len(videos)} videos", file=sys.stderr)
        fetched += [{**v, "channel": channel["handle"]} for v in videos]
    known = {v["id"]: v for v in json.loads(OUT.read_text())} if OUT.exists() else {}
    new = [v["id"] for v in fetched if v["id"] not in known]
    for v in fetched:
        known[v["id"]] = {**known.get(v["id"], {}), **v}
    missing = [v for v in known.values() if "description" not in v]
    if missing:
        with ThreadPoolExecutor(3) as pool:  # more than this and YouTube starts refusing
            list(pool.map(scrape_details, missing))
    OUT.write_text(json.dumps(list(known.values()), ensure_ascii=False, indent=1) + "\n")
    print(f"{len(fetched)} on the channels, {len(new)} new, {len(known)} in catalogue")


if __name__ == "__main__":
    main()
