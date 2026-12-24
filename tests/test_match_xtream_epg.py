import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.match_xtream_epg import analyze, norm, read_xmltv, write_report


class XtreamMatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.xml = self.root / "guide.xml"
        self.xml.write_text("""<?xml version="1.0"?>
<tv>
  <channel id="bbc-one-hd"><display-name>BBC One HD</display-name></channel>
  <channel id="bbc-one-scotland-hd"><display-name>BBC One Scotland HD</display-name></channel>
  <channel id="hbo-east"><display-name>HBO East</display-name></channel>
  <channel id="hbo-west"><display-name>HBO West</display-name></channel>
</tv>""", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_normalization_preserves_region_and_quality(self):
        self.assertEqual(norm("BBC-One HD"), "bbc one hd")
        self.assertNotEqual(norm("HBO East"), norm("HBO West"))
        self.assertNotEqual(norm("BBC One HD"), norm("BBC One SD"))

    def test_exact_id_is_the_only_automatic_match(self):
        channels, names = read_xmltv(self.xml)
        rows = [
            {"channel_name": "Different Label", "epg_channel_id": "bbc-one-hd", "stream_id": "1"},
            {"channel_name": "BBC One HD", "epg_channel_id": "", "stream_id": "2"},
            {"channel_name": "HBO", "epg_channel_id": "", "stream_id": "3"},
            {"channel_name": "Unknown", "epg_channel_id": "missing", "stream_id": "4"},
        ]
        report = analyze(rows, channels, names)
        self.assertEqual(report[0]["status"], "EXACT_ID_MATCH")
        self.assertEqual(report[1]["status"], "REVIEW_NAME_MATCH")
        self.assertEqual(report[2]["status"], "NO_MATCH")
        self.assertEqual(report[3]["status"], "NO_MATCH")

    def test_alias_candidate_requires_review(self):
        channels, names = read_xmltv(self.xml)
        aliases = self.root / "aliases.json"
        aliases.write_text(json.dumps({"aliases": {
            "hbo-east": {"label": "HBO East", "source_ids": ["provider-hbo", "not-present"]}
        }}), encoding="utf-8")
        row = [{"channel_name": "HBO East", "epg_channel_id": "provider-hbo", "stream_id": "7"}]
        result = analyze(row, channels, names, aliases)[0]
        self.assertEqual(result["status"], "REVIEW_CONFIGURED_ALIAS")
        self.assertEqual(result["candidate_ids"], "hbo-east")


    def test_verified_alias_schema_maps_provider_id_to_xmltv_id(self):
        channels, names = read_xmltv(self.xml)
        aliases = self.root / "verified.json"
        aliases.write_text(json.dumps({"aliases": {"provider-hbo": "hbo-east"}}), encoding="utf-8")
        row = [{"channel_name": "HBO East HD", "epg_channel_id": "provider-hbo", "stream_id": "70"}]
        result = analyze(row, channels, names, verified_alias_path=aliases)[0]
        self.assertEqual(result["status"], "REVIEW_CONFIGURED_ALIAS")
        self.assertEqual(result["candidate_ids"], "hbo-east")

    def test_conflicting_alias_sources_are_flagged_ambiguous(self):
        channels, names = read_xmltv(self.xml)
        verified = self.root / "verified.json"
        provider = self.root / "provider.json"
        verified.write_text(json.dumps({"aliases": {"provider-hbo": "hbo-east"}}), encoding="utf-8")
        provider.write_text(json.dumps({"aliases": {
            "hbo-west": {"label": "HBO West", "source_ids": ["provider-hbo"]}
        }}), encoding="utf-8")
        row = [{"channel_name": "HBO", "epg_channel_id": "provider-hbo", "stream_id": "71"}]
        result = analyze(row, channels, names, provider, verified)[0]
        self.assertEqual(result["status"], "AMBIGUOUS_CONFIGURED_ALIAS")
        self.assertEqual(result["candidate_ids"], "hbo-east;hbo-west")
\n    def test_ambiguous_name_is_not_auto_matched(self):
        channels, names = read_xmltv(self.xml)
        names["sports"] = ["sports-a", "sports-b"]
        row = [{"channel_name": "Sports", "epg_channel_id": "", "stream_id": "8"}]
        result = analyze(row, channels, names)[0]
        self.assertEqual(result["status"], "AMBIGUOUS_NAME_MATCH")
        self.assertEqual(result["xmltv_id"], "")

    def test_duplicate_stream_ids_are_flagged(self):
        channels, names = read_xmltv(self.xml)
        rows = [
            {"channel_name": "BBC One", "epg_channel_id": "bbc-one-hd", "stream_id": "9"},
            {"channel_name": "BBC One Alt", "epg_channel_id": "bbc-one-hd", "stream_id": "9"},
        ]
        report = analyze(rows, channels, names)
        self.assertTrue(all(r["status"] == "EXACT_ID_MATCH_DUPLICATE_STREAM" for r in report))

    def test_report_is_review_only(self):
        channels, names = read_xmltv(self.xml)
        rows = analyze([{"channel_name": "BBC One HD", "epg_channel_id": "bbc-one-hd", "stream_id": "1"}],
                       channels, names)
        csv_out, json_out = self.root / "review.csv", self.root / "summary.json"
        summary = write_report(rows, csv_out, json_out)
        self.assertEqual(summary["automatic_changes_made"], 0)
        self.assertFalse(summary["production_files_modified"])
        with csv_out.open(encoding="utf-8-sig") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 1)


if __name__ == "__main__":
    unittest.main()
