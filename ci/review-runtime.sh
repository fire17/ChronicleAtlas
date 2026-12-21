#!/usr/bin/env bash
# Runtime and attribution material remain on the ephemeral Actions runner.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && -n "${RUNNER_TEMP:-}" && "$#" -ge 1 ]]
for abi in "$@"; do
    case "$abi" in arm64-v8a|x86_64) ;; *) exit 2;; esac
    bash speech/android-native/build.sh "$abi"
    bash speech/android-native/notices.sh "$abi"
    staged="$RUNNER_TEMP/chronicle-native-$abi"
    (cd "$staged/notices" && sha256sum -c SHA256SUMS)
    mkdir -p "android/app/src/main/jniLibs/$abi"
    cp "$staged/libchronicle_nemo.so" "android/app/src/main/jniLibs/$abi/"
    notices="android/app/src/main/assets/acoustic-licenses"
    if [[ -d "$notices" ]]; then
        diff -ru "$notices" "$staged/notices"
    else
        cp -R "$staged/notices" "$notices"
    fi
done
