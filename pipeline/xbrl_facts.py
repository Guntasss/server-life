"""Read an XBRL data file: short facts (numbers, dates, durations) with their period and members. Long text is skipped."""

import xml.etree.ElementTree as ET
from pathlib import Path

XBRLI = "{http://www.xbrl.org/2003/instance}"
NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"


def read_facts(path: Path) -> list[dict]:
    root = ET.parse(path).getroot()
    contexts = {}
    for c in root.iter(f"{XBRLI}context"):
        period = c.find(f"{XBRLI}period")
        dates = {e.tag.split("}")[1]: (e.text or "").strip()[:10] for e in period}
        members = {}
        for e in c.iter():
            if e.tag.endswith("}explicitMember"):
                members[e.get("dimension").split(":")[-1]] = (e.text or "").strip().split(":")[-1]
        contexts[c.get("id")] = {"start": dates.get("startDate"), "end": dates.get("endDate") or dates.get("instant"),
                                 "members": members}
    facts = []
    for e in root:
        context = contexts.get(e.get("contextRef"))
        value = (e.text or "").strip()
        if context is None or e.get(NIL) == "true" or not value or len(value) > 60 or "<" in value:
            continue
        facts.append({"tag": e.tag.split("}")[1], "value": value, **context})
    return facts
