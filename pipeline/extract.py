"""Ask Claude what a filing says about server and network equipment lives. Saves each answer as it arrives.

Free:   .venv/bin/python pipeline/extract.py --estimate [FILING ...]
Paid:   .venv/bin/python pipeline/extract.py FILING [FILING ...]      e.g. TICKER_2020-12-31_10-K
        .venv/bin/python pipeline/extract.py --all
Only build-group filings run, unless --group test is given and the code is locked with a git tag.
Never reads the reference/ folder.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel, ValidationError

from filing_text import normalise, quote_matches
from passages import passages

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
LEDGER = RUNS / "ledger.jsonl"
MODEL = "claude-opus-5-6"
EFFORT = "medium"
MAX_TOKENS = 16000
PRICE = {"input_tokens": 4.00, "cache_creation_input_tokens": 5.00, "cache_read_input_tokens": 0.20, "output_tokens": 20.00}
# USD per million tokens, from platform.claude.com/docs/en/about-claude/pricing, read 22 Dec 2026
CAP_USD = 15.00

Asset = Literal["servers", "network equipment"]


class StatedLife(BaseModel):
    asset: Literal["servers", "network equipment", "wider group that includes servers"]
    min_years: float
    max_years: float
    quote: str
    passage: int


class AssetLife(BaseModel):
    asset: Asset
    old_min_years: float | None
    old_max_years: float | None
    new_min_years: float | None
    new_max_years: float | None


class Effect(BaseModel):
    measure: Literal["depreciation", "operating income", "net income", "basic earnings per share", "diluted earnings per share"]
    direction: Literal["increase", "decrease"]
    amount_text: str
    amount: float
    kind: Literal["expected", "actual"]
    period: str
    quote: str
    passage: int


class Change(BaseModel):
    effective_date: str | None
    timing: Literal["announced early", "new", "repeated"]
    assets: list[AssetLife]
    only_some_of_the_assets: bool
    reason: str | None
    quote: str
    passage: int
    effects: list[Effect]


class Extraction(BaseModel):
    stated_lives: list[StatedLife]
    changes: list[Change]


SYSTEM = """You read passages from a company's annual or quarterly report and record what they say about the estimated useful life of servers and of network equipment.

Use only the passages. If something is not stated, use null or leave the list empty. Never fill a gap from your own knowledge, and never estimate or calculate a figure. Many filings contain no change: an empty list of changes is a normal answer.

stated_lives: the life the filing currently uses for servers and for network equipment. If one figure covers both, give one entry for each. If the filing gives a life or range for a wider group that includes servers or network equipment, such as computer equipment, record it as "wider group that includes servers". If the filing gives both a figure for servers or network equipment and one for a wider group, record both. A single figure has the same minimum and maximum. Leave out buildings, software, furniture and other equipment.

changes: each change in the estimated useful life of servers or network equipment that the passages describe, including older ones mentioned again.
- One entry per effective date. Servers and network equipment that change on the same date go in one entry. If several passages describe the same change, combine them.
- Retiring some equipment early is not a change in useful life.
- effective_date: YYYY-MM-DD, or YYYY-MM or YYYY if the passages are less exact. "Beginning fiscal year N" means the first day of that fiscal year.
- timing compares the effective date with the fiscal year the report covers, which is given above the passages. "announced early": after that year ends. "new": during that year. "repeated": before that year began.
- old and new lives in years, as stated for that change. A single figure has the same minimum and maximum.
- only_some_of_the_assets: true if the filing says the change covers a subset.
- reason: the company's stated reason, in its own words where possible.

effects: every effect of that change on depreciation, operating income, net income or earnings per share that the passages give as an amount, for a full fiscal year.
- direction is what happened to that measure. Less depreciation is a decrease. A smaller net loss is an increase in net income.
- amount_text is the figure exactly as written, such as "$1.2 billion". amount is the same figure as a positive number in dollars.
- kind is "expected" for a forecast and "actual" for a completed period. period is the period the effect covers.
- Record each measure under the name the filing uses. Do not turn one measure into another.
Quotes: copy whole sentences exactly from a single passage, word for word, with no ellipsis. A table row or one item of a list may be quoted on its own. A change's quote must contain the old and new lives if the filing states them. An effect's quote must contain the amount. Give the number of the passage each quote comes from."""


def require_lock():
    """Stop unless a git tag starting with 'lock' exists and the code, settings and reference answers are exactly as they were at that tag."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)

    watched = ("--", "pipeline", "config", "reference", "requirements.txt")
    tags = git("tag", "--list", "lock*", "--sort=-creatordate").stdout.split()
    extra = git("ls-files", "--others", "--exclude-standard", *watched)
    if not tags or git("diff", "--quiet", tags[0], *watched).returncode != 0 or extra.returncode != 0 or extra.stdout.strip():
        sys.exit("REFUSED: the test group runs only after the lock. It needs a git tag starting with 'lock', "
                 "and no change in pipeline/, config/, reference/ or requirements.txt since that tag.")


def load_filings(group: str) -> dict[str, dict]:
    if group != "build":
        require_lock()
    groups = {c["ticker"]: c["group"] for c in json.loads((ROOT / "config/companies.json").read_text())["companies"]}
    manifest = json.loads((ROOT / "filings/manifest.json").read_text())
    found = {}
    for company in manifest["companies"]:
        annual_ends = sorted(f["period_end"] for f in company["filings"] if f["form"] == "10-K")
        for f in company["filings"] if groups.get(company["ticker"]) == group else []:
            end = date.fromisoformat(f["period_end"])
            earlier = [e for e in annual_ends if e < f["period_end"]]
            start = date.fromisoformat(earlier[-1]) if earlier else end - timedelta(days=365)
            main = [x for x in f["files"] if x["role"] in ("main", "exhibit")]
            found[f"{company['ticker']}_{f['period_end']}_{f['form']}"] = {
                "form": f["form"], "year_start": str(start + timedelta(days=1)), "period_end": f["period_end"],
                "documents": main}
    return found


def build_request(filing: dict) -> tuple[dict, list[dict]]:
    found = []
    for doc in filing["documents"]:
        for p in passages((ROOT / doc["path"]).read_text(errors="replace")):
            found.append({**p, "id": len(found) + 1, "url": doc["url"]})
    text = (f"Report type: {filing['form']}\nFiscal year covered: {filing['year_start']} to {filing['period_end']}\n\n"
            + "\n\n".join(f"[Passage {p['id']}, from: {p['section']}]\n{p['text']}" for p in found))
    request = {"model": MODEL, "max_tokens": MAX_TOKENS, "system": SYSTEM,
               "messages": [{"role": "user", "content": text}],
               "output_config": {"effort": EFFORT, "format": {"type": "json_schema",
                                                             "schema": anthropic.transform_schema(Extraction)}}}
    return request, found


def request_key(request: dict) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()[:12]


def input_estimate(request: dict) -> int:
    """A high guess: about 2.5 characters a token, where English text usually runs at 3 to 4."""
    return int(len(json.dumps(request)) / 2.5)


def worst_cost(request: dict) -> float:
    return (input_estimate(request) * PRICE["input_tokens"] + MAX_TOKENS * PRICE["output_tokens"]) / 1e6


class Ledger:
    """Every call is written down at its highest possible cost before it is sent, then corrected to its real cost.
    If the program dies in between, the high figure stands, so the cap can only stop too early, never too late."""

    def __init__(self, path: Path):
        self.path, self.lock = path, threading.Lock()

    def spent(self) -> float:
        latest = {}
        for line in self.path.read_text().splitlines() if self.path.exists() else []:
            entry = json.loads(line)
            latest[entry["call"]] = entry["usd"]
        return sum(latest.values())

    def write(self, **entry):
        self.path.parent.mkdir(exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}) + "\n")

    def reserve(self, filing: str, usd: float) -> str | None:
        with self.lock:
            if self.spent() + usd > CAP_USD:
                return None
            call = uuid.uuid4().hex[:12]
            self.write(call=call, filing=filing, event="reserved", usd=round(usd, 6))
            return call

    def settle(self, call: str, filing: str, usd: float, **details):
        with self.lock:
            self.write(call=call, filing=filing, event="settled", usd=round(usd, 6), **details)


NUMBER_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}


def years_in(text: str) -> set[float]:
    """Numbers in a sentence, written as digits or words."""
    text = normalise(text).lower()
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    return found | {float(NUMBER_WORDS[w]) for w in re.findall(r"[a-z]+", text) if w in NUMBER_WORDS}


def check(answer: Extraction, found: list[dict]) -> list[str]:
    """Problems a program can see: quotes that do not match, and numbers missing from their own quote."""
    texts = {p["id"]: p["text"] for p in found}
    problems = []

    def quoted(label, item):
        if not quote_matches(item.quote, texts.get(item.passage, "")):
            problems.append(f"{label}: quote is not word for word in passage {item.passage}")

    for n, life in enumerate(answer.stated_lives, 1):
        quoted(f"stated life {n}", life)
        if not {life.min_years, life.max_years} <= years_in(life.quote):
            problems.append(f"stated life {n}: years not in the quote")
    for n, change in enumerate(answer.changes, 1):
        quoted(f"change {n}", change)
        lives = {y for a in change.assets for y in (a.old_min_years, a.old_max_years, a.new_min_years, a.new_max_years)}
        if not lives - {None} <= years_in(change.quote):
            problems.append(f"change {n}: years not in the quote")
        for m, effect in enumerate(change.effects, 1):
            quoted(f"change {n} effect {m}", effect)
            if normalise(effect.amount_text) not in normalise(effect.quote):
                problems.append(f"change {n} effect {m}: amount not in the quote")
            digits = re.search(r"\d[\d,]*(?:\.\d+)?", effect.amount_text)
            unit = 1e9 if "billion" in effect.amount_text else 1e6 if "million" in effect.amount_text else 1
            if not digits or abs(float(digits[0].replace(",", "")) * unit - effect.amount) > 0.001 * max(1, effect.amount):
                problems.append(f"change {n} effect {m}: amount does not equal its text")
    return problems


def run_one(client, ledger: Ledger, name: str, filing: dict) -> str:
    request, found = build_request(filing)
    path = RUNS / "answers" / f"{name}_{request_key(request)}.json"
    if path.exists():
        return f"{name}: already saved, not paid for again"
    call = ledger.reserve(name, worst_cost(request))
    if call is None:
        return f"{name}: STOPPED, this call could pass the ${CAP_USD:.0f} cap"
    try:
        response = client.messages.create(**request)
    except anthropic.APIStatusError as error:
        if error.status_code < 500:  # rejected before running, so not billed
            ledger.settle(call, name, 0, error=error.status_code)
        return f"{name}: API error {error.status_code}: {error.message}"
    except anthropic.APIConnectionError as error:  # may have been billed, so the high figure stays in the ledger
        return f"{name}: connection problem ({type(error).__name__})"
    usage = {k: getattr(response.usage, k, 0) or 0 for k in PRICE}
    usd = sum(usage[k] * PRICE[k] for k in PRICE) / 1e6
    ledger.settle(call, name, usd, model=response.model, stop_reason=response.stop_reason, **usage)
    raw = "".join(b.text for b in response.content if b.type == "text")
    answer, problems = None, []
    if response.stop_reason == "end_turn":
        try:
            parsed = Extraction.model_validate_json(raw)
            answer, problems = parsed.model_dump(), check(parsed, found)
        except ValidationError:
            problems = ["answer did not fit the form"]
    else:
        problems = [f"no usable answer: {response.stop_reason}"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"filing": name, "model": response.model, "effort": EFFORT, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "usd": round(usd, 6), "usage": usage, "stop_reason": response.stop_reason, "problems": problems,
                                "answer": answer, "raw": raw, "passages": found}, indent=1, ensure_ascii=False))
    count = "no usable answer" if answer is None else f"{len(answer['changes'])} changes, {len(answer['stated_lives'])} stated lives"
    return f"{name}: {count}, {len(problems)} automatic problems, ${usd:.4f}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("filings", nargs="*")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--group", choices=["build", "test"], default="build")
    parser.add_argument("--estimate", action="store_true")
    args = parser.parse_args()
    available = load_filings(args.group)
    names = list(available) if args.all else args.filings
    unknown = [n for n in names if n not in available]
    if unknown or not names:
        sys.exit(f"Not in the {args.group} group: {', '.join(unknown)}" if unknown else "Name some filings, or use --all.\n" + "\n".join(available))
    ledger = Ledger(LEDGER)

    if args.estimate:
        total = worst = 0
        for name in names:
            request, found = build_request(available[name])
            likely = (input_estimate(request) * PRICE["input_tokens"] + 1500 * PRICE["output_tokens"]) / 1e6
            total, worst = total + likely, worst + worst_cost(request)
            print(f"{name}: {len(found)} passages, about {input_estimate(request):,} input tokens, about ${likely:.3f}")
        print(f"\nExpected about ${total:.2f}, at most ${worst:.2f}. Spent so far ${ledger.spent():.2f} of ${CAP_USD:.2f}. Nothing was sent.")
        return

    from dotenv import dotenv_values
    key = dotenv_values(ROOT / ".env").get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("Add ANTHROPIC_API_KEY to .env first.")
    client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=600)  # no hidden retries: each call is in the ledger
    with ThreadPoolExecutor(4) as pool:
        for line in pool.map(lambda n: run_one(client, ledger, n, available[n]), names):
            print(line, flush=True)
    print(f"\nSpent so far, all runs: ${ledger.spent():.4f} of ${CAP_USD:.2f}")


if __name__ == "__main__":
    main()
