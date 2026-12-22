"""Download the filings listed by config/companies.json from SEC EDGAR into filings/.

Usage: .venv/bin/python pipeline/download.py
Safe to run again: files already saved are skipped. Needs SEC_USER_AGENT in .env (the SEC asks for a contact).
It prints file counts and sizes only, never any filing text.
"""

import hashlib
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "filings"
FIELDS = ("accessionNumber", "primaryDocument", "reportDate", "filingDate", "form")


def make_fetch(user_agent: str):
    """All companies share this one fetcher, so together they start at most 5 requests a second (the SEC allows 10)."""
    lock, last = threading.Lock(), [0.0]

    def wait_turn():
        with lock:
            time.sleep(max(0.0, last[0] + 0.2 - time.monotonic()))
            last[0] = time.monotonic()

    def fetch(url: str) -> bytes:
        for attempt in range(4):
            wait_turn()
            try:
                request = urllib.request.Request(url, headers={"User-Agent": user_agent})
                with urllib.request.urlopen(request, timeout=90) as response:
                    return response.read()
            except urllib.error.HTTPError as error:
                if error.code not in (429, 500, 502, 503) or attempt == 3:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == 3:
                    raise
            time.sleep(5 * (attempt + 1))
    return fetch


def list_filings(fetch, cik: str) -> tuple[str, list[dict]]:
    """The registrant's name and all its filings, including the SEC's older history pages."""
    top = json.loads(fetch(f"https://data.sec.gov/submissions/CIK{cik}.json"))
    pages = [top["filings"]["recent"]]
    for extra in top["filings"].get("files", []):
        pages.append(json.loads(fetch(f"https://data.sec.gov/submissions/{extra['name']}")))
    rows = [{f: page[f][i] for f in FIELDS} for page in pages for i in range(len(page["form"]))]
    return top["name"], rows


def choose(rows: list[dict], first_period_end: str) -> list[dict]:
    """Every 10-K from the first period on, plus the latest 10-Q. Amendments (10-K/A) are not included."""
    tenks = sorted((r for r in rows if r["form"] == "10-K" and r["reportDate"] >= first_period_end),
                   key=lambda r: r["reportDate"])
    tenqs = sorted((r for r in rows if r["form"] == "10-Q"), key=lambda r: (r["reportDate"], r["filingDate"]))
    return tenks + tenqs[-1:]


class IndexTable(HTMLParser):
    """Reads the filing index page: one row per document, with its description, file link and type."""

    def __init__(self):
        super().__init__()
        self.rows, self.cells, self.href, self.open = [], None, None, False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells, self.href = [], None
        elif tag == "td" and self.cells is not None:
            self.cells.append("")
            self.open = True
        elif tag == "a" and self.open and self.href is None:
            self.href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag == "td":
            self.open = False
        elif tag == "tr" and self.cells:
            if len(self.cells) >= 4 and self.href:
                self.rows.append({"description": self.cells[1].strip(), "type": self.cells[3].strip(),
                                  "file": self.href.rstrip("/").rsplit("/", 1)[-1]})
            self.cells = None

    def handle_data(self, data):
        if self.open and self.cells:
            self.cells[-1] += data


def documents(index_html: str, primary: str) -> list[dict]:
    """Which files to save: the main document, any exhibit holding financial statements, and the XBRL data file."""
    parser = IndexTable()
    parser.feed(index_html)
    wanted = [{"role": "main", "file": primary}]
    for row in parser.rows:
        kind, description = row["type"].upper(), row["description"].lower()
        is_html = row["file"].lower().endswith((".htm", ".html"))
        if is_html and (re.match(r"EX-13(\D|$)", kind)
                        or (kind.startswith("EX-99") and re.search(r"financial statements|annual report", description))):
            wanted.append({"role": "exhibit", "file": row["file"], "type": row["type"]})
        elif row["file"].lower().endswith(".xml") and (kind == "EX-101.INS" or "instance document" in description):
            wanted.append({"role": "xbrl", "file": row["file"]})
    return wanted


def save(fetch, url: str, path: Path, known: dict) -> dict:
    """Download once. A file whose fingerprint matches the saved record is not fetched again."""
    old = known.get(str(path.relative_to(ROOT)))
    if old and path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == old["sha256"]:
        return old
    data = fetch(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"path": str(path.relative_to(ROOT)), "url": url, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def download_company(fetch, company: dict, first_period_end: str, known: dict) -> dict:
    ticker, cik = company["ticker"], company["cik"]
    registrant, rows = list_filings(fetch, cik)
    record = {**company, "registrant": registrant, "filings": []}
    for filing in choose(rows, first_period_end):
        accession = filing["accessionNumber"]
        base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
        index_url = f"{base}/{accession}-index.htm"
        folder = OUT / ticker / f"{filing['reportDate']}_{filing['form']}"
        index = save(fetch, index_url, folder / "index.htm", known)
        files = [{**index, "role": "index"}]
        for doc in documents((ROOT / index["path"]).read_text(errors="replace"), filing["primaryDocument"]):
            files.append({**save(fetch, f"{base}/{doc['file']}", folder / doc["file"], known), "role": doc["role"]})
        record["filings"].append({"form": filing["form"], "period_end": filing["reportDate"],
                                  "filed": filing["filingDate"], "accession": accession,
                                  "index_url": index_url, "files": files})
    record["companyfacts"] = save(fetch, f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                                  OUT / ticker / "companyfacts.json", known)
    return record


def summary(record: dict) -> str:
    files = [f for x in record["filings"] for f in x["files"]]
    roles = [f["role"] for f in files]
    annual = sum(x["form"] == "10-K" for x in record["filings"])
    return (f"{record['ticker']:6} {record['registrant']:28} {annual:2} 10-Ks + {len(record['filings']) - annual} 10-Q, "
            f"{roles.count('exhibit')} exhibits, {roles.count('xbrl')} XBRL files, {sum(f['bytes'] for f in files) / 1e6:.0f} MB")


def main():
    from dotenv import dotenv_values
    user_agent = dotenv_values(ROOT / ".env").get("SEC_USER_AGENT")  # reads this one value; the API key is not used
    if not user_agent:
        sys.exit("Add a line to .env first:  SEC_USER_AGENT=your-name your@email")
    config = json.loads((ROOT / "config/companies.json").read_text())
    order = [c["ticker"] for c in config["companies"]]
    manifest_path = OUT / "manifest.json"
    saved = json.loads(manifest_path.read_text())["companies"] if manifest_path.exists() else []
    records = {c["ticker"]: c for c in saved if c["ticker"] in order}
    known = {f["path"]: f for c in saved for x in c["filings"] for f in x["files"]}
    known |= {c["companyfacts"]["path"]: c["companyfacts"] for c in saved}
    fetch = make_fetch(user_agent)
    OUT.mkdir(exist_ok=True)
    failed = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {pool.submit(download_company, fetch, c, config["first_period_end"], known): c["ticker"]
                for c in config["companies"]}
        for job in as_completed(jobs):
            try:
                record = job.result()
            except Exception as error:
                failed.append(jobs[job])
                print(f"{jobs[job]:6} FAILED: {type(error).__name__}: {error}")
                continue
            records[record["ticker"]] = record
            manifest_path.write_text(json.dumps({"companies": [records[t] for t in order if t in records]}, indent=2))
            print(summary(record), flush=True)
    if failed:
        sys.exit(f"Not finished: {', '.join(failed)}. Run the same command again.")
    print("Done. List of files: filings/manifest.json")


if __name__ == "__main__":
    main()
