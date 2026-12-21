#!/usr/bin/env python3
"""
ACV spec monitor: checks the official guide page behind each backend/specs/*.yaml once a week and
reports pages whose spec lines changed, so a person can re-check the YAML against them.

Only the spec lines of a page are compared: lines that mention sizes, pixels, file sizes, ratios or
image formats, with their numbers kept. Menus, banners, view counts and A/B copy on the rest of the
page do not count as changes, while "300KB" becoming "500KB" does. The baseline keeps those lines, so
a report can show exactly which lines were added or removed.

A platform is left out of monitoring (EXCLUDED) when it has no public official_source_url, or when its
YAML sets `monitor_exclude: <reason>` (for example, the specs are only in a downloadable PDF).
"""

import argparse
import hashlib
import io
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
SPECS_DIR = ROOT_DIR / "backend" / "specs"
DATA_DIR = ROOT_DIR / "backend" / "data"
SNAPSHOT_FILE = DATA_DIR / "spec_snapshots.json"
CHANGES_FILE = DATA_DIR / "detected_changes.json"

# Identify honestly; no browser impersonation.
USER_AGENT = "ACV-spec-monitor/1.0 (+https://github.com/Greycity1988/ad-creative-validator)"

# Snapshots taken another way cannot be compared with this one: they need a new baseline.
METHOD = "spec-lines-v1"

MAX_LINE = 300  # longer "lines" are paragraphs of prose, not spec rows
MAX_DIFF_LINES = 10

_SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "head"}
_BLOCK_TAGS = {"p", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "br", "div", "section",
               "article", "dt", "dd", "caption", "figcaption", "pre", "blockquote", "table", "ul", "ol"}

# A spec line names a size, a file size, a ratio or an image format.
SPEC_RE = re.compile(
    r"\d+\s*(?:[x×*]|by)\s*\d+"          # 1200x628, 1200 × 628, 640 by 640
    r"|\d+\s*(?:px|pixels?|픽셀)"          # 600px, 600 pixels
    r"|\d+(?:\.\d+)?\s*(?:kb|mb|gb)\b"    # 150KB, 5 MB
    r"|\d+(?:\.\d+)?\s*:\s*\d+"           # 1.91:1, 9:16
    r"|\b(?:jpe?g|png|gif|webp|bmp)\b"     # formats
    r"|용량|해상도|비율|사이즈|aspect ratio|file size|resolution",
    re.IGNORECASE,
)


class _TextExtractor(HTMLParser):
    """Collects the visible text of a page, one block per line."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def page_lines(body: bytes, content_type: str, charset: str | None) -> list[str]:
    """Visible text of an HTML page or a PDF, as stripped non-empty lines."""
    if "pdf" in (content_type or "") or body[:4] == b"%PDF":
        try:
            from pypdf import PdfReader
        except ImportError:
            return []
        text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(body)).pages)
    else:
        parser = _TextExtractor()
        parser.feed(body.decode(charset or "utf-8", errors="replace"))
        text = "".join(parser.parts)
    return [re.sub(r"\s+", " ", line).strip() for line in text.split("\n") if line.strip()]


def spec_lines(lines: list[str]) -> list[str]:
    """The lines that carry specs, numbers kept, each once, in page order."""
    seen, out = set(), []
    for line in lines:
        if len(line) <= MAX_LINE and SPEC_RE.search(line) and line not in seen:
            seen.add(line)
            out.append(line)
    return out


def fingerprint(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def fetch_url_content(url: str, timeout: int = 20) -> dict:
    """Fetch the page (TLS verified) and return its spec lines.

    Accept is */*: Naver's file server answers 406 to "text/html,application/pdf" but serves the same PDF to */*.
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read()
            lines = page_lines(body, response.headers.get_content_type(), response.headers.get_content_charset())
            specs = spec_lines(lines)
            return {"success": True, "status": response.status, "spec_lines": specs,
                    "content_hash": fingerprint(specs), "error": None}
    except urllib.error.HTTPError as err:
        return {"success": False, "status": err.code, "spec_lines": [], "content_hash": None,
                "error": f"HTTP {err.code}: {err.reason}"}
    except Exception as err:
        return {"success": False, "status": 0, "spec_lines": [], "content_hash": None, "error": type(err).__name__}


def load_snapshots() -> dict:
    try:
        return json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_snapshots(snapshots: dict):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_FILE.write_text(json.dumps(snapshots, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def diff(old: list[str], new: list[str]) -> dict:
    old_set, new_set = set(old), set(new)
    added = [line for line in new if line not in old_set]
    removed = [line for line in old if line not in new_set]
    return {"added": added[:MAX_DIFF_LINES], "removed": removed[:MAX_DIFF_LINES],
            "added_count": len(added), "removed_count": len(removed)}


STALE_DAYS = 365   # verify_specs.py rejects an official document older than this unless it awaits confirmation
WARN_DAYS = 30     # warn this many days before a document reaches that age


def expiring_documents(today=None) -> list[dict]:
    """Official documents that reach STALE_DAYS within WARN_DAYS: re-confirm them before the audit fails."""
    from datetime import date
    today = today or date.today()
    found = {}
    for yf in sorted(SPECS_DIR.glob("*.yaml")):
        spec = yaml.safe_load(yf.read_text(encoding="utf-8")) or {}
        for p in spec.get("placements", []):
            if p.get("source_type") != "official_document" or not p.get("verified") or p.get("needs_confirmation"):
                continue
            try:
                d = date.fromisoformat(str(p.get("source_date"))[:10])
                if p.get("latest_confirmed"):  # still the newest edition as of that day
                    d = max(d, date.fromisoformat(str(p["latest_confirmed"])[:10]))
            except ValueError:
                continue
            days_left = STALE_DAYS - (today - d).days
            if days_left <= WARN_DAYS:
                key = (yf.stem, str(d))
                entry = found.setdefault(key, {"id": yf.stem, "name": spec.get("platform", yf.stem),
                                               "source_date": str(d), "days_left": days_left, "placements": 0})
                entry["placements"] += 1
    return sorted(found.values(), key=lambda e: e["days_left"])


def run_monitor(update_baseline: bool = False) -> int:
    snapshots = load_snapshots()
    changes, results = [], []
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    yaml_files = sorted(SPECS_DIR.glob("*.yaml"))
    print(f"🔍 Monitoring {len(yaml_files)} advertising platform specifications...")

    for yf in yaml_files:
        pid = yf.stem
        try:
            spec = yaml.safe_load(yf.read_text(encoding="utf-8")) or {}
        except Exception as err:
            print(f"❌ Error reading {yf.name}: {err}")
            continue

        pname = spec.get("platform", pid)
        url = (spec.get("official_source_url") or "").strip()
        excluded = spec.get("monitor_exclude") or ("" if url else "공개 출처 주소 없음")
        if excluded:
            results.append({"id": pid, "name": pname, "status": "EXCLUDED", "message": str(excluded), "url": url})
            continue

        res = fetch_url_content(url)
        if not res["success"]:
            results.append({"id": pid, "name": pname, "status": "ERROR", "message": res["error"], "url": url})
            continue
        if not res["spec_lines"]:
            results.append({"id": pid, "name": pname, "status": "UNREADABLE", "url": url,
                            "message": "규격 줄을 찾지 못함 (자바스크립트로만 그리는 페이지이거나 규격이 첨부 파일에 있음)"})
            continue

        prev = snapshots.get(pid)
        # A baseline from another address or taken another way says nothing about this page:
        # it needs a new baseline, not a person checking a "change".
        is_new = prev is None or prev.get("url") != url or prev.get("method") != METHOD

        if is_new and not update_baseline:
            if prev is None:
                why = "기준 없음 (새 매체)"
            elif prev.get("url") != url:
                why = f"주소가 바뀌어 기준을 다시 잡아야 함 (이전: {prev.get('url')})"
            else:
                why = "비교 방식이 바뀌어 기준을 다시 잡아야 함"
            results.append({"id": pid, "name": pname, "status": "NO_BASELINE", "message": why, "url": url})
            continue

        status = "OK"
        if not is_new and prev.get("content_hash") != res["content_hash"]:
            status = "CHANGED"
            changes.append({"id": pid, "name": pname, "url": url, "prev_checked": prev.get("last_checked"),
                            "detected_at": now, **diff(prev.get("spec_lines", []), res["spec_lines"])})
        elif is_new:
            status = "NEW"

        snapshots[pid] = {"id": pid, "name": pname, "url": url, "method": METHOD,
                          "content_hash": res["content_hash"], "spec_lines": res["spec_lines"], "last_checked": now}
        results.append({"id": pid, "name": pname, "status": status, "url": url,
                        "message": f"규격 줄 {len(res['spec_lines'])}개"})

    if update_baseline:
        # Keep baselines only for platforms monitored now; the rest would never be compared again.
        monitored = {r["id"] for r in results if r["status"] in ("OK", "NEW", "CHANGED")}
        failed = {r["id"] for r in results if r["status"] in ("ERROR", "UNREADABLE")}
        for pid in list(snapshots):
            if pid not in monitored and pid not in failed:
                del snapshots[pid]
            elif pid in failed and snapshots[pid].get("method") != METHOD:
                del snapshots[pid]
    if update_baseline or not SNAPSHOT_FILE.exists():
        save_snapshots(snapshots)
        print(f"\n💾 Baseline snapshots saved to {SNAPSHOT_FILE}")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CHANGES_FILE.write_text(json.dumps({
        "checked_at": now,
        "total_monitored": len(results),
        "changes_count": len(changes),
        "changes": changes,
        # Pages that opened but have no baseline for their current address yet
        "no_baseline": [r for r in results if r["status"] == "NO_BASELINE"],
        # Pages that could not be checked: dead links, blocked requests, JavaScript-only pages
        "unchecked": [r for r in results if r["status"] in ("ERROR", "UNREADABLE")],
        # Platforms left out on purpose: no public page, or specs only in a downloadable file
        "excluded": [r for r in results if r["status"] == "EXCLUDED"],
        # Official documents about to pass 12 months: confirm with the publisher or mark needs_confirmation
        "expiring": expiring_documents(),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 60)
    print("📊 SPECIFICATION MONITORING SUMMARY")
    print("=" * 60)
    for r in results:
        print(f" - [{r['status']:<11}] {r['name']:<30} {r.get('message', '')} {r.get('url', '')[:60]}")
    print("-" * 60)
    print(f"Total: {len(results)} | Changes: {len(changes)}")
    for c in changes:
        print(f"\n🚨 {c['name']} ({c['url']})")
        for line in c["removed"]:
            print(f"   - {line}")
        for line in c["added"]:
            print(f"   + {line}")
    print("=" * 60 + "\n")
    return 0


def main():
    parser = argparse.ArgumentParser(description="ACV official specification change detector")
    parser.add_argument("--update-baseline", action="store_true",
                        help="Take a new baseline from the current pages")
    args = parser.parse_args()
    sys.exit(run_monitor(update_baseline=args.update_baseline))


if __name__ == "__main__":
    main()
