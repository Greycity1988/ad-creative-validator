"""Tests for monitor_specs.py. Run: python3 -m unittest scripts/test_monitor_specs.py"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monitor_specs as m  # noqa: E402


def html(*rows):
    return ("<html><head><script>var x=1</script></head><body><nav>Home Help 12 views</nav>"
            + "".join(f"<tr><td>{r}</td></tr>" for r in rows) + "</body></html>").encode()


class SpecLinesTest(unittest.TestCase):
    def lines(self, body):
        return m.spec_lines(m.page_lines(body, "text/html", "utf-8"))

    def test_keeps_spec_rows_with_their_numbers(self):
        got = self.lines(html("Resolution: 1440 x 1800 pixels", "Maximum File Size: 30MB", "Ratio: 4:5",
                              "File Type: JPG or PNG", "Use movement and sound to tell your brand story."))
        self.assertEqual(got, ["Resolution: 1440 x 1800 pixels", "Maximum File Size: 30MB", "Ratio: 4:5",
                               "File Type: JPG or PNG"])

    def test_ignores_menus_counters_and_scripts(self):
        self.assertEqual(self.lines(html("Updated 3 days ago", "Read more")), [])

    def test_korean_spec_rows(self):
        got = self.lines(html("이미지 사이즈", "720x360px", "최대 200KB", "PNG, JPG(PSD 함께 전달)", "필수 제작"))
        self.assertEqual(got, ["이미지 사이즈", "720x360px", "최대 200KB", "PNG, JPG(PSD 함께 전달)"])


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "specs").mkdir()
        self.saved = (m.SPECS_DIR, m.DATA_DIR, m.SNAPSHOT_FILE, m.CHANGES_FILE, m.fetch_url_content)
        m.SPECS_DIR, m.DATA_DIR = self.tmp / "specs", self.tmp / "data"
        m.SNAPSHOT_FILE, m.CHANGES_FILE = m.DATA_DIR / "snap.json", m.DATA_DIR / "changes.json"
        self.pages = {}

        def fetch(url):
            lines = self.pages[url]
            if lines is None:
                return {"success": False, "status": 403, "spec_lines": [], "content_hash": None, "error": "HTTP 403: Forbidden"}
            return {"success": True, "status": 200, "spec_lines": lines, "content_hash": m.fingerprint(lines), "error": None}

        m.fetch_url_content = fetch

    def tearDown(self):
        m.SPECS_DIR, m.DATA_DIR, m.SNAPSHOT_FILE, m.CHANGES_FILE, m.fetch_url_content = self.saved
        shutil.rmtree(self.tmp)

    def spec(self, pid, url, extra=""):
        (m.SPECS_DIR / f"{pid}.yaml").write_text(f"platform: {pid}\nofficial_source_url: '{url}'\n{extra}", encoding="utf-8")

    def run_monitor(self, update=False):
        with contextlib.redirect_stdout(io.StringIO()):
            m.run_monitor(update_baseline=update)
        return json.loads(m.CHANGES_FILE.read_text())

    def baseline(self, pid, url, lines):
        self.spec(pid, url)
        self.pages[url] = lines
        self.run_monitor(update=True)

    def test_unchanged_specs_are_not_a_change(self):
        self.baseline("a", "https://a.example/guide", ["Max file size: 30MB", "1080 x 1080 pixels"])
        out = self.run_monitor()
        self.assertEqual((out["changes"], out["no_baseline"]), ([], []))

    def test_a_changed_number_is_reported_with_the_lines(self):
        self.baseline("a", "https://a.example/guide", ["Max file size: 300KB", "720x360px"])
        self.pages["https://a.example/guide"] = ["Max file size: 500KB", "720x360px"]
        out = self.run_monitor()
        self.assertEqual(len(out["changes"]), 1)
        c = out["changes"][0]
        self.assertEqual((c["removed"], c["added"]), (["Max file size: 300KB"], ["Max file size: 500KB"]))

    def test_new_address_needs_a_baseline_not_a_review(self):
        self.baseline("a", "https://a.example", ["300x250"])
        self.spec("a", "https://a.example/new-guide")
        self.pages["https://a.example/new-guide"] = ["728x90"]
        out = self.run_monitor()
        self.assertEqual(out["changes"], [])
        self.assertIn("https://a.example", out["no_baseline"][0]["message"])

    def test_baseline_taken_the_old_way_needs_a_new_one(self):
        m.DATA_DIR.mkdir()
        m.SNAPSHOT_FILE.write_text(json.dumps({"a": {"url": "https://a.example/guide", "content_hash": "old"}}))
        self.spec("a", "https://a.example/guide")
        self.pages["https://a.example/guide"] = ["300x250"]
        out = self.run_monitor()
        self.assertEqual(out["changes"], [])
        self.assertIn("비교 방식", out["no_baseline"][0]["message"])

    def test_no_public_page_or_pdf_only_is_excluded(self):
        self.spec("a", "")
        self.spec("b", "https://b.example/download", "monitor_exclude: 규격이 PDF로만 제공됨\n")
        out = self.run_monitor()
        self.assertEqual({r["id"]: r["message"] for r in out["excluded"]},
                         {"a": "공개 출처 주소 없음", "b": "규격이 PDF로만 제공됨"})
        self.assertEqual(out["unchecked"], [])

    def test_page_without_spec_lines_is_unreadable(self):
        self.spec("a", "https://a.example")
        self.pages["https://a.example"] = []
        self.assertEqual(self.run_monitor()["unchecked"][0]["status"], "UNREADABLE")

    def test_update_baseline_drops_platforms_no_longer_monitored(self):
        self.baseline("a", "https://a.example/guide", ["300x250"])
        self.spec("a", "")
        self.run_monitor(update=True)
        self.assertEqual(json.loads(m.SNAPSHOT_FILE.read_text()), {})

    def test_a_blocked_page_keeps_its_baseline(self):
        self.baseline("a", "https://a.example/guide", ["300x250"])
        self.pages["https://a.example/guide"] = None
        self.run_monitor(update=True)
        self.assertIn("a", json.loads(m.SNAPSHOT_FILE.read_text()))

    def test_documents_close_to_12_months_are_listed(self):
        from datetime import date
        self.spec("a", "", "placements:\n"
                  "- {name: old, source_type: official_document, verified: true, source_date: '2025-12-20'}\n"
                  "- {name: new, source_type: official_document, verified: true, source_date: '2026-11-01'}\n"
                  "- {name: waiting, source_type: official_document, verified: true, needs_confirmation: true, source_date: '2025-01-01'}\n")
        got = m.expiring_documents(today=date(2026, 12, 2))
        self.assertEqual([(e["source_date"], e["placements"], e["days_left"]) for e in got], [("2025-12-20", 1, 18)])

    def test_a_confirmed_latest_edition_counts_from_the_check(self):
        from datetime import date
        self.spec("a", "", "placements:\n"
                  "- {name: tnk, source_type: official_document, verified: true, source_date: '2025-12-01', latest_confirmed: '2026-12-02'}\n")
        self.assertEqual(m.expiring_documents(today=date(2026, 12, 2)), [])
        self.assertEqual(len(m.expiring_documents(today=date(2027, 11, 20))), 1)


if __name__ == "__main__":
    unittest.main()
