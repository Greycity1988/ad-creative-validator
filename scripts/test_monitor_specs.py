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


def page(hash_):
    return {"status": 200, "success": True, "content_hash": hash_, "content_length": 5000,
            "etag": "", "last_modified": "", "error": None}


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "specs").mkdir()
        self.saved = (m.SPECS_DIR, m.DATA_DIR, m.SNAPSHOT_FILE, m.CHANGES_FILE, m.fetch_url_content)
        m.SPECS_DIR, m.DATA_DIR = self.tmp / "specs", self.tmp / "data"
        m.SNAPSHOT_FILE, m.CHANGES_FILE = m.DATA_DIR / "snap.json", m.DATA_DIR / "changes.json"
        self.pages = {}
        m.fetch_url_content = lambda url: self.pages[url]

    def tearDown(self):
        m.SPECS_DIR, m.DATA_DIR, m.SNAPSHOT_FILE, m.CHANGES_FILE, m.fetch_url_content = self.saved
        shutil.rmtree(self.tmp)

    def spec(self, pid, url):
        (m.SPECS_DIR / f"{pid}.yaml").write_text(f"platform: {pid}\nofficial_source_url: '{url}'\n", encoding="utf-8")

    def baseline(self, **entries):
        m.DATA_DIR.mkdir(exist_ok=True)
        m.SNAPSHOT_FILE.write_text(json.dumps({pid: {"url": u, "content_hash": h} for pid, (u, h) in entries.items()}))

    def run_monitor(self, update=False):
        with contextlib.redirect_stdout(io.StringIO()):
            m.run_monitor(update_baseline=update)
        return json.loads(m.CHANGES_FILE.read_text())

    def test_changed_page_at_the_same_address_is_reported(self):
        self.spec("a", "https://a.example/guide")
        self.baseline(a=("https://a.example/guide", "old"))
        self.pages["https://a.example/guide"] = page("new")
        out = self.run_monitor()
        self.assertEqual([c["id"] for c in out["changes"]], ["a"])

    def test_new_address_needs_a_baseline_not_a_review(self):
        self.spec("a", "https://a.example/new-guide")
        self.baseline(a=("https://a.example", "old"))
        self.pages["https://a.example/new-guide"] = page("new")
        out = self.run_monitor()
        self.assertEqual(out["changes"], [])
        self.assertEqual([r["id"] for r in out["no_baseline"]], ["a"])
        self.assertIn("https://a.example", out["no_baseline"][0]["message"])

    def test_platform_without_any_baseline_is_listed(self):
        self.spec("a", "https://a.example/guide")
        self.baseline()
        self.pages["https://a.example/guide"] = page("x")
        out = self.run_monitor()
        self.assertEqual([r["id"] for r in out["no_baseline"]], ["a"])

    def test_update_baseline_takes_new_addresses_and_drops_removed_ones(self):
        self.spec("a", "https://a.example/new-guide")
        self.spec("b", "")
        self.baseline(a=("https://a.example", "old"), b=("https://b.example", "old"))
        self.pages["https://a.example/new-guide"] = page("new")
        self.run_monitor(update=True)
        snap = json.loads(m.SNAPSHOT_FILE.read_text())
        self.assertEqual(set(snap), {"a"})
        self.assertEqual((snap["a"]["url"], snap["a"]["content_hash"]), ("https://a.example/new-guide", "new"))
        out = self.run_monitor()
        self.assertEqual((out["changes"], out["no_baseline"]), ([], []))


if __name__ == "__main__":
    unittest.main()
