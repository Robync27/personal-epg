#!/usr/bin/env python3
"""Release gate for FilmRise and Hollywood Suite schedule coverage."""
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

EXPECTED = {
    "FilmRise Food": ("filmrise", "food"),
    "FilmRise Free Movies": ("filmrise", "free movies"),
    "FilmRise Family": ("filmrise", "family"),
    "FilmRise Classic": ("filmrise", "classic"),
    "FilmRise True Crime": ("filmrise", "true crime"),
    "Hollywood Suite 70s+": ("hollywood suite", "70s"),
    "Hollywood Suite 80s & 90s": ("hollywood suite", "80s"),
    "Hollywood Suite 2000s": ("hollywood suite", "2000s"),
    "Hollywood Suite 2010s": ("hollywood suite", "2010s"),
}

def clean(value):
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()

def parse_stamp(value):
    value = value or ""
    for fmt in ("%Y%m%d%H%M%S %z",):
        try:
            return datetime.strptime(value, fmt).astimezone(timezone.utc)
        except ValueError:
            pass
    return None

def main():
    path = Path(sys.argv[1])
    root = ET.parse(path).getroot()
    now = datetime.now(timezone.utc)
    cutoff = now + timedelta(hours=48)
    channel_names = {}
    for channel in root.findall("channel"):
        cid = channel.get("id", "")
        name = " ".join((node.text or "") for node in channel.findall("display-name"))
        channel_names[cid] = clean(name)

    counts = Counter()
    for programme in root.findall("programme"):
        cid = programme.get("channel", "")
        title = (programme.findtext("title") or "").strip()
        start = parse_stamp(programme.get("start"))
        stop = parse_stamp(programme.get("stop"))
        if not title or not start or not stop or stop <= now or start >= cutoff:
            continue
        counts[cid] += 1

    failures = []
    for label, (brand, subtype) in EXPECTED.items():
        matches = [
            cid for cid, name in channel_names.items()
            if brand in name and subtype in name
        ]
        upcoming = sum(counts[cid] for cid in matches)
        print(f"{label}: {upcoming} upcoming listings across {len(matches)} matching channel record(s)")
        if not matches or upcoming == 0:
            failures.append(label)

    if failures:
        print("ERROR: required FilmRise / Hollywood Suite guide coverage is missing: " + ", ".join(failures), file=sys.stderr)
        return 1
    print("FilmRise and Hollywood Suite coverage verified.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
