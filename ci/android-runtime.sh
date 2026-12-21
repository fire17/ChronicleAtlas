#!/usr/bin/env bash
set -euo pipefail
mkdir -p android/app/libs
runtime=android/app/libs/sherpa.aar
curl --proto '=https' --proto-redir '=https' -fLsS --retry 4 https://github.com/k2-fsa/sherpa-onnx/releases/download/v2.0.4/sherpa-onnx-2.0.4.aar -o "$runtime"
echo "1a0408dd0b315e20c2f7a340476c56e5581e923f44e0dc38e9f7750640905efc  $runtime" | sha256sum -c -
