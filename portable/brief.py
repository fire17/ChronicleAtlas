#!/usr/bin/env python3
"""Build a private, read-only daily brief from a sibling Atlas snapshot and proposed cards.

    python3 -B portable/brief.py Atlas.html CARDS.json Brief.html --zone Asia/Jerusalem

Citations use unique source row IDs, never row positions. Output contains plaintext
interpretations and only the excerpts they cite. Keep both HTML files private.
The initial date is the local date with the most cited notes, latest on ties.
Each note appears on all days and in all hours containing a citation start.
Prior references use lower card numbers. Topic-only associations are displayed separately.
Input limits are 2,000 proposed notes and 16 MiB of UTF-8 JSON.
"""
import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if __package__:
    from . import atlas_html as atlas
    from .review_server import records, DATA, SETTINGS
else:
    import atlas_html as atlas
    from review_server import records, DATA, SETTINGS


KINDS = {"action", "vision", "question", "idea", "decision", "observation", "note", "belief"}
MAX_CARDS = 2_000
MAX_INPUT = 16 * 1024 * 1024


def require(condition):
    if not condition:
        raise ValueError


def label(value, limit=512):
    require(isinstance(value, str) and bool(value.strip()) and len(value) <= limit and "\x00" not in value)
    return value


def read_cards(path):
    require(path.is_file() and 0 < path.stat().st_size <= MAX_INPUT)
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(raw, list) and 0 < len(raw) <= MAX_CARDS)
    cards, seen = [], set()
    for i, record in enumerate(raw, 1):
        try:
            require(isinstance(record, dict))
            number = record["number"]
            require(type(number) is int and 0 <= number < 2**53 and number not in seen)
            seen.add(number)
            paths = record["topics"]
            require(isinstance(paths, list) and len(paths) <= 64)
            topics = []
            for topic in paths:
                require(isinstance(topic, list) and 1 <= len(topic) <= 24)
                names = [label(name) for name in topic]
                if names not in topics:
                    topics.append(names)
            require(record["kind"] in KINDS)
            title = label(record["title"], 1024)
            body = record["body"]
            require(isinstance(body, str) and len(body) <= 100_000 and "\x00" not in body)
            cites = record["cites"]
            require(isinstance(cites, list) and 0 < len(cites) <= atlas.MAX_ROWS)
            cites = list(dict.fromkeys(label(k, 2048) for k in cites))
            project = record.get("project")
            if isinstance(project, str) and not project.strip():
                project = None
            if project is not None:
                project = label(project)
            prior = record.get("prior", [])
            require(isinstance(prior, list) and all(type(n) is int and 0 <= n < number for n in prior))
            priority = record["priority"]
            require(type(priority) in (int, float) and 0 <= priority <= 1 and math.isfinite(priority))
            cards.append({"number": number, "title": title, "body": body, "topics": topics,
                          "kind": record["kind"], "priority": priority, "project": project,
                          "prior": list(dict.fromkeys(prior)), "cites": cites})
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError(f"invalid card at position {i}") from None
    for card in cards:
        if any(n not in seen for n in card["prior"]):
            raise ValueError("unresolved prior card")
    return cards


def union_ms(intervals):
    total = end = 0
    for start, stop in sorted(intervals):
        total += max(0, stop - max(start, end))
        end = max(stop, end)
    return total


def collect(snapshot, cards, zone):
    """Resolve stable IDs in one pass. Never copy source HTML, executable code or media metadata."""
    wanted = {ref for card in cards for ref in card["cites"]}
    anchors, sessions, spans, sources = {}, {}, {}, []
    count = 0
    stream = records(snapshot)
    tag, settings = next(stream, (None, None))
    require(tag == SETTINGS and isinstance(settings, dict))
    for tag, chunk in stream:
        require(tag == DATA and isinstance(chunk, list) and len(chunk) <= 1024)
        for raw in chunk:
            count += 1
            require(count <= atlas.MAX_ROWS)
            row = atlas.validate(raw)
            key, session = row["id"], row["sessionId"]
            start, end = row["startedAt"], row.get("endAt")
            require(end is None or start <= end < 4_100_000_000_000)
            if session not in sessions:
                sessions[session] = len(sessions) + 1
                spans[session] = []
            if end is not None and end > start:
                spans[session].append((start, end))
            if key not in wanted:
                continue
            if key in anchors:
                raise ValueError("ambiguous citation ID")
            anchors[key] = count
            local = dt.datetime.fromtimestamp(start / 1000, zone)
            source = {"anchor": count, "session": sessions[session], "start": start, "end": end,
                      "day": local.date().isoformat(), "hour": local.hour, "text": row["text"]}
            for field in ("speaker", "verified", "overlap", "originalText"):
                if field in row:
                    source[field] = row[field]
            sources.append(source)
    if len(anchors) != len(wanted):
        raise ValueError("unresolved citation ID")
    for card in cards:
        card["cites"] = [anchors[k] for k in card["cites"]]
    coverage = {"sessions": len(sessions), "rows": count, "ms": sum(map(union_ms, spans.values()))}
    return {"zone": zone.key, "atlas": quote(snapshot.name, safe="._-"), "sources": sources,
            "cards": cards, "coverage": coverage}


def document(payload):
    here = Path(__file__).resolve().parent
    js = (here / "brief.js").read_text(encoding="utf-8")
    css = (here / "brief.css").read_text(encoding="utf-8")
    require("</script" not in js.lower() and "</style" not in css.lower())
    policy = ("default-src 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'; "
              "form-action 'none'; connect-src 'none'; worker-src 'none'; media-src 'none'; "
              "style-src " + atlas.hash_source(css) + "; script-src " + atlas.hash_source(js))
    yield f"""<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<title>אטלס · יומן השיחות</title><style>{css}</style></head>
<body><header id="mast"></header><main>
<section id="issue"></section><section id="filters"></section>
<div id="spread"><aside id="outline"></aside><div id="reader">
<div id="heading"></div><div id="articles"></div></div></div>
</main><footer id="colophon"></footer><noscript>JavaScript is required to read the brief.</noscript>
<script type="application/json" id="brief">"""
    yield atlas.safe_json(payload)
    yield f"</script>\n<script>{js}</script>\n</body></html>\n"


def build(snapshot, cards, output, zone="Asia/Jerusalem", force=False):
    snapshot, cards, output = map(Path, (snapshot, cards, output))
    if snapshot.suffix.lower() not in {".html", ".htm"} or output.suffix.lower() not in {".html", ".htm"}:
        raise ValueError("expected an HTML snapshot and HTML output")
    if snapshot.parent.resolve() != output.parent.resolve():
        raise ValueError("put the output beside the snapshot for local links")
    if output.resolve() in (snapshot.resolve(), cards.resolve()):
        raise ValueError("output must differ from inputs")
    if output.exists() and not force:
        raise ValueError("output exists, use --force to replace it")
    payload = collect(snapshot, read_cards(cards), ZoneInfo(zone))
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=output.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.writelines(document(payload))
            stream.flush()
            os.fsync(stream.fileno())
        if force:
            os.replace(temp, output)
        else:
            os.link(temp, output)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return len(payload["cards"]), len(payload["sources"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("cards", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--zone", default="Asia/Jerusalem", help="IANA time zone for grouping cited excerpts")
    parser.add_argument("--force", action="store_true", help="Atomically replace an existing brief")
    args = parser.parse_args()
    try:
        total, cited = build(args.snapshot, args.cards, args.output, args.zone, args.force)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError, ZoneInfoNotFoundError) as exc:
        safe = ("invalid card at position ", "ambiguous citation ID", "unresolved citation ID", "unresolved prior card",
                "output exists", "output must differ", "put the output beside", "expected an HTML")
        message = str(exc) if type(exc) is ValueError and str(exc).startswith(safe) else "check schema, zone and permissions"
        print("Brief failed — " + message, file=sys.stderr)
        return 1
    print(f"Exported {total} proposed notes and {cited} excerpts. Keep both HTML files private.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
