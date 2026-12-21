"""Round trip synthetic Android-like segmented ADTS, pause, checkpoint and replay."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
from subprocess import run
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from .smoke import SCRIPT, synthesize


def adts(pcm, aac):
    if aac.exists():
        raise FileExistsError("Refusing to reuse a previous AAC test output")
    # The Linux diarizer may require its bundled shared objects. System FFmpeg
    # must load its own codec libraries, even when called from that process.
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    completed = run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-i", str(pcm),
                     "-ar", "24000", "-ac", "1", "-b:a", "48k",
                     "-c:a", "aac", "-f", "adts", str(aac)], env=env, stderr=-1)
    if completed.returncode or completed.stderr.strip() or not aac.is_file():
        message = completed.stderr.decode("utf-8", errors="replace")
        for path in (pcm, aac):
            message = message.replace(str(path), "<fixture>")
        message = re.sub(r"/[^\s]+", "<path>", message)
        message = " ".join(re.sub(r"[^ -~]+", " ", message).split())
        raise RuntimeError(f"AAC fixture encoder failed ({completed.returncode}) {message[:512]}")
    data = aac.read_bytes()
    frames = pos = 0
    while pos < len(data):
        header = data[pos:pos+7]
        assert len(header) == 7 and header[0] == 255 and header[1] & 240 == 240
        size = (header[3] & 3) * 2048 + header[4] * 8 + (header[5] >> 5)
        assert size >= 8
        frames += 1
        pos += size
    assert pos == len(data)
    return data, frames


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", required=True, action="store_true")
    p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "archive.zip"
        state = root / "test.state"
        timeline = dict(schema="chronicle.timeline.v1", sampleRate=24000, samplesPerFrame=1024,
                        audio="recording.aac", sessionId="example", segments=[])
        audio = bytearray()
        frames = media = 0
        for i in range(2):
            wav = root / f"{i}.wav"
            synthesize(wav, SCRIPT if i == 0 else SCRIPT[::-1])
            data, count = adts(wav, root / f"{i}.aac")
            end = (frames + count) * 1024 * 1000 // 24000
            timeline["segments"].append(dict(startFrame=frames, frames=count, offsetMs=media,
                                              durationMs=end - media, startedAt=100000 + i * 90000,
                                              byteOffset=len(audio), bytes=len(data)))
            frames += count
            media = end
            audio.extend(data)
        timeline.update(durationMs=media, bytes=len(audio))
        with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=0) as archive:
            archive.writestr("recording.aac", audio)
            archive.writestr("timeline.json", json.dumps(timeline))
        cmd = [sys.executable, "-m", "speech", "transcribe", str(path), "--cache", str(root / "models"),
               "--model", "tiny", "--language", "en", "--language-mode", "split", "--beam", "1",
               "--state", str(state), "--short-voice-guard"]
        turns = root / "turns.jsonl"
        output = run(cmd + ["--turns", str(turns), "--allow-download"],
                     check=True, stdout=-1, text=True)
        rows = [json.loads(line) for line in output.stdout.splitlines()]
        parts = [json.loads(line) for line in turns.read_text().splitlines()]
        cut = timeline["segments"][1]["offsetMs"]
        assert rows and parts and any(r["start_ms"] >= cut for r in rows)
        assert any(r["start_ms"] < cut for r in rows)
        for row in rows + parts:
            assert row["session"] == "example"
            assert not (row["start_ms"] < cut < row["end_ms"])
            for item in [row] + row.get("words", []):
                expected = 100000 if item["start_ms"] < cut else 190000 - cut
                assert item["wall_start_ms"] - item["start_ms"] == expected
        assert state.stat().st_mode & 0o077 == 0
        assert not run(cmd, check=True, stdout=-1).stdout
        assert run(cmd[:-1], stdout=-1, stderr=-1).returncode != 0
        # Separate fresh caches prove the disabled branch never fetches a model.
        for mode in ("asr-only", "diarization-only"):
            cache = root / mode
            command = [sys.executable, "-m", "speech", "transcribe", str(path),
                       "--mode", mode, "--model", "tiny", "--cache", str(cache),
                       "--beam", "1", "--allow-download"]
            if mode == "asr-only":
                command.extend(["--route", "en=tiny", "--language-mode", "rapid"])
            else:
                command.extend(["--short-voice-guard", "--speaker-model", "wespeaker+campplus"])
            records = [json.loads(line) for line in run(command, check=True, text=True,
                                                       stdout=-1).stdout.splitlines()]
            assert records
            if mode == "asr-only":
                assert all(r["speaker"] == "unknown" and r["words"] for r in records)
                assert all(r["routing"]["detector"] == "tiny" for r in records)
                assert not list(cache.glob("*.onnx"))
            else:
                assert all("text" not in r and "words" not in r for r in records)
                assert all(r["speaker_model"] == "wespeaker+campplus" for r in records)
                assert not list(cache.glob("whisper-*"))
            print(f"{mode}_rows: {len(records)}")
        print(f"archive_rows: {len(rows)}")
        print(f"archive_turns: {len(parts)}")
        print("replayed_duplicate_rows: 0")
        print("media_wall_disagreements: 0")


if __name__ == "__main__":
    main()
