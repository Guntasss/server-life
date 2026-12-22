"""Compare saved answers with the reference answers. No AI, no cost. Reports tags only and all references.

Usage: .venv/bin/python pipeline/score.py [--group test] [--baseline] [FILING ...]

Finding: each new or announced-early change the reference expects in a filing is found or missed. A filing with no new
change is right when the answer reports none. Any other new or early change is a false alarm.
A change counts as found only if its effective date fits, so the date earns no extra point.
Details, for changes that were found: timing, old and new life per asset, and each effect with its sign.
Not scored: anything without a reference, and reference values for measures the answer form does not have.
"""

import argparse
import calendar
import json
import re
from collections import defaultdict
from datetime import date

from extract import ROOT, RUNS, build_request, load_filings, request_key, require_lock

MEASURES = {"depreciation": "depreciation", "operating_income": "operating income", "net_income": "net income",
            "eps_basic": "basic earnings per share", "eps_diluted": "diluted earnings per share"}
TIMING = {"announced_early": "announced early", "new": "new", "repeated": "repeated"}


def span(text: str | None) -> tuple[date, date] | None:
    """The days a date can mean: 2022 is a whole year, 2022-Q2 a quarter, 2022-07 a month."""
    m = re.fullmatch(r"(\d{4})(?:-Q([1-4])|-(\d\d)(?:-(\d\d))?)?", text or "")
    if not m:
        return None
    year = int(m[1])
    first, last = ((int(m[2]) * 3 - 2, int(m[2]) * 3) if m[2] else (int(m[3]), int(m[3])) if m[3] else (1, 12))
    if m[4]:
        return date(year, first, int(m[4])), date(year, first, int(m[4]))
    return date(year, first, 1), date(year, last, calendar.monthrange(year, last)[1])


def same_time(a: str | None, b: str | None) -> bool:
    x, y = span(a), span(b)
    return bool(x and y and x[0] <= y[1] and y[0] <= x[1])


def years(value) -> tuple[float, float]:
    parts = [float(p) for p in str(value).split("-")]
    return parts[0], parts[-1]


def life_matches(change: dict, reference: dict) -> int:
    """How many reference lives this answer agrees with. Used only to pick between two changes with overlapping dates."""
    return sum((a[f"{w}_min_years"], a[f"{w}_max_years"]) == years(reference[k][f"{w}_years"])
               for a in change["assets"] for k, n in (("servers", "servers"), ("network", "network equipment"))
               if a["asset"] == n and reference[k] for w in ("old", "new"))


def amount_right(effect: dict, value: float) -> bool:
    """Same sign, and equal once the reference is rounded as the filing's own figure is."""
    digits = re.search(r"\d[\d,]*(?:\.(\d+))?", effect["amount_text"])
    size = 1e9 if "billion" in effect["amount_text"] else 1e6 if "million" in effect["amount_text"] else 1
    half = 0.5 * size / 10 ** len(digits[1] or "") if digits else 0
    signed = effect["amount"] * (1 if effect["direction"] == "increase" else -1)
    return signed * value > 0 and abs(signed - value) <= half * 1.0001


def score_filing(row: dict, answer: dict | None, changes: dict, support: dict, tags: list[dict]) -> list[dict]:
    """One line per scored item: kind, whether it was right, whether SEC tags alone back it, and a description."""
    name = f"{row['ticker']}_{row['period_end']}_{row['form']}"
    items = []

    def add(kind, right, tagged, what):
        items.append({"filing": name, "kind": kind, "right": bool(right), "tags": bool(tagged), "what": what})

    if row["reference"] == "not_scored":
        return []
    given = list(answer["changes"]) if answer else []
    if row["reference"] == "no_change":
        claimed = [c for c in given if c["timing"] != "repeated"]
        add("finding", answer and not claimed, support["no_change_filings"][name] == "tags",
            "no new change" + (f", but the answer reports {len(claimed)}" if claimed else ""))
    left = list(given)
    for timing in ("new_changes", "announced_early_changes", "repeated_changes"):
        for cid in row[timing]:
            ref = changes[cid]
            options = [c for c in left if same_time(c["effective_date"], ref["effective"])]
            match = max(options, key=lambda c: life_matches(c, ref), default=None)
            if match:
                left.remove(match)
            if timing == "repeated_changes":
                add("repeated mention", match, support["changes"][cid]["lives"], f"{cid} mentioned again")
                continue
            add("finding", match, support["changes"][cid]["lives"], f"{cid} ({timing.split('_changes')[0].replace('_', ' ')})")
            if not match:
                continue
            dated = "xbrl" in ref["effective_sources"]
            expected = TIMING[timing.removesuffix("_changes")]
            add("detail", match["timing"] == expected, dated, f"{cid} timing: {match['timing']}, expected {expected}")
            for key, asset in (("servers", "servers"), ("network", "network equipment")):
                if ref[key]:
                    got = next((a for a in match["assets"] if a["asset"] == asset), None)
                    for when in ("old", "new"):
                        want = years(ref[key][f"{when}_years"])
                        have = (got[f"{when}_min_years"], got[f"{when}_max_years"]) if got else None
                        add("detail", have == want, support["changes"][cid]["lives"], f"{cid} {asset} {when} life: {have}, expected {want}")
            for effect in ref["reported_in"][row["period_end"]]["effects"]:
                for measure, value in effect["values"].items():
                    if measure in MEASURES:
                        got = [e for e in match["effects"] if e["measure"] == MEASURES[measure] and e["kind"] == effect["kind"]]
                        add("detail", any(amount_right(e, value["value"]) for e in got), "xbrl" in value["source"],
                            f"{cid} {effect['kind']} {MEASURES[measure]}: "
                            f"{[e['direction'] + ' ' + e['amount_text'] for e in got] or 'missing'}, expected {value['value']:,}")
    if row["reference"] == "change":
        for extra in left:
            if extra["timing"] != "repeated":
                add("false alarm", False, True, f"reports a change effective {extra['effective_date']} that the reference does not have")
    if tags and answer:
        have = {y for life in answer["stated_lives"] for y in (life["min_years"], life["max_years"])}
        add("stated life", have == set(tags), True, f"lives now in use: {sorted(have)}, tagged {sorted(tags)}")
    return items


def report(items: list[dict], title: str) -> dict:
    out = {}
    print(f"\n{title}")
    for label, chosen in (("tags only", [i for i in items if i["tags"]]), ("all references", items)):
        by = defaultdict(list)
        for i in chosen:
            by[i["kind"]].append(i["right"])
        out[label] = {k: [sum(v), len(v)] for k, v in by.items()}
        text = "; ".join(f"{k} {sum(by[k])} of {len(by[k])}" for k in ("finding", "detail", "stated life", "repeated mention") if by[k])
        print(f"  {label:15} {text}; false alarms {len(by['false alarm'])}")
    return out


def main():
    from check_reference import tagged_lives
    parser = argparse.ArgumentParser()
    parser.add_argument("filings", nargs="*")
    parser.add_argument("--group", choices=["build", "test"], default="build")
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    if args.group == "test":
        require_lock()
    reference = json.loads((ROOT / "reference/reference.json").read_text())
    support = json.loads((ROOT / "reference/support.json").read_text())
    facts = {(x["ticker"], x["form"], x["period_end"]): x["facts"] for x in json.loads((ROOT / "reference/xbrl_facts.json").read_text())}
    changes = {c["id"]: c for c in reference["changes"]}
    rows = {f"{f['ticker']}_{f['period_end']}_{f['form']}": f for f in reference["filings"] if f["group"] == args.group}
    answers = {}
    if args.baseline:
        answers = json.loads((RUNS / f"baseline_{args.group}.json").read_text())
    else:
        for name, filing in load_filings(args.group).items():
            path = RUNS / "answers" / f"{name}_{request_key(build_request(filing)[0])}.json"
            if path.exists():
                answers[name] = json.loads(path.read_text())["answer"]
    wanted = args.filings or [n for n in rows if n in answers]
    items = []
    for name in wanted:
        row = rows[name]
        lives = tagged_lives(facts[(row["ticker"], row["form"], row["period_end"])], row["period_end"])
        items += score_filing(row, answers.get(name), changes, support, lives)
    method = "baseline" if args.baseline else "AI"
    unscored = sum(rows[n]["reference"] == "not_scored" for n in wanted)
    summary = report(items, f"{method}, {args.group} group: {len(wanted)} of {len(rows)} filings, {unscored} of them not scored")
    print("\nMistakes:")
    for i in items:
        if not i["right"]:
            print(f"  {i['filing']} [{i['kind']}] {i['what']}")
    if all(i["right"] for i in items):
        print("  none")
    if not args.filings:
        (RUNS / f"score_{method.lower()}_{args.group}.json").write_text(json.dumps({"summary": summary, "items": items}, indent=1))


if __name__ == "__main__":
    main()
