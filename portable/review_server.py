#!/usr/bin/env python3
"""Privately review one Atlas snapshot and selected original clips over IPv4 loopback."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import socketserver
import stat
import subprocess
import sys
import threading
import wave
import webbrowser
from http.server import BaseHTTPRequestHandler

if __package__:
    from . import atlas_html as atlas
    from .adts import AdtsIndex
else:
    import atlas_html as atlas
    from adts import AdtsIndex

MAX_MS = 22_000
RATE = 16_000
SETTINGS = b'<script id="atlas-settings" type="application/json">'
DATA = b'<script class="atlas-data" type="application/json">'
END = b'</script>'


def media_key(row):
    return row["sessionId"], str(row["part"])


def clip_bounds(row):
    """Allow only the excerpt itself or an aligned word plus up to 200 ms on each side."""
    if not {"endAt", "partOffsetMs", "part"} <= row.keys():
        return None
    duration = row["endAt"] - row["startedAt"]
    if duration <= 0:
        return None
    offset = row["partOffsetMs"]
    excerpt = (offset, min(MAX_MS, duration))
    words = {}
    if "offsetMs" in row:
        for i, word in enumerate(row.get("words", [])):
            if "start_ms" not in word or "end_ms" not in word:
                continue
            start = word["start_ms"] - row["offsetMs"]
            end = word["end_ms"] - row["offsetMs"]
            if 0 <= start < end <= duration:
                start = max(0, start - 200)
                words[i] = (offset + start, min(20_000, min(duration, end + 200) - start))
    return media_key(row), excerpt, words


def records(path):
    """Ignore all executable HTML. Consume only inert data lines emitted by atlas_html."""
    limit = 7 * atlas.MAX_BYTES
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError
    with path.open("rb") as stream:
        while line := stream.readline(limit + 1):
            limit -= len(line)
            if limit < 0:
                raise ValueError
            if not line.startswith((SETTINGS, DATA)):
                continue
            tag = SETTINGS if line.startswith(SETTINGS) else DATA
            line = line.rstrip(b"\r\n")
            if not line.endswith(END):
                raise ValueError
            yield tag, json.loads(line[len(tag):-len(END)].decode())


class Review:
    def __init__(self, snapshot, parts, voice_checks=None, annotation_plan=None, overlap_checks=None):
        self.parts = {media_key(p): p for p in atlas.read_manifest(parts)}
        if not self.parts:
            raise ValueError
        # Never execute source HTML, CSS, CSP or scripts supplied by a snapshot.
        styles, scripts = atlas.viewer_assets(local_clips=True)
        head = io.StringIO()
        policy = atlas.html_start(head, scripts, styles, True, local_clips=True)
        self.policy = policy + "; frame-ancestors 'none'"
        self.page = [head.getvalue().encode()]
        self.clips = {}
        iterator = records(snapshot)
        tag, settings = next(iterator, (None, None))
        if tag != SETTINGS or not isinstance(settings, dict):
            raise ValueError
        embedded = {media_key(p): p for p in atlas.validate_manifest(settings.get("media", []))}
        if embedded and embedded != self.parts:
            raise ValueError
        pivot = settings.get("pivot")
        if pivot is not None and (type(pivot) is not int or not 0 < pivot < 4_100_000_000_000):
            raise ValueError
        safe = {"pivot": pivot, "media": list(self.parts.values())}
        self.page.append(SETTINGS + atlas.safe_json(safe).encode() + END + b"\n")
        anchor = 0
        for tag, rows in iterator:
            if tag != DATA or not isinstance(rows, list) or len(rows) > 1024:
                raise ValueError
            batch = []
            for fields in rows:
                anchor += 1
                if anchor > atlas.MAX_ROWS:
                    raise ValueError
                row = atlas.validate(fields, include_words=True)
                bounds = clip_bounds(row)
                if bounds and bounds[0] in self.parts:
                    self.clips[anchor] = bounds
                else:
                    row.pop("partOffsetMs", None)
                batch.append(atlas.safe_json(row).encode())
            self.page.append(DATA + b"[" + b",".join(batch) + b"]" + END + b"\n")
        if not self.clips:
            raise ValueError
        for script in scripts:
            self.page.append(b"<script>" + script.encode() + b"</script>\n")
        self.page.append(b"</body></html>\n")
        self.voices=None
        if voice_checks is not None:
            if __package__:
                from .voice_map import listening_page
            else:
                from voice_map import listening_page
            self.voices=listening_page(snapshot,voice_checks,self.clips)

        self.annotation = None
        if annotation_plan is not None:
            if __package__:
                from .annotate import listening_page
            else:
                from annotate import listening_page
            self.annotation = listening_page(snapshot, annotation_plan, self.clips)

        self.overlaps = None
        self.windows = {}
        if overlap_checks is not None:
            if __package__:
                from .overlaps import listening_page
            else:
                from overlaps import listening_page
            self.overlaps = listening_page(snapshot, overlap_checks, self.clips,
                                           playback=(self.parts, self.windows, MAX_MS))

    def select(self, body):
        value = json.loads(body.decode())
        if isinstance(value, dict) and set(value) == {"overlap"}:
            if type(value["overlap"]) is not int:
                raise ValueError
            return self.windows[value["overlap"]]
        if not isinstance(value, dict) or set(value) not in ({"anchor"}, {"anchor", "word"}):
            raise ValueError
        if type(value["anchor"]) is not int:
            raise ValueError
        part, bounds, words = self.clips[value["anchor"]]
        if "word" in value:
            if type(value["word"]) is not int:
                raise ValueError
            bounds = words[value["word"]]
        return self.parts[part], *bounds


def identity(file):
    info = os.fstat(file.fileno())
    if not stat.S_ISREG(info.st_mode):
        raise ValueError
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class Audio:
    """Hash and decode the same open file. Only an unchanged file identity can reuse a digest."""
    def __init__(self, folder, ffmpeg):
        self.folder = folder
        self.ffmpeg = ffmpeg
        self.verified = {}
        self.lock = threading.Lock()

    def render(self, part, start, length):
        if not self.lock.acquire(blocking=False):
            raise ValueError
        try:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            fd = os.open(part["basename"], flags, dir_fd=self.folder)
            with os.fdopen(fd, "rb", buffering=0) as file:
                stamp = identity(file)
                if stamp[2] != part["bytes"]:
                    raise ValueError
                key = media_key(part)
                previous, index = self.verified.get(key, (None, None))
                if previous != stamp:
                    digest = hashlib.sha256()
                    index = AdtsIndex()
                    while block := file.read(1024 * 1024):
                        digest.update(block)
                        index.feed(block)
                    if digest.hexdigest() != part["sha256"] or identity(file) != stamp:
                        raise ValueError
                    if index.tail != b"":
                        index = None  # No bytes of malformed input or other containers in the cache.
                    self.verified[key] = stamp, index
                offset, trim_us = index.seek(start) if index else (0, start * 1000)
                file.seek(offset)
                wav = self.decode(file, trim_us, length)
                if identity(file) != stamp:
                    raise ValueError
                return wav
        finally:
            self.lock.release()

    def decode(self, file, trim_us, length):
        # Pipe only. No filenames, URLs, playlists or inherited ffmpeg report settings.
        args = [self.ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "pipe",
                "-format_whitelist", "aac,wav,mp3,flac,ogg,mov", "-threads", "1",
                "-i", "pipe:0", "-map", "0:a:0", "-ss", f"{trim_us}us", "-t", f"{length}ms",
                "-ar", str(RATE), "-ac", "1", "-f", "s16le", "-fs", str(MAX_MS * 32), "pipe:1"]
        pcm = subprocess.run(args, stdin=file, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             env={"LC_ALL": "C"}, check=True, timeout=60).stdout
        pcm = pcm[:length * 32]
        if not pcm or len(pcm) % 2:
            raise ValueError
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", ""))
            wav.writeframes(pcm)
        return output.getvalue()


class Loopback(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # Never include request details in logs.


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.reply(404)

    def reply(self, code, kind="text/plain", chunks=(), policy=None):
        self.close_connection = True
        self.send_response_only(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(sum(map(len, chunks))))
        self.send_header("Content-Security-Policy", policy or self.server.review.policy)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Connection", "close")
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(chunk)

    def allowed(self, clip, route=""):
        expected = self.server.capability + ("clip" if clip else route)
        origin = self.headers.get_all("Origin", [])
        site = self.headers.get_all("Sec-Fetch-Site", [])
        return (self.client_address[0] == "127.0.0.1" and self.path == expected
                and self.headers.get_all("Host") == [self.server.host]
                and not self.headers.get_all("Transfer-Encoding")
                and (origin == ["http://" + self.server.host] or (not clip and not origin))
                and (not site or site == ["same-origin"] or (not clip and site == ["none"])))

    def do_GET(self):
        if self.server.review.overlaps and self.allowed(False, "overlaps"):
            page, policy = self.server.review.overlaps
            return self.reply(200, "text/html; charset=utf-8", page, policy)
        if self.server.review.annotation and self.allowed(False, "annotate"):
            page, policy = self.server.review.annotation
            return self.reply(200, "text/html; charset=utf-8", page, policy)
        if self.server.review.voices and self.allowed(False,"voices"):
            page,policy=self.server.review.voices
            return self.reply(200,"text/html; charset=utf-8",page,policy)
        if not self.allowed(False):
            return self.reply(404)
        self.reply(200, "text/html; charset=utf-8", self.server.review.page)

    def do_POST(self):
        if not self.allowed(True) or self.headers.get_all("Content-Type") != ["application/json"]:
            return self.reply(404)
        try:
            length, = self.headers.get_all("Content-Length", [])
            if not length.isdecimal() or not 0 < int(length) <= 128:
                raise ValueError
            body = self.rfile.read(int(length))
            if len(body) != int(length):
                raise ValueError
            wav = self.server.audio.render(*self.server.review.select(body))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            return self.reply(404)
        self.reply(200, "audio/wav", [wav])


def launch(url):
    try:
        if webbrowser.open(url):
            return
    except (webbrowser.Error, OSError):
        pass
    print(url, flush=True)


def serve(snapshot, manifest, folder, open_browser=False, voice_checks=None, start_voices=False,
          annotation_plan=None, start_annotation=False, overlap_checks=None, start_overlaps=False):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError
    if start_voices and not voice_checks:
        raise ValueError
    if start_annotation and (not annotation_plan or start_voices):
        raise ValueError
    if start_overlaps and (not overlap_checks or start_voices or start_annotation):
        raise ValueError
    review = Review(snapshot, manifest, voice_checks, annotation_plan, overlap_checks)
    route = "overlaps" if start_overlaps else "voices" if start_voices else "annotate" if start_annotation else ""
    directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with Loopback(("127.0.0.1", 0), Handler) as server:
            server.review = review
            server.audio = Audio(directory, ffmpeg)
            server.host = f"127.0.0.1:{server.server_address[1]}"
            server.capability = "/" + secrets.token_urlsafe(32) + "/"
            url = "http://" + server.host + server.capability + route
            if open_browser:
                threading.Thread(target=launch, args=(url,), daemon=True).start()
            else:
                print(url, flush=True)
            server.serve_forever()
    finally:
        os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("audio_directory", type=Path)
    parser.add_argument("--open-browser", action="store_true",
                        help="Open once in the default browser. Print the private URL only if launch fails.")
    parser.add_argument("--voice-checks",type=Path,help="Enable /voices with matching review JSONL or JSONL.gz.")
    parser.add_argument("--start-voices",action="store_true",help="Start on the attached voice map.")
    parser.add_argument("--annotation-plan", type=Path, help="Enable /annotate with a matching listening plan.")
    parser.add_argument("--start-annotation", action="store_true", help="Start on the blind listening workbook.")
    parser.add_argument("--overlap-checks", type=Path, help="Enable /overlaps with experimental channel drafts.")
    parser.add_argument("--start-overlaps", action="store_true", help="Start on the overlap review page.")
    args = parser.parse_args()
    try:
        serve(args.snapshot, args.manifest, args.audio_directory, args.open_browser, args.voice_checks, args.start_voices,
              args.annotation_plan, args.start_annotation, args.overlap_checks, args.start_overlaps)
    except KeyboardInterrupt:
        return 0
    except (OSError, EOFError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        print("Cannot start review. Check ffmpeg, the snapshot, manifest and audio directory.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
