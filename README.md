# The Midnight Cry

Published on GitHub Pages by `.github/workflows/publish.yml`: every Wednesday it adds new videos from the channels, and any push to `main` rebuilds the site.

Static site for themidnightcry.co.uk. Python 3 standard library only; no install step.

    python3 scripts/fetch_youtube.py   # pull new videos from the channel into data/youtube.json
    python3 scripts/build.py           # write the site to dist/
    python3 -m http.server 8137 --directory dist   # preview at http://127.0.0.1:8137

- `data/config.json` – site name and the YouTube channels to follow. The first channel listed wins when the same presentation is on several.
- `data/speakers.json` – `keep` lists the only speakers shown on the site; `aliases` maps names in video titles to the names shown.
- `data/resources.json` – the Resources page.
- `data/legacy.json` – the 402 hand-made pages from the old site, imported once by `scripts/import_legacy.py`. Edit this file directly from now on. (The mirror of the old site it was imported from is not kept in this repository.)
- `legacy_files/` – PDFs from the old site, published at their original addresses.

`fetch_youtube.py` uses the official YouTube Data API when `YT_API_KEY` is set and otherwise reads the public channel page.

Channel uploads are grouped into events by the place tag at the end of the title (e.g. `TIN UK`), or the event line of the description when there is none; talks more than four days apart start a new event.

Only English presentations by the kept speakers are published. The other channels word their titles differently, so `scripts/other_channels.py` finds the speaker's name in each title; Eden to Eden videos count only when labelled English.

`python3 scripts/build.py --netflix` writes the alternative streaming-style design to `dist-netflix/`.

The same generator builds danielandrevelationseminars.com from that repository's own data: `SITE_ROOT=<its folder> python3 scripts/build.py`. Options in its `data/config.json` (motto, lantern, nav, contact, redirects and so on) default to this site's behaviour, so leave them out here.
