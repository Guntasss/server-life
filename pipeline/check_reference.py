"""Check reference/reference.json: every value credited to XBRL must exist in the SEC data files. Prints the counts.

Usage: .venv/bin/python pipeline/check_reference.py
Saves the matching XBRL facts to reference/xbrl_facts.json. Reads numbers only, never filing text.
"""

import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from xbrl_facts import read_facts

ROOT = Path(__file__).resolve().parent.parent


def names_measure(tag: str, measure: str) -> bool:
    """One rule for every measure: the tag's name must contain the measure's name, such as NetIncome for net_income."""
    words = measure.replace("eps", "earnings_per_share").split("_")
    return "".join(w.capitalize() for w in words).removesuffix("s") in tag


def years(duration: str) -> float | None:
    m = re.fullmatch(r"P(?:(\d+)Y)?(?:(\d+)M)?(?:\d+D)?", duration)
    return int(m[1] or 0) + int(m[2] or 0) / 12 if m else None


def relevant(fact: dict) -> bool:
    return (fact["tag"] == "PropertyPlantAndEquipmentUsefulLife" or "ChangeInAccountingEstimate" in fact["tag"]
            or any("ChangeInAccountingEstimate" in axis for axis in fact["members"]))


ASSET = re.compile(r"Server|Network|ComputerEquipment|TechnologyEquipment")


def tagged_lives(filing_facts: list[dict], period_end: str) -> set[float]:
    """The server, network and computer equipment lives a filing tags as current at its period end."""
    return {years(f["value"]) for f in filing_facts
            if f["tag"] == "PropertyPlantAndEquipmentUsefulLife" and f["end"] == period_end
            and any(ASSET.search(m) and "Software" not in m for m in f["members"].values())}


def order_in_tags(change: dict, facts: dict) -> bool:
    """Do the tags show which life came first? Each old life must be tagged at an earlier date than the new life."""
    dated = [(years(f["value"]), f["end"]) for end in change["reported_in"] for f in facts[(change["ticker"], "10-K", end)]
             if f["tag"] == "PropertyPlantAndEquipmentUsefulLife" and any(ASSET.search(m) for m in f["members"].values())]
    for life in (change["servers"], change["network"]):
        if life:
            old = [d for y, d in dated if y in [float(n) for n in str(life["old_years"]).split("-")]]
            new = [d for y, d in dated if y == float(life["new_years"])]
            if not old or not new or min(old) >= max(new):
                return False
    return True


def support(reference: dict, facts: dict) -> dict:
    """What the SEC tags back without help from a published article. Used to report the score both ways."""
    changes = {}
    for c in reference["changes"]:
        lives = [c[a] for a in ("servers", "network") if c[a]]
        effects = [v for r in c["reported_in"].values() for e in r["effects"] if e["kind"] == "actual" for v in e["values"].values()]
        changes[c["id"]] = {"lives": all("xbrl" in x["source"] for x in lives) and order_in_tags(c, facts),
                             "effect": any("xbrl" in v["source"] for v in effects)}
    # "No new change" is backed by tags when the tagged lives equal those in the company's previous 10-K.
    unchanged = {}
    for f in reference["filings"]:
        if f["reference"] == "no_change":
            earlier = [k for k in facts if k[0] == f["ticker"] and k[1] == "10-K" and k[2] < f["period_end"]]
            now = tagged_lives(facts[(f["ticker"], f["form"], f["period_end"])], f["period_end"])
            previous = max(earlier, key=lambda k: k[2]) if earlier else None
            same = bool(now) and previous is not None and now == tagged_lives(facts[previous], previous[2])
            unchanged[f"{f['ticker']}_{f['period_end']}_{f['form']}"] = (
                "tags" if same else "filing_text" if f["no_change_source"] == "filing_text" else "published_only")
    return {"changes": changes, "no_change_filings": unchanged}


def main():
    manifest = json.loads((ROOT / "filings/manifest.json").read_text())
    reference = json.loads((ROOT / "reference/reference.json").read_text())
    jobs = [(c["ticker"], x["form"], x["period_end"], ROOT / f["path"])
            for c in manifest["companies"] for x in c["filings"] for f in x["files"] if f["role"] == "xbrl"]
    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(lambda j: [f for f in read_facts(j[3]) if relevant(f)], jobs))
    facts = {(j[0], j[1], j[2]): f for j, f in zip(jobs, found)}
    (ROOT / "reference/xbrl_facts.json").write_text(json.dumps(
        [{"ticker": k[0], "form": k[1], "period_end": k[2], "facts": v} for k, v in facts.items()], indent=1))

    problems, sources = [], Counter()
    for change in reference["changes"]:
        inside = [f for end in change["reported_in"] for f in facts[(change["ticker"], "10-K", end)]]
        lives_in_tags = {years(f["value"]) for f in inside if f["tag"] == "PropertyPlantAndEquipmentUsefulLife"}
        for asset in ("servers", "network"):
            life = change[asset]
            if life and "xbrl" in life["source"]:
                wanted = [float(n) for v in (life["old_years"], life["new_years"]) for n in str(v).split("-")]
                problems += [f"{change['id']} {asset}: {n} years not in XBRL" for n in wanted if n not in lives_in_tags]
        for end, report in change["reported_in"].items():
            for effect in report["effects"]:
                for name, item in effect["values"].items():
                    sources["+".join(s.split(":")[0] for s in item["source"])] += 1
                    if "xbrl" in item["source"]:
                        ok = any(abs(float(f["value"]) - item["value"]) < 0.001
                                 for f in facts[(change["ticker"], "10-K", end)]
                                 if names_measure(f["tag"], name)
                                 and (f["members"] or "ChangeInAccountingEstimate" in f["tag"]))
                        if not ok:
                            problems.append(f"{change['id']} {end} {name}: {item['value']} not in XBRL")

    backing = support(reference, facts)
    (ROOT / "reference/support.json").write_text(json.dumps(backing, indent=1))
    both = [c for c, b in backing["changes"].items() if b["lives"] and b["effect"]]
    print(f"Changes whose lives and effect are both in SEC tags: {len(both)} of {len(backing['changes'])}")
    print("  partly from published articles:", {c: b for c, b in backing["changes"].items() if c not in both})
    print("'No new change' filings by backing:", dict(Counter(backing["no_change_filings"].values())))
    for kind in ("filing_text", "published_only"):
        print(f"  {kind}:", ", ".join(k for k, v in backing["no_change_filings"].items() if v == kind))

    groups = {c["ticker"]: c["group"] for c in manifest["companies"]}
    print("Changes with reference lives:", len(reference["changes"]), dict(Counter(groups[c["ticker"]] for c in reference["changes"])))
    print("  by company:", dict(Counter(c["ticker"] for c in reference["changes"])))
    print("  lives backed by XBRL:", sum("xbrl" in c["servers"]["source"] for c in reference["changes"]))
    print("  with at least one actual effect:", sum(any(e["kind"] == "actual" for r in c["reported_in"].values() for e in r["effects"]) for c in reference["changes"]))
    print("Effect values by source:", dict(sources))
    for group in ("build", "test"):
        print(f"{group} filings:", dict(Counter(f["reference"] for f in reference["filings"] if f["group"] == group)))
    if problems:
        sys.exit("PROBLEMS\n" + "\n".join(problems))
    print("Every value credited to XBRL was found in the SEC data.")


if __name__ == "__main__":
    main()
