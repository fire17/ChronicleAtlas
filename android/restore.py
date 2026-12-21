#!/usr/bin/env python3
"""Reassemble one local Chronicle Atlas backup folder. Python 3.10+ standard library."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

SAMPLE_RATE = 24_000
FRAME_SAMPLES = 1_024
MAX_FRAMES = 704
MAX_MANIFEST = 32 * 1024 * 1024
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class InvalidArchive(ValueError):
    """Safe to print. Messages contain no provider paths, filenames or session identifiers."""


def require(condition, message):
    if not condition:
        raise InvalidArchive(message)


def millis(frames):
    return frames * FRAME_SAMPLES * 1000 // SAMPLE_RATE


def bounded_file(path, limit, *, allow_empty=False):
    require(not path.is_symlink() and path.is_file(), "Expected a regular local file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        info = os.fstat(handle.fileno())
        require(stat.S_ISREG(info.st_mode) and (allow_empty or info.st_size > 0) and
                info.st_size <= limit, "Invalid file size")
        return handle.read(limit + 1)


def unique_keys(items):
    result = {}
    for key, value in items:
        require(key not in result, "Repeated receipt field")
        result[key] = value
    return result


def decode_receipt(raw):
    try:
        item = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    except (ValueError, RecursionError) as error:
        raise InvalidArchive("Unreadable receipt") from error
    require(type(item) is dict and item.get("schema") == "chronicle.backup.segment.v1",
            "Unexpected receipt format")
    require(isinstance(item.get("sessionId"), str) and UUID.fullmatch(item["sessionId"]),
            "Invalid session identifier")
    for key in ("sampleRate", "samplesPerFrame", "startFrame", "frames",
                "bytes", "offsetMs", "durationMs", "startedAt"):
        require(type(item.get(key)) is int, "Invalid receipt dimensions")
    require(item["sampleRate"] == SAMPLE_RATE and item["samplesPerFrame"] == FRAME_SAMPLES,
            "Unsupported audio format")
    frames = item["frames"]
    start = item["startFrame"]
    require(1 <= frames <= MAX_FRAMES and 8 * frames <= item["bytes"] <= 8191 * frames,
            "Invalid segment size")
    require(0 <= start < 10**16 and 0 < item["startedAt"] < 10**15 and
            item["offsetMs"] == millis(start) and
            item["durationMs"] == millis(start + frames) - millis(start), "Invalid clocks")
    name = item.get("audio")
    require(isinstance(name, str) and 1 <= len(name) <= 255 and name not in (".", "..") and
            all(ord(c) >= 32 and c not in "/\\:" for c in name), "Unsafe audio name")
    require(isinstance(item.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", item["sha256"]),
            "Missing or invalid checksum")
    return item


def audio_bytes(folder, item):
    data = bounded_file(folder / item["audio"], item["bytes"])
    require(len(data) == item["bytes"] and hashlib.sha256(data).hexdigest() == item["sha256"],
            "Audio does not match its receipt")
    cursor = 0
    for _ in range(item["frames"]):
        header = data[cursor:cursor + 7]
        require(len(header) == 7 and header[:3] == b"\xff\xf1\x58" and header[3] & 252 == 64 and
                header[6] == 252, "Unexpected ADTS header")
        length = ((header[3] & 3) << 11) | (header[4] << 3) | (header[5] >> 5)
        require(8 <= length <= len(data) - cursor, "Truncated ADTS frame")
        cursor += length
    require(cursor == len(data), "Unexpected trailing audio")
    return data


def receipt_group(base, paths):
    valid = []
    rejected = []
    for path in paths:
        raw = bounded_file(path, 8192, allow_empty=True)
        try:
            item = decode_receipt(raw)
        except InvalidArchive:
            rejected.append(raw)
            continue
        if base is not None:
            require(base == f"{item['startFrame']:016d}_{item['startedAt']}", "Receipt clocks differ from name")
        valid.append((item, raw))
    for prefix in rejected:
        require(base is not None and any(len(prefix) < len(raw) and raw.startswith(prefix)
                                         for _, raw in valid), "Unreadable or conflicting receipt")
    return [item for item, _ in valid], len(rejected)


def end_receipt(session, unique, frames, size):
    digest = hashlib.sha256()
    for key in sorted(unique):
        item = unique[key]
        fields = ("startFrame", "frames", "startedAt", "bytes", "sha256")
        line = "\t".join(str(item[field]) for field in fields) + "\n"
        digest.update(line.encode("ascii"))
    return (f"chronicle.backup.end.v1\n{session}\n{len(unique)}\n{frames}\n"
            f"{millis(frames)}\n{size}\n{digest.hexdigest()}\n").encode("ascii")


def restore(folder: Path, output: Path, expected_duration_ms=None):
    """Validate every receipt in one session folder and publish a new timeline ZIP."""
    require(folder.is_dir() and not folder.is_symlink(), "Expected one local session folder")
    require(output.suffix.lower() == ".zip" and not os.path.lexists(output),
            "Choose a new .zip output file")
    unique = {}
    used = set()
    markers = []
    groups = {}
    partial_retries = 0
    session = None
    for path in folder.iterdir():
        if re.fullmatch(r"session\.complete(?: \([0-9]{1,6}\))?\.txt", path.name):
            require(len(markers) < 32, "Too many end receipts")
            markers.append(bounded_file(path, 8192, allow_empty=True))
            continue
        if path.suffix.lower() != ".json":
            continue
        match = re.fullmatch(r"([0-9]{16}_[0-9]{1,15})\.receipt(?: \([0-9]{1,6}\))?\.json", path.name)
        key = (match[1], None) if match else (None, path.name)
        group = groups.setdefault(key, [])
        require(len(group) < 128, "Too many retries for a single segment")
        group.append(path)
    for (base, _), paths in groups.items():
        receipts, partial = receipt_group(base, paths)
        partial_retries += partial
        for item in receipts:
            session = session or item["sessionId"]
            require(session == item["sessionId"], "Mixed recording sessions")
            used.add(item["audio"])
            previous = unique.setdefault(item["startFrame"], item)
            if previous is not item:
                # The provider can append a suffix when a copy is retried.
                require(dict(previous, audio="") == dict(item, audio=""), "Conflicting duplicate receipt")
                audio_bytes(folder, item)
    require(unique, "No complete receipts")
    parts = []
    count = size = 0
    for position in sorted(unique):
        item = unique[position]
        require(position == count, "Missing or overlapping audio segments")
        part = {key: item[key] for key in
                ("startFrame", "frames", "offsetMs", "durationMs", "startedAt", "bytes")}
        parts.append(dict(part, byteOffset=size))
        count += item["frames"]
        size += item["bytes"]
    duration = millis(count)
    end = end_receipt(session, unique, count, size)
    require(all(end.startswith(marker) for marker in markers), "End receipt does not match this timeline")
    complete = end in markers
    require(expected_duration_ms is None or expected_duration_ms == duration,
            "Duration differs from the expected recording")
    manifest = json.dumps(dict(schema="chronicle.timeline.v1", sessionId=session,
                               audio="recording.aac", sampleRate=SAMPLE_RATE,
                               samplesPerFrame=FRAME_SAMPLES, durationMs=duration, bytes=size,
                               segments=parts), separators=(",", ":")).encode()
    require(len(manifest) <= MAX_MANIFEST, "Timeline exceeds the speech reader size limit")
    unused = sum(p.suffix.lower() == ".aac" and p.name not in used for p in folder.iterdir())
    # A single segment is materialized at a time. Only the new destination ZIP needs disk space.
    descriptor, name = tempfile.mkstemp(prefix=".atlas-", dir=output.parent)
    try:
        with os.fdopen(descriptor, "w+b") as stream:
            with ZipFile(stream, mode="w") as archive:
                archive.writestr("timeline.json", manifest, compress_type=ZIP_DEFLATED)
                audio = ZipInfo("recording.aac")
                audio.compress_type = ZIP_STORED
                audio.file_size = size
                with archive.open(audio, "w") as sink:
                    for part in parts:
                        sink.write(audio_bytes(folder, unique[part["startFrame"]]))
            stream.flush()
            os.fsync(stream.fileno())
            with ZipFile(stream) as archive:
                require(archive.testzip() is None, "Output ZIP integrity check failed")
        # Same directory, atomic no-overwrite publication on filesystems with hard links.
        os.link(name, output)
    finally:
        os.unlink(name)
    return dict(segments=len(parts), bytes=size, durationMs=duration,
                unreferencedAacFiles=unused, hasEndReceipt=complete, partialReceiptRetries=partial_retries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_folder", type=Path)
    parser.add_argument("new_output_zip", type=Path)
    parser.add_argument("--expected-duration-ms", type=int)
    args = parser.parse_args()
    try:
        result = restore(args.session_folder, args.new_output_zip, args.expected_duration_ms)
    except InvalidArchive as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, BadZipFile):
        print("Cannot read source or create a verified ZIP in this destination.", file=sys.stderr)
        return 1
    if args.expected_duration_ms is None and not result["hasEndReceipt"]:
        print("Verified contiguous prefix only. Receipts cannot reveal a missing final segment.",
              file=sys.stderr)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
