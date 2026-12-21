#!/usr/bin/env python3
"""Make a standalone read-only Atlas viewer from a local evidence JSONL stream."""
import argparse
import base64
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata

HERE = Path(__file__).resolve().parent
WEB = HERE.parent / "web"
MAX_BYTES = 45 * 1024 * 1024
MAX_ROWS = 100_000
MAX_CHUNK = 1024 * 512
STRINGS = {"id", "sessionId", "text", "originalText", "originalSpeaker", "attribution", "speaker", "language", "kind", "summary",
           "project", "model", "decision", "classification", "timing"}
TIMING_MODES = {"window", "whisper-dtw-base-v1", "zipformer-emission-estimate-v1"}
TIMES = {"startedAt", "endAt", "offsetMs", "partOffsetMs", "revision", "reviewedAt"}
FLOATS = {"confidence", "relevance"}
FLAGS = {"overlap", "verified"}
FIELDS = STRINGS | TIMES | FLOATS | FLAGS | {"part", "topics"}
WORD_STRINGS = {"text", "speaker", "attribution", "primary_speaker", "secondary_speaker",
                "primary_attribution", "secondary_attribution", "cross_check"}
WORD_TIMES = {"start_ms", "end_ms", "overlap_ms"}


def safe_json(value):
    """Keep raw Unicode intact while excluding every HTML script terminator."""
    text = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def hash_source(text):
    digest = hashlib.sha256(text.encode()).digest()
    return "'sha256-" + base64.b64encode(digest).decode() + "'"


def parse_pivot(value):
    if value is None:
        return None
    if value.isdecimal():
        ms = int(value)
    else:
        date = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.tzinfo is None:
            date = date.replace(tzinfo=dt.timezone.utc)
        ms = int(date.timestamp() * 1000)
    if not 0 < ms < 4_100_000_000_000:
        raise ValueError("pivot is outside the supported range")
    return ms


def valid_part(value):
    return (type(value) is int and 0 <= value < 2**53) or (
        isinstance(value, str) and 0 < len(value) <= 200 and "\x00" not in value
    )


def speaker_list(values):
    if not isinstance(values, list) or len(values) > 128 or not all(
        isinstance(label, str) and len(label) <= 256 and "\x00" not in label for label in values
    ):
        raise ValueError
    return values


def speaker_turns(row):
    """Validate the exact UTF-16 positions Android stored for manual labels."""
    turns = row["speakerTurns"]
    text = row["text"]
    if (row.get("speaker") != "unknown" or row.get("attribution") not in ("user_turns", "imported_turns")
            or not isinstance(turns, list) or not 2 <= len(turns) <= 16 or len(text.encode("utf-16-le")) > 16384):
        raise ValueError
    allowed = {0}
    seen = False
    offset = 0
    # Python's \s also contains four C0 separators excluded by White_Space.
    for i, char in enumerate(text):
        if i == 0 or text[i-1].isspace() and text[i-1] not in "\x1c\x1d\x1e\x1f":
            j = i
            while j < len(text) and text[j] in "\"'([{«‹‘“‚„׳״":
                j += 1
            if j < len(text) and unicodedata.category(text[j])[0] in "LNS":
                if seen:
                    allowed.add(offset)
                seen = True
        offset += 1 + (ord(char) > 65535)
    last, previous = -1, None
    for i, turn in enumerate(turns):
        if not isinstance(turn, dict) or set(turn) != {"start", "speaker"}:
            raise ValueError
        start, label = turn["start"], turn["speaker"]
        if (type(start) is not int or start not in allowed or start <= last or i == 0 and start != 0
                or not isinstance(label, str) or label == previous or len(label.encode("utf-16-le")) > 160
                or label.strip() != label or not any(unicodedata.category(c)[0] in "LNS" for c in label)
                or re.fullmatch(r"(?:s[0-9]{3,6}|unknown)", label, re.IGNORECASE)
                or re.search(r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]", label)):
            raise ValueError
        last, previous = start, label
    return turns


def word_record(original):
    if not isinstance(original, dict) or not isinstance(original.get("text"), str):
        raise ValueError
    allowed = WORD_STRINGS | WORD_TIMES | {"probability", "review", "candidates"}
    record = {k: v for k, v in original.items() if k in allowed and v is not None}
    for k, value in record.items():
        if k in WORD_STRINGS and (not isinstance(value, str) or "\x00" in value):
            raise ValueError
        if k in WORD_TIMES and (type(value) is not int or not 0 <= value < 2**53):
            raise ValueError
        if k == "probability" and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError
        if k == "review" and type(value) is not bool:
            raise ValueError
        if k == "candidates":
            speaker_list(value)
    return record


def validate(row, include_words=False):
    if not isinstance(row, dict) or not {"id", "sessionId", "startedAt", "text", "topics"} <= row.keys():
        raise ValueError
    obj = {k: v for k, v in row.items() if k in FIELDS and v is not None}
    for key in ("id", "sessionId", "startedAt", "text", "topics"):
        if key not in obj:
            raise ValueError
    for k, value in obj.items():
        if k in STRINGS and (not isinstance(value, str) or "\x00" in value):
            raise ValueError
        if k == "timing" and value not in TIMING_MODES:
            raise ValueError
        if k in TIMES and (type(value) is not int or not 0 <= value < 2**53):
            raise ValueError
        if k in FLOATS and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError
        if k in FLAGS and type(value) is not bool:
            raise ValueError
        if k == "part" and not valid_part(value):
            raise ValueError
    if not 0 < obj["startedAt"] < 4_100_000_000_000:
        raise ValueError
    paths = obj["topics"]
    if not isinstance(paths, list) or len(paths) > 64:
        raise ValueError
    for path in paths:
        if not isinstance(path, list) or len(path) > 24:
            raise ValueError
        if not all(isinstance(name, str) and len(name) <= 512 and "\x00" not in name for name in path):
            raise ValueError
    if "speakerTurns" in row:
        obj["speakerTurns"] = speaker_turns(row)
    if include_words:
        for key in ("primary_speaker", "secondary_speaker", "cross_check"):
            if row.get(key) is not None:
                if not isinstance(row[key], str) or len(row[key]) > 256 or "\x00" in row[key]:
                    raise ValueError
                obj[key] = row[key]
        if row.get("candidates") is not None:
            obj["candidates"] = speaker_list(row["candidates"])
        if row.get("words") is not None:
            if not isinstance(row["words"], list) or len(row["words"]) > 1024:
                raise ValueError
            obj["words"] = [word_record(word) for word in row["words"]]
    return obj


def read_manifest(path):
    if not path:
        return []
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("media manifest too large")
    records = json.loads(path.read_text(encoding="utf-8-sig"))
    return validate_manifest(records)


def validate_manifest(records):
    if not isinstance(records, list):
        raise ValueError("expected an array of media parts")
    result = []
    keys = set()
    fields = {"sessionId", "part", "basename", "bytes", "sha256"}
    for item in records:
        if not isinstance(item, dict) or not fields <= item.keys():
            raise ValueError("invalid media record")
        record = {k: item[k] for k in sorted(fields)}
        name = record["basename"]
        if not isinstance(name, str) or name in ("", ".", "..") or any(c in name for c in "/\\\x00"):
            raise ValueError("media records require basenames only")
        if not isinstance(record["sessionId"], str) or not valid_part(record["part"]):
            raise ValueError("invalid session or part")
        length = record["bytes"]
        if type(length) is not int or not 0 < length < 2**53:
            raise ValueError("invalid file size")
        if not isinstance(record["sha256"], str) or not re.fullmatch(r"[0-9a-fA-F]{64}", record["sha256"]):
            raise ValueError("invalid SHA-256")
        record["sha256"] = record["sha256"].lower()
        key = record["sessionId"], str(record["part"])
        if key in keys:
            raise ValueError("duplicate session + part")
        keys.add(key)
        result.append(record)
    return result


def html_start(out, scripts, styles, with_audio, *, local_clips=False):
    for text in scripts:
        if "</script" in text.lower():
            raise ValueError("unsafe script template")
    if "</style" in styles.lower():
        raise ValueError("unsafe stylesheet template")
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; "
              "connect-src " + ("'self'" if local_clips else "'none'") + "; frame-src 'none'; worker-src 'none'; "
              "media-src " + ("blob:" if with_audio else "'none'") + "; "
              "style-src " + hash_source(styles) + "; style-src-attr 'unsafe-inline'; "
              "script-src " + " ".join(map(hash_source, scripts)))
    out.write('<!doctype html>\n<html dir="rtl" lang="he"><head><meta charset="utf-8">\n')
    out.write('<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n')
    out.write('<meta name="referrer" content="no-referrer">\n')
    out.write('<meta http-equiv="Content-Security-Policy" content="' + policy + '">\n')
    out.write('<title>Chronicle Atlas · Local</title><style>' + styles + '</style></head>\n')
    out.write('<body><header id="header"></header><main id="main"></main><nav id="nav"></nav>')
    out.write('<dialog id="modal"></dialog><div id="toast" role="status"></div>\n')
    out.write('<noscript>JavaScript is required for the offline viewer.</noscript>\n')
    return policy


def rows_to_html(src, out, include_words=False):
    count = 0
    total = 0
    batch = []
    size = 0

    def flush():
        out.write('<script class="atlas-data" type="application/json">[' + ",".join(batch) + ']</script>\n')
        batch.clear()

    while True:
        line = src.readline(MAX_BYTES - total + 1)
        if not line:
            break
        total += len(line)
        if total > MAX_BYTES:
            raise ValueError("input exceeds 45 MiB")
        if not line.strip():
            continue
        count += 1
        if count > MAX_ROWS:
            raise ValueError("over 100,000 rows")
        try:
            row = validate(json.loads(line.decode("utf-8-sig")), include_words)
            encoded = safe_json(row)
            size += len(encoded.encode())
        except (UnicodeError, ValueError, TypeError, RecursionError, OverflowError):
            raise ValueError(f"invalid evidence record {count}") from None
        batch.append(encoded)
        if size >= MAX_CHUNK or len(batch) >= 1024:
            flush()
            size = 0
    if batch:
        flush()
    if not count:
        raise ValueError("no evidence rows")
    return count


def viewer_assets(local_clips=False):
    styles = "\n".join(p.read_text(encoding="utf-8") for p in (WEB / "atlas.css", HERE / "voices.css"))
    paths = [HERE / "reader.js", HERE / "voices.js", WEB / "replay.js", WEB / "turns.js", WEB / "atlas.js"]
    if local_clips:
        paths.insert(1, HERE / "clip_client.js")
    return styles, [p.read_text(encoding="utf-8") for p in paths]


def build(source, destination, pivot=None, media=None, force=False, include_words=False):
    source = Path(source)
    destination = Path(destination)
    if destination.suffix.lower() not in (".html", ".htm"):
        raise ValueError("output must be an HTML file")
    if destination.resolve() == source.resolve() or (media and destination.resolve() == Path(media).resolve()):
        raise ValueError("input and output must differ")
    if not force and destination.exists():
        raise ValueError("output exists, use --force to replace it")
    manifest = read_manifest(Path(media) if media else None)
    settings = {"pivot": parse_pivot(pivot), "media": manifest}
    styles, scripts = viewer_assets()
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=destination.parent, delete=False) as out:
            temp = Path(out.name)
            html_start(out, scripts, styles, bool(manifest))
            out.write('<script id="atlas-settings" type="application/json">' + safe_json(settings) + '</script>\n')
            with source.open("rb") as src:
                count = rows_to_html(src, out, include_words)
            for script in scripts:
                out.write("<script>" + script + "</script>\n")
            out.write("</body></html>\n")
            out.flush()
            os.fsync(out.fileno())
        if force:
            os.replace(temp, destination)
        else:
            # Atomic no-clobber publish, including for concurrent exports.
            os.link(temp, destination)
        return count
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pivot", help="Epoch ms or ISO-8601. A missing zone means UTC.")
    parser.add_argument("--media-manifest", type=Path, help="Optional metadata only. Audio is never read by this exporter.")
    parser.add_argument("--include-words", action="store_true", help="Also embed word timing and attribution hypotheses")
    parser.add_argument("--force", action="store_true", help="Replace an existing HTML output")
    args = parser.parse_args()
    try:
        count = build(args.input, args.output, args.pivot, args.media_manifest, args.force, args.include_words)
    except (OSError, ValueError, UnicodeError, OverflowError, RecursionError) as error:
        public = str(error) if type(error) is ValueError and str(error).startswith(("invalid evidence record", "output ", "input ", "over ", "no evidence")) else "check input schema, pivot, manifest and destination permissions"
        print("Export failed — " + public, file=sys.stderr)
        return 1
    print(f"Exported {count} rows. Keep the unencrypted HTML private.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
