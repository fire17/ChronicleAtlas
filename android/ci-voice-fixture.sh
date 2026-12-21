#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
sudo apt-get -o Acquire::Retries=3 update -qq
sudo apt-get -o Acquire::Retries=3 install -y -qq espeak-ng ffmpeg
espeak-ng -v en-us+m3 -s 140 -w "$RUNNER_TEMP/a.wav" 'We should meet in the park on Saturday morning.'
espeak-ng -v en-gb+f3 -s 140 -w "$RUNNER_TEMP/b.wav" 'I will bring some water for everyone.'
for clip in a b; do
  ffmpeg -v error -i "$RUNNER_TEMP/$clip.wav" -ar 24000 -ac 1 -f s16le "$RUNNER_TEMP/$clip.pcm"
done
python3 - <<'PY'
import os
from pathlib import Path
source = Path(os.environ["RUNNER_TEMP"])
target = Path("android/app/src/debug/assets")
target.mkdir(parents=True, exist_ok=True)
first = (source / "a.pcm").read_bytes()
second = (source / "b.pcm").read_bytes()
split = len(first) // 2 + 24_000
audio = first + bytes(48_000) + second
assert len(audio) // 2 + 6000 < 234 * 1024
print("Synthetic clip sample counts", len(first) // 2, len(second) // 2)
(target / "pace.pcm").write_bytes(audio)
(target / "pace.split").write_text(str(split))
PY
