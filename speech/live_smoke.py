"""Check live pipe delivery, including the provisional row before EOF, without ASR."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from subprocess import Popen, PIPE
import sys
import tempfile

from .models import prepare_speakers
from .readers import sources
from .smoke import report


def main():
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", action="store_true", required=True)
    args = parser.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Temporary local pipe.")
    with tempfile.TemporaryDirectory() as folder:
        cache = Path(folder)
        prepare_speakers(cache, args.allow_download, speaker_model="campplus")
        readers = sources(cache)
        pcm = np.concatenate([p[0][0] for p in readers[:2]])
        data = (np.clip(pcm[:80000], -1, 1)*32767).astype("<i2").tobytes()
        assert len(data) == 160000
        cmd = [sys.executable, "-m", "speech.live", "--cache", str(cache), "--session", "trial"]
        with Popen(cmd, stdin=PIPE, stdout=PIPE) as process:
            # No EOF here. A live implementation must emit before seeing the next block.
            process.stdin.write(data[:64000])
            process.stdin.flush()
            first = json.loads(process.stdout.readline())
            assert first["revision"] == 0 and not first["final"] and first["end_ms"] == 2000
            rest, _ = process.communicate(input=data[64000:], timeout=60)
            assert process.returncode == 0
            all_rows = [first]+[json.loads(line) for line in rest.splitlines()]
            final = [r for r in all_rows if r["final"]]
            assert len(final) == 3 and len(all_rows) == 6
            assert [r["samples"] for r in final] == [32000, 32000, 16000]
            assert all(r["revision"] == 1 and not r["verified"] for r in final)
            assert all("text" not in r and "profiles" not in r for r in all_rows)
            assert any(r["intervals"] for r in final)
            assert all(r["id"] == all_rows[2*i]["id"] for i, r in enumerate(final))
            report("live", dict(first_media_ms=first["end_ms"], before_eof=True,
                                revisions=len(all_rows), final_blocks=len(final),
                                samples=sum(r["samples"] for r in final)))


if __name__ == "__main__":
    main()
