"""Independent-reference short-turn experiment on the third speaker set."""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

from .adapter import Worker
from .reader_third import FILES
from .readers import sources
from .short_bench import evaluate


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--encoder", choices=("wespeaker", "campplus", "wespeaker+campplus"),
                   required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Simulated interruptions.")
    print(f"Encoder {args.encoder}, disjoint references throughout. Silence labels are estimated.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        worker = Worker(root, mode="diarization-only", speaker_model=args.encoder,
                        allow_download=args.allow_download)
        evaluate(worker, sources(root, files=FILES), args.encoder, independent=True)


if __name__ == "__main__":
    main()
