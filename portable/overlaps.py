#!/usr/bin/env python3
"""Inspect experimental two-channel drafts against original Atlas excerpts."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import quote

if __package__:
    from . import atlas_html as atlas
    from .review_server import DATA, SETTINGS, clip_bounds, media_key, records
else:
    import atlas_html as atlas
    from review_server import DATA, SETTINGS, clip_bounds, media_key, records

SCHEMA = "atlas.overlaps.v1"
MAX_BYTES = 48_000_000
MAX_WORDS = 200_000
MAX_LINKS = 100_000
HERE = Path(__file__).resolve().parent
FLAGS = frozenset(("low_confidence", "ambiguous", "insufficient_audio", "bleed",
                   "duplicate", "timing", "model_disagreement", "missing_speech",
                   "unsupported", "other"))


def _require(ok):
    if not ok:
        raise ValueError("Invalid overlap report or source mismatch")


def _fields(items):
    fields = dict(items)
    _require(len(fields) == len(items))
    return fields


def _read(source):
    if type(source) is dict:
        return source
    path = Path(source)
    _require(path.is_file() and 0 < path.stat().st_size <= MAX_BYTES)
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=_fields)


def _ms(value):
    return type(value) is int and 0 <= value < 2**53


def _score(value):
    _require(value is None or (type(value) in (int, float) and 0 <= value <= 1))
    return value


def _flags(values):
    _require(type(values) is list and len(values) <= 32)
    _require(all(isinstance(v, str) and 0 < len(v) <= 128 for v in values))
    return list(dict.fromkeys(v if v in FLAGS else "other" for v in values))


def _channel(raw, item, count):
    _require(type(raw) is dict)
    voice, others = raw.get("voice"), raw.get("candidates", [])
    _require(type(others) is list and len(others) <= count+1)
    _require(all(type(v) is int and -1 <= v < count for v in [voice, *others]))
    _require(type(raw.get("words")) is list and len(raw["words"]) <= 1024)
    words = []
    last = item["windowStartMs"]
    for chunk in raw["words"]:
        _require(type(chunk) is dict)
        text, start, end = (chunk.get(k) for k in ("text", "startMs", "endMs"))
        _require(isinstance(text, str) and 0 < len(text) <= 4096 and "\0" not in text)
        _require(_ms(start) and _ms(end) and last <= start < end <= item["windowEndMs"])
        _require(start < item["endMs"] and item["startMs"] < end)
        words.append([text, start, end, _score(chunk.get("confidence"))])
        last = start
    _require("".join(w[0] for w in words) == raw.get("text"))
    return dict(voice=voice, candidates=list(dict.fromkeys(v for v in others if v != voice)),
                confidence=_score(raw.get("confidence")), words=words, flags=_flags(raw.get("flags", [])))


def _item(raw, voices, parts, session):
    _require(type(raw) is dict)
    keys = ("part", "windowStartMs", "startMs", "endMs", "windowEndMs")
    item = {key: raw.get(key) for key in keys}
    _require(all(_ms(v) for v in item.values()))
    _require(item["windowStartMs"] <= item["startMs"] < item["endMs"] <= item["windowEndMs"])
    sha = raw.get("sha256")
    key = session, str(item["part"])
    _require(isinstance(sha, str) and key in parts and sha.lower() == parts[key]["sha256"])
    status, channels = raw.get("status"), raw.get("channels", [])
    _require(status in ("draft", "abstain") and type(channels) is list)
    _require(len(channels) == 2 or (status == "abstain" and not channels))
    item.update(status=status, flags=_flags(raw.get("flags", [])), channels=[], refs=[])
    if status == "draft":
        item["channels"] = [_channel(c, item, len(voices)) for c in channels]
    # Never serialize suppressed text, candidates or word metadata.
    return item


def _sources(stream, keys, eligible):
    refs = {}
    ordinal = 0
    for tag, block in stream:
        _require(tag == DATA and type(block) is list and len(block) <= 1024)
        for raw in block:
            ordinal += 1
            _require(ordinal <= atlas.MAX_ROWS)
            row = atlas.validate(raw)
            bound = clip_bounds(row)
            if not bound or bound[0] not in keys:
                continue
            key, (start, length), _ = bound
            end = start + row["endAt"] - row["startedAt"]
            _require(_ms(end))
            playable = None
            if eligible is not None and ordinal in eligible:
                _require(eligible[ordinal][:2] == bound[:2])
                playable = start + length
            refs[ordinal] = (key[1], start, end, playable)
    return refs


def _bind(items, refs):
    """Sweep item and excerpt boundaries. End events precede starts at equal time."""
    events = []
    for i, item in enumerate(items):
        part = str(item["part"])
        events.extend([(part, item["startMs"], 1, i), (part, item["endMs"], -1, i)])
    for n, (part, start, end, _) in refs.items():
        events.extend([(part, start, 2, n), (part, end, -2, n)])
    active_items, active_rows = set(), set()
    remaining = MAX_LINKS

    def link(i, n):
        nonlocal remaining
        remaining -= 1
        _require(remaining >= 0)
        _, start, end, playable = refs[n]
        item = items[i]
        # A long transcript row can meet the target after the host's 22 s clip cap.
        if playable is not None and playable <= item["startMs"]:
            playable = None
        item["refs"].append([n, start, end, playable])

    for _, _, event, index in sorted(events):
        if event == -1:
            active_items.remove(index)
        elif event == -2:
            active_rows.remove(index)
        elif event == 1:
            active_items.add(index)
            for n in active_rows:
                link(index, n)
        else:
            active_rows.add(index)
            for i in active_items:
                link(i, index)


def assemble(snapshot, checks, eligible=None):
    source = Path(snapshot)
    report = _read(checks)
    _require(type(report) is dict and report.get("schema") == SCHEMA)
    session = report.get("sessionId")
    _require(isinstance(session, str) and session.strip() and "\0" not in session)
    voices = atlas.speaker_list(report.get("voices"))
    _require(len(voices) <= 128 and len(set(voices)) == len(voices))
    _require(all(v.strip() and v != "unknown" and
                 not any(ord(c) < 32 or 0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069
                         for c in v) for v in voices))
    raw = report.get("items")
    _require(type(raw) is list and 0 < len(raw) <= 5000)
    stream = records(source)
    tag, settings = next(stream, (None, None))
    _require(tag == SETTINGS and type(settings) is dict)
    parts = {media_key(p): p for p in atlas.validate_manifest(settings.get("media"))}
    items, words = [], 0
    for r in raw:
        item = _item(r, voices, parts, session)
        words += sum(len(c["words"]) for c in item["channels"])
        _require(words <= MAX_WORDS)
        items.append(item)
    keys = {(session, str(item["part"])) for item in items}
    _bind(items, _sources(stream, keys, eligible))
    for r, item in zip(raw, items):
        item["refs"].sort()
        if "anchors" in r:
            ids = r["anchors"]
            _require(type(ids) is list and all(type(n) is int for n in ids)
                     and sorted(ids) == [a[0] for a in item["refs"]])
    return dict(atlas=quote(source.name, safe="._-"), voices=voices, items=items)


def render(payload, *, clips=False):
    css = (HERE / "overlaps.css").read_text("utf8")
    js = (HERE / "overlaps.js").read_text("utf8")
    if clips:
        js = (HERE / "clip_client.js").read_text("utf8") + "\n" + js
    _require("</script" not in js.casefold() and "</style" not in css.casefold())
    encoded = atlas.safe_json(payload)
    _require(len(encoded.encode()) <= MAX_BYTES)
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; "
              + ("connect-src 'self'; media-src blob:; " if clips else "connect-src 'none'; ")
              + "style-src " + atlas.hash_source(css) + "; script-src " + atlas.hash_source(js))
    head = f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="{policy}">
<title>Atlas · קולות חופפים</title><style>{css}</style></head>
<body><header></header><main><nav></nav><section id="review"></section>
<section id="original"></section><footer></footer></main>
<noscript>JavaScript is required.</noscript>
<script type="application/json" id="source">"""
    return (head, encoded, "</script><script>", js, "</script></body></html>"), policy


def listening_page(snapshot, checks, eligible, *, playback=None):
    report = _read(checks)
    payload = assemble(snapshot, report, eligible)
    if playback is not None:
        # Bind every allowed window on the host. A gap in speech recognition
        # should never prevent inspection of the corresponding source sound.
        manifest, windows, limit = playback
        for n, (item, raw) in enumerate(zip(payload["items"], report["items"]), 1):
            part = manifest[report["sessionId"], str(item["part"])]
            _require(part["sha256"] == raw["sha256"].lower())
            length = item["windowEndMs"] - item["windowStartMs"]
            if 0 < length <= limit:
                windows[n] = part, item["windowStartMs"], length
                item["playback"] = n
    payload["atlas"] = "./"
    chunks, policy = render(payload, clips=True)
    return [c.encode() for c in chunks], policy + "; frame-ancestors 'none'"


def build(snapshot, checks, destination, *, force=False):
    source, report, out = map(Path, (snapshot, checks, destination))
    _require(source.parent.resolve() == out.parent.resolve()
             and source.suffix.lower() == out.suffix.lower() == ".html"
             and out.resolve() not in (source.resolve(), report.resolve()))
    if out.exists() and not force:
        raise FileExistsError
    chunks, _ = render(assemble(source, report))
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=out.parent, encoding="utf8", delete=False) as f:
            temp = Path(f.name)
            f.writelines(chunks)
            f.flush()
            os.fsync(f.fileno())
        if force:
            os.replace(temp, out)
        else:
            os.link(temp, out)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot")
    p.add_argument("checks")
    p.add_argument("destination")
    p.add_argument("--force", action="store_true")
    args = p.parse_args()
    build(args.snapshot, args.checks, args.destination, force=args.force)
