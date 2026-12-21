#!/usr/bin/env python3
"""Create a blind, audio-only, private speaker annotation workbook."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

if __package__:
    from . import atlas_html as atlas
    from .review_server import records, DATA, SETTINGS, media_key, clip_bounds
else:
    import atlas_html as atlas
    from review_server import records, DATA, SETTINGS, media_key, clip_bounds

PLAN = "atlas.annotation_plan.v1"
DRAFT = "atlas.annotation.v1"
MAX_SAMPLES = 200
MAX_SPANS = 64
MAX_DRAFT = 8 * 1024 * 1024
VOICES = {f"V{i:02}" for i in range(1, 17)}
HERE = Path(__file__).resolve().parent


def require(ok):
    if not ok:
        raise ValueError("Invalid or mismatched annotation data")


def _fields(items):
    values = dict(items)
    require(len(values) == len(items))
    return values


def _document(value, maximum):
    if type(value) is dict:
        return value
    path = Path(value)
    require(path.is_file() and 0 < path.stat().st_size <= maximum)
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=_fields)


def _digest(value):
    return hashlib.sha256(atlas.safe_json(value).encode("utf8")).hexdigest()


def _assemble(snapshot, plan, eligible=None):
    plan = _document(plan, 65536)
    require(type(plan) is dict and set(plan) == {"schema", "anchors"} and plan["schema"] == PLAN)
    anchors = plan["anchors"]
    require(type(anchors) is list and 0 < len(anchors) <= MAX_SAMPLES)
    require(all(type(k) is int and 0 < k <= atlas.MAX_ROWS for k in anchors))
    selected = set(anchors)
    require(len(selected) == len(anchors))

    stream = records(Path(snapshot))
    tag, settings = next(stream, (None, None))
    require(tag == SETTINGS and type(settings) is dict)
    parts = {media_key(p): p for p in atlas.validate_manifest(settings.get("media"))}
    found, index, media = {}, {}, []
    sessions, source_ids = set(), set()
    ordinal = 0
    for tag, rows in stream:
        require(tag == DATA and type(rows) is list and len(rows) <= 1024)
        for original in rows:
            ordinal += 1
            require(ordinal <= atlas.MAX_ROWS)
            if ordinal not in selected:
                continue
            row = atlas.validate(original)
            bounds = clip_bounds(row)
            require(bounds and bounds[0] in parts and "offsetMs" in row)
            if eligible is not None:
                require(ordinal in eligible and eligible[ordinal][:2] == bounds[:2])
            key, (start, length), _ = bounds
            source_length = row["endAt"] - row["startedAt"]
            require(start + length < 2**53 and row["offsetMs"] + source_length < 2**53)
            sessions.add(row["sessionId"])
            source_ids.add(row["id"])
            require(len(sessions) == 1 and len(source_ids) == len(found) + 1)
            part = parts[key]
            if key not in index:
                index[key] = len(media)
                media.append({"bytes": part["bytes"], "sha256": part["sha256"]})
            # Include only the binding in the workbook. File names, transcript,
            # speaker labels, word times, classifications and row IDs stay out.
            signature = _digest([
                PLAN, ordinal, row["sessionId"], row["id"], row.get("revision", 0),
                row["startedAt"], row["endAt"], row["offsetMs"], row["part"],
                start, length, part["bytes"], part["sha256"],
            ])
            found[ordinal] = {
                "anchor": ordinal, "signature": signature, "media": index[key],
                "partOffsetMs": start, "durationMs": length, "sourceDurationMs": source_length,
            }
    require(len(found) == len(anchors))
    samples = [found[k] for k in anchors]
    return {"setSignature": _digest([PLAN, [s["signature"] for s in samples]]),
            "media": media, "samples": samples}


def assemble(snapshot, plan):
    """Return the sanitized sample set. Plan can be a path or a decoded object."""
    return _assemble(snapshot, plan)


def _range(item, duration):
    require(type(item) is dict)
    a, b = item.get("startMs"), item.get("endMs")
    require(type(a) is int and type(b) is int and 0 <= a < b <= duration)
    return a, b


def validate_export(payload, draft):
    """Validate source binding and treatment of unlabeled time before scoring."""
    draft = _document(draft, MAX_DRAFT)
    require(type(draft) is dict and set(draft) == {"schema", "setSignature", "roster", "samples"})
    require(draft["schema"] == DRAFT and draft["setSignature"] == payload["setSignature"])
    roster = draft["roster"]
    require(type(roster) is list and len(roster) <= len(VOICES))
    require(all(type(v) is str and v in VOICES for v in roster) and len(set(roster)) == len(roster))
    samples = draft["samples"]
    require(type(samples) is list and len(samples) == len(payload["samples"]))
    for sample, expected in zip(samples, payload["samples"], strict=True):
        require(type(sample) is dict and set(sample) == {
            "anchor", "signature", "durationMs", "sourceDurationMs", "status", "spans", "uncovered",
        })
        for field in ("anchor", "signature", "durationMs", "sourceDurationMs"):
            require(type(sample[field]) is type(expected[field]) and sample[field] == expected[field])
        spans = sample["spans"]
        require(type(spans) is list and len(spans) <= MAX_SPANS)
        gaps = []
        cursor = 0
        for span in spans:
            a, b = _range(span, sample["durationMs"])
            require(set(span) == {
                "startMs", "endMs", "voices", "unknown", "uncertain", "nonSpeech", "remote", "confidence",
            })
            require(a >= cursor)
            if a > cursor:
                gaps.append((cursor, a))
            cursor = b
            voices = span["voices"]
            require(type(voices) is list and len(voices) <= len(roster))
            require(all(v in roster for v in voices) and len(set(voices)) == len(voices))
            require(all(type(span[k]) is bool for k in ("unknown", "uncertain", "nonSpeech", "remote")))
            require(not (span["nonSpeech"] and span["remote"]))
            require(span["nonSpeech"] != bool(voices or span["unknown"]))
            confidence = span["confidence"]
            require(type(confidence) in (int, float) and 0 <= confidence <= 1 and math.isfinite(confidence))
        if cursor < sample["sourceDurationMs"]:
            gaps.append((cursor, sample["sourceDurationMs"]))
        uncovered = sample["uncovered"]
        require(type(uncovered) is list and len(uncovered) == len(gaps))
        for gap, expected_range in zip(uncovered, gaps, strict=True):
            require(_range(gap, sample["sourceDurationMs"]) == expected_range and set(gap) == {"startMs", "endMs"})
        if spans:
            require(sample["status"] == ("partial" if gaps else "saved"))
        else:
            require(sample["status"] in ("pending", "skipped"))
    return draft


def render(payload, *, clips=False):
    css = (HERE / "annotate.css").read_text("utf8")
    script = (HERE / "annotate.js").read_text("utf8")
    if clips:
        script = (HERE / "clip_client.js").read_text("utf8") + "\n" + script
    require("</script" not in script.casefold() and "</style" not in css.casefold())
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; "
              + ("connect-src 'self'; " if clips else "connect-src 'none'; ")
              + "style-src " + atlas.hash_source(css) + "; script-src " + atlas.hash_source(script))
    head = f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="{policy}">
<title>Atlas · סימון קולות</title><style>{css}</style></head>
<body><header id="head"></header><main></main><dialog aria-labelledby="title"></dialog>
<div id="notice" role="status"></div>
<input hidden type="file" id="audio-file" accept=".wav,audio/wav">
<input hidden type="file" id="resume-file" accept=".json,application/json">
<noscript>JavaScript is required to annotate clips.</noscript>
<script type="application/json" id="samples">"""
    return (head, atlas.safe_json(payload), "</script><script>", script, "</script></body></html>"), policy


def listening_page(snapshot, plan, eligible):
    """Optional integration with the same authenticated loopback host as the reader."""
    chunks, policy = render(_assemble(snapshot, plan, eligible), clips=True)
    return [chunk.encode("utf8") for chunk in chunks], policy + "; frame-ancestors 'none'"


def build(snapshot, plan, destination, *, force=False):
    src, plan, dest = map(Path, (snapshot, plan, destination))
    require(dest.suffix.lower() == ".html" and dest.resolve() not in (src.resolve(), plan.resolve()))
    if dest.exists() and not force:
        raise FileExistsError("Output exists")
    chunks, _ = render(assemble(src, plan))
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=dest.parent, encoding="utf8", delete=False) as out:
            temp = Path(out.name)
            out.writelines(chunks)
            out.flush()
            os.fsync(out.fileno())
        if force:
            os.replace(temp, dest)
        else:
            os.link(temp, dest)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        build(args.snapshot, args.plan, args.destination, force=args.force)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, OverflowError):
        parser.error("Check the local Atlas snapshot, media manifest, annotation plan and output path.")


if __name__ == "__main__":
    main()
