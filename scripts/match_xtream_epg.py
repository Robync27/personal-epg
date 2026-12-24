#!/usr/bin/env python3
"""Create a review-only Xtream-to-XMLTV matching report.

This tool never edits XMLTV, playlists, alias configuration, or production outputs.
Exact EPG ID matches are distinguished from suggestions; name matches require review.
"""
import argparse
import csv
import gzip
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def norm(value):
    """Normalize punctuation/case/spacing without removing region or HD/SD tokens."""
    value = (value or "").casefold()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def read_xmltv(path):
    path = Path(path)
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    with opener(path, "rb") as stream:
        root = ET.parse(stream).getroot()
    if root.tag != "tv":
        raise ValueError("Input is not an XMLTV <tv> document")
    channels = {}
    names = defaultdict(list)
    for channel in root.findall("channel"):
        cid = (channel.get("id") or "").strip()
        if not cid:
            continue
        channels[cid] = [
            (node.text or "").strip()
            for node in channel.findall("display-name")
            if (node.text or "").strip()
        ]
        for name in channels[cid]:
            key = norm(name)
            if key:
                names[key].append(cid)
    return channels, names


def read_provider_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = {"channel_name", "epg_channel_id"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError("CSV must contain channel_name and epg_channel_id columns")
        return list(reader)


def analyze(provider_rows, channels, names, alias_path=None):
    aliases = {}
    if alias_path:
        data = json.loads(Path(alias_path).read_text(encoding="utf-8"))
        aliases = data.get("aliases", {})
    stream_counts = defaultdict(int)
    for row in provider_rows:
        sid = (row.get("stream_id") or "").strip()
        if sid:
            stream_counts[sid] += 1

    report = []
    for row in provider_rows:
        name = (row.get("channel_name") or "").strip()
        epg_id = (row.get("epg_channel_id") or "").strip()
        stream_id = (row.get("stream_id") or "").strip()
        result = {
            "channel_name": name,
            "provider_epg_id": epg_id,
            "stream_id": stream_id,
            "status": "",
            "xmltv_id": "",
            "candidate_ids": "",
            "reason": "",
        }
        if epg_id and epg_id in channels:
            result.update(status="EXACT_ID_MATCH", xmltv_id=epg_id,
                          reason="Provider EPG ID exactly exists in XMLTV.")
        else:
            configured = aliases.get(epg_id, {}) if epg_id else {}
            sources = configured.get("source_ids", []) if isinstance(configured, dict) else []
            available = sorted({sid for sid in sources if sid in channels})
            if len(available) == 1:
                result.update(status="REVIEW_CONFIGURED_ALIAS", candidate_ids=";".join(available),
                              reason="Existing provider alias config points to one available XMLTV ID; review before enabling.")
            elif len(available) > 1:
                result.update(status="AMBIGUOUS_CONFIGURED_ALIAS", candidate_ids=";".join(available),
                              reason="Existing provider alias config has multiple available source IDs.")
            else:
                key = norm(name)
                candidates = sorted(set(names.get(key, []))) if key else []
                if len(candidates) == 1:
                    result.update(status="REVIEW_NAME_MATCH", candidate_ids=candidates[0],
                                  reason="Unique normalized display-name match only; not safe for automatic assignment.")
                elif len(candidates) > 1:
                    result.update(status="AMBIGUOUS_NAME_MATCH", candidate_ids=";".join(candidates),
                                  reason="Several XMLTV channels share this normalized display name.")
                else:
                    result.update(status="NO_MATCH", reason="No exact ID or unique name candidate found.")
        if stream_id and stream_counts[stream_id] > 1:
            result["reason"] += " Duplicate provider stream_id appears in inventory."
            if result["status"] == "EXACT_ID_MATCH":
                result["status"] = "EXACT_ID_MATCH_DUPLICATE_STREAM"
        report.append(result)
    return report


def write_report(rows, csv_path, json_path):
    fields = ["channel_name", "provider_epg_id", "stream_id", "status",
              "xmltv_id", "candidate_ids", "reason"]
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    counts = defaultdict(int)
    for row in rows:
        counts[row["status"]] += 1
    summary = {
        "provider_channels": len(rows),
        "status_counts": dict(sorted(counts.items())),
        "automatic_changes_made": 0,
        "production_files_modified": False,
        "note": "Review-only report. No mapping or XMLTV file was changed."
    }
    Path(json_path).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider-csv", required=True)
    parser.add_argument("--xmltv", required=True, help="Published XMLTV .xml or .gz file")
    parser.add_argument("--aliases", help="Optional config/provider_channel_aliases.json")
    parser.add_argument("--report-csv", default="xtream_epg_match_review.csv")
    parser.add_argument("--summary-json", default="xtream_epg_match_summary.json")
    args = parser.parse_args()
    rows = analyze(read_provider_csv(args.provider_csv), *read_xmltv(args.xmltv), args.aliases)
    summary = write_report(rows, args.report_csv, args.summary_json)
    print(json.dumps(summary, indent=2))
    print(f"Review CSV: {args.report_csv}")
    print(f"Summary: {args.summary_json}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, json.JSONDecodeError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
