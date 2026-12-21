#!/usr/bin/env bash
# Pinned native inference in the ephemeral Actions runner only.
set -euo pipefail
: "${RUNNER_TEMP:?GitHub Actions RUNNER_TEMP is required}"
if [[ "${GITHUB_ACTIONS:-false}" != "true" ]]; then
  echo "This installer is only for GitHub-hosted benchmark jobs." >&2
  exit 1
fi
dir="$(mktemp -d "$RUNNER_TEMP/atlas-nemo.XXXXXX")"
trap 'rm -rf "$dir"' EXIT
name="nemo-speech-0.3.1-linux-x86_64-cpu.tar.gz"
curl --proto '=https' --proto-redir '=https' --retry 3 --fail --silent --show-error --location \
  "https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v0.3.1/$name" -o "$dir/$name"
echo "3613e32436ed8a760b6faafdb70121c53fe2a39341df33182fd946685d712e68  $dir/$name" | sha256sum -c -
tar -xzf "$dir/$name" --no-same-owner -C "$dir"
cli="$(find "$dir" -type f -name 'nemo-speech' -print -quit)"
test -x "$cli"
python -m speech.nemotron_bench --cli "$cli" --cache "$dir/models" --allow-download
