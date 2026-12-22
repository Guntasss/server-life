"""The comparison method: keyword search with fixed patterns, no AI. Reads the same passages as the AI. Free.

Usage: .venv/bin/python pipeline/baseline.py            (build group)
       .venv/bin/python pipeline/baseline.py --group test   (locked code only)
"""

import argparse
import json
import re

from extract import NUMBER_WORDS, RUNS, build_request, load_filings

NUM = r"(\d+(?:\.\d+)?|" + "|".join(NUMBER_WORDS) + r")"
YEARS = rf"\b{NUM}(?:(?: years?)?(?: to | ?[-–] ?){NUM})? years?"  # a figure or a range
GROUPS = [("servers", r"servers?\b"), ("network equipment", r"network(?:ing)?\b"),
          ("wider group that includes servers", r"(?:comput\w+|information technology|technology)(?: and \w+)? (?:equipment|hardware)")]
FISCAL = re.compile(r"\b(?:beginning|starting|commencing|effective|as of)\b[^.]{0,40}?\bfiscal(?: year)? (\d{4})", re.IGNORECASE)
MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
CHANGE = re.compile(r"\b(chang|increas|extend|reduc|decreas|shorten|lengthen)", re.IGNORECASE)
FROM_TO = re.compile(rf"from {NUM}(?: years?)? to {NUM} years", re.IGNORECASE)
DATE = re.compile(rf"\b({'|'.join(MONTHS)}) (?:(\d{{1,2}}), )?(\d{{4}})", re.IGNORECASE)
AMOUNT = re.compile(r"\$(\d[\d,.]*\d|\d)(?: (billion|million))?")
MEASURES = [("depreciation", r"depreciation"), ("operating income", r"operating income"), ("net income", r"net (?:income|loss)"),
            ("basic earnings per share", r"basic"), ("diluted earnings per share", r"diluted")]


def number(text: str) -> float:
    return float(NUMBER_WORDS.get(text.lower(), text) if text.lower() in NUMBER_WORDS else text)


def effects(text: str) -> list[dict]:
    """Each dollar amount goes to the nearest measure named in the same clause."""
    found = []
    text = re.sub(r"depreciation and amortization", "depreciation", text, flags=re.IGNORECASE)
    for m in AMOUNT.finditer(text):
        before = re.split(r"[,;.] |\band\b", text[:m.start()])[-1]
        after = re.split(r"[,;.](?: |$)|\band\b", text[m.end():])[0]
        for measure, pattern in MEASURES:
            if re.search(pattern, before + after, re.IGNORECASE):
                size = {"billion": 1e9, "million": 1e6}.get(m[2], 1)
                down = re.search(r"reduc|decreas|lower", before, re.IGNORECASE)
                found.append({"measure": measure, "direction": "decrease" if down else "increase", "amount_text": m[0],
                              "amount": float(m[1].replace(",", "")) * size,
                              "kind": "expected" if re.search(r"anticipat|expect|estimated this|will ", text) else "actual"})
                break
    return found


def search(filing: dict) -> dict:
    changes, lives = {}, []
    for p in build_request(filing)[1]:
        for line in p["text"].split("\n"):
            if not re.search(r"useful li(fe|ves)", line, re.IGNORECASE):
                continue
            current = FROM_TO.sub(";", line)  # "from X to Y years" is a change, not a life in use or a range
            for asset, word in GROUPS:  # "N years for X", or "X: N years" with any usual separator
                m = (re.search(rf"{YEARS} for (?:\w+ ){{0,3}}?{word}", current, re.IGNORECASE)
                     or re.search(rf"\b{word}[\w ]*?[ ,:|(–-]+{YEARS}", current, re.IGNORECASE))
                if m:
                    lives.append({"asset": asset, "min_years": number(m[1]), "max_years": number(m[2] or m[1]),
                                  "quote": m[0], "passage": p["id"]})
            sentences = re.split(r"(?<=[.])\s+(?=[A-Z])", line)
            for i, sentence in enumerate(sentences):
                m = FROM_TO.search(sentence)
                if not (m and CHANGE.search(sentence) and re.search(r"server|network", sentence, re.IGNORECASE)):
                    continue
                nearby = " ".join(sentences[i:i + 2])
                d, fiscal = DATE.search(sentence), FISCAL.search(nearby)
                if fiscal:  # the first day of that fiscal year, worked out from this filing's own year
                    gap = int(fiscal[1]) - int(filing["period_end"][:4])
                    when = f"{int(filing['year_start'][:4]) + gap}{filing['year_start'][4:]}"
                else:
                    when = f"{d[3]}-{MONTHS[d[1].lower()]:02d}" + (f"-{int(d[2]):02d}" if d[2] else "") if d else None
                timing = ("new" if not when or filing["year_start"][:len(when)] <= when <= filing["period_end"][:len(when)]
                          else "announced early" if when > filing["period_end"] else "repeated")
                change = changes.setdefault(when, {"effective_date": when, "timing": timing, "assets": [], "effects": [],
                                                   "quote": sentence, "passage": p["id"]})
                if not change["assets"]:
                    old, new = number(m[1]), number(m[2])
                    change["assets"] = [{"asset": a, "old_min_years": old, "old_max_years": old, "new_min_years": new, "new_max_years": new}
                                        for a, w in (("servers", "server"), ("network equipment", "network")) if w in sentence.lower()]
                    change["effects"] = effects(" ".join(sentences[i:i + 3]))
    return {"stated_lives": lives, "changes": list(changes.values())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=["build", "test"], default="build")
    group = parser.parse_args().group
    path = RUNS / f"baseline_{group}.json"
    if group == "test" and path.exists():
        raise SystemExit("REFUSED: the baseline has already been run on the test group. It runs once.")
    out = {name: search(filing) for name, filing in load_filings(group).items()}
    RUNS.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(f"{len(out)} filings searched, {sum(len(a['changes']) for a in out.values())} changes found. Saved to runs/baseline_{group}.json")


if __name__ == "__main__":
    main()
