"""Make a private, portable index of passages from a graph and its matching snapshot."""
from __future__ import annotations
import argparse
import base64
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from . import atlas_html as atlas
from .brief import require
from .review_server import records, DATA, SETTINGS
from memory.agent import readonly
from memory.word_evidence import read_frame


def collect(graph, snapshot, zone, model):
    with closing(readonly(graph)) as g, read_frame(g.db):
        if model is None:
            policies = g.db.execute("SELECT DISTINCT model FROM passages LIMIT 2").fetchall()
            require(len(policies) == 1)
            model = policies[0][0]
        pages, keys, sessions = [], {}, {}
        dims = None
        total = 0
        for r in g.db.execute("SELECT * FROM passages WHERE model=? ORDER BY wall,pid LIMIT 8193", (model,)):
            dims = dims or len(r["vector"])
            require(len(pages) < 8192 and 32 <= dims == len(r["vector"]) <= 2048 and any(r["vector"]))
            session = sessions.setdefault(r["session"], len(sessions)+1)
            page = {"v": base64.b64encode(r["vector"]).decode("ascii"), "s": session,
                    "a": r["wall"], "b": r["until"], "rows": []}
            for s in g.db.execute("""SELECT s.session,s.external_id,s.wall,s.end_ms-s.start_ms AS duration,
                       t.original_review AS text,t.verified,t.seq
                FROM passage_sources p JOIN sources s ON s.uid=p.source
                JOIN revisions t ON t.seq=p.revision AND t.source=s.uid
                WHERE p.pid=? AND p.model=? AND t.seq=(SELECT max(seq) FROM revisions WHERE source=s.uid)
                ORDER BY p.ordinal""", (r["pid"],model)):
                k = (s["session"], s["external_id"])
                require(k[0] == r["session"] and k not in keys)
                total += len(s["text"].encode())
                require(total <= 16*1024*1024)
                item = dict(t=s["text"], a=s["wall"], b=s["wall"]+s["duration"],
                            checked=bool(s["verified"]), revision=s["seq"])
                page["rows"].append(item)
                keys[k] = item
            require(1 <= len(page["rows"]) <= 12 and page["a"] == page["rows"][0]["a"]
                    and page["b"] == max(x["b"] for x in page["rows"]))
            pages.append(page)
    require(pages)
    stream = records(snapshot)
    tag, settings = next(stream, (None, None))
    require(tag == SETTINGS and isinstance(settings, dict))
    ordinal = 0
    for tag, chunk in stream:
        require(tag == DATA and isinstance(chunk, list) and len(chunk) <= 1024)
        for raw in chunk:
            ordinal += 1
            require(ordinal <= atlas.MAX_ROWS)
            row = atlas.validate(raw)
            item = keys.get((row["sessionId"],row["id"]))
            if item is None:
                continue
            require("id" not in item and item["a"] == row["startedAt"] and item["b"] == row.get("endAt")
                    and item["t"] == row["text"])
            item["id"] = ordinal
    require(all("id" in x for x in keys.values()))
    return dict(atlas=quote(snapshot.name, safe="._-"), zone=zone.key, pages=pages)


def document(data):
    here = Path(__file__).parent
    js = (here/"connections.js").read_text("utf-8")
    css = (here/"connections.css").read_text("utf-8")
    require("</script" not in js.lower() and "</style" not in css.lower())
    policy = ("default-src 'none'; base-uri 'none'; object-src 'none'; form-action 'none'; "
              "connect-src 'none'; frame-src 'none'; style-src " + atlas.hash_source(css) +
              "; script-src " + atlas.hash_source(js))
    yield f"""<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<title>אטלס · קטעים קשורים</title><style>{css}</style></head>
<body><header id="mast"></header>
<main><section id="intro"></section><section id="panel"></section>
<div id="spread"><section id="seed"></section><section id="related"></section></div></main>
<footer></footer>
<noscript>Enable JavaScript to read this local snapshot.</noscript>
<script type="application/json" id="connections">"""
    yield atlas.safe_json(data)
    yield f"</script>\n<script>{js}</script>\n</body></html>\n"


def build(graph, snapshot, output, zone, model):
    require(snapshot.parent.resolve() == output.parent.resolve())
    require(snapshot.suffix.lower() == output.suffix.lower() == ".html")
    require(output.resolve() not in (snapshot.resolve(), graph.resolve()) and not output.exists())
    data = collect(graph, snapshot, ZoneInfo(zone), model)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=output.parent, delete=False) as f:
            temp = Path(f.name)
            f.writelines(document(data))
            f.flush()
            os.fsync(f.fileno())
        os.link(temp, output)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return len(data["pages"]), sum(len(p["rows"]) for p in data["pages"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ["graph", "snapshot", "output"]:
        parser.add_argument(arg, type=Path)
    parser.add_argument("--zone", required=True)
    parser.add_argument("--model")
    args = parser.parse_args()
    try:
        n, rows = build(**vars(args))
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError,
            sqlite3.Error, ZoneInfoNotFoundError):
        print("Check graph, matching snapshot, encoder, zone and unused destination.", file=sys.stderr)
        return 1
    print(f"Exported {n} indexed passages with {rows} sources. Keep both HTML files private.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
