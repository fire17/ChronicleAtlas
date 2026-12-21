#!/usr/bin/env bash
# Cross-compile the fixed CPU dependency closure on an ephemeral Actions runner.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-false}" == true && -n "${RUNNER_TEMP:-}" ]]
case "${1:-}" in arm64-v8a|x86_64) abi="$1";; *) echo 'Specify arm64-v8a or x86_64' >&2; exit 2;; esac
script_dir="$(cd "$(dirname "$0")" && pwd)"
root="$RUNNER_TEMP/chronicle-native-$abi"
mkdir "$root"
source_dir="$root/nemo"
llama="$source_dir/llama.cpp"
nemo_ref=abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8
llama_ref=bd4f514db14d87fded667787a7a963bfbaa98e89
ndk="$ANDROID_HOME/ndk/29.0.14206865"
test -x "$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf"
fetch_repo() {
  local slug="$1" location="$2" revision="$3"
  git init --quiet "$location"
  git -C "$location" fetch --quiet --depth=1 --no-tags "https://github.com/$slug.git" "$revision"
  test "$(git -C "$location" rev-parse FETCH_HEAD)" = "$revision"
  git -C "$location" checkout --quiet --detach FETCH_HEAD
  git -C "$location" fsck --no-dangling
}
fetch_repo NVIDIA/NeMo-Speech.cpp "$source_dir" "$nemo_ref"
test "$(git -C "$source_dir" rev-parse HEAD:llama.cpp)" = "$llama_ref"
fetch_repo ggml-org/llama.cpp "$llama" "$llama_ref"
while IFS= read -r patch || test -n "$patch"; do
  [[ -z "$patch" || "$patch" == '#'* ]] && continue
  [[ "$patch" =~ ^[A-Za-z0-9._-]+\.patch$ ]]
  git -C "$llama" apply --whitespace=nowarn "$source_dir/patches/$patch"
done < "$source_dir/patches/series"
echo "Pinned NeMo-Speech.cpp $nemo_ref and llama.cpp $llama_ref with upstream patch series"
# Upstream logs a 64-bit tensor count with a 32-bit printf conversion. Keep the
# correction in the ephemeral checkout and fail if the pinned source changes.
python3 - "$source_dir/src/runtime/ggml/loader.cpp" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
body = path.read_text()
old = r'"GGUF has %d tensors\n", n_tensors'
new = r'"GGUF has %lld tensors\n", static_cast<long long>(n_tensors)'
assert body.count(old) == 1
path.write_text("// Modified by ChronicleAtlas for 64-bit tensor count logging.\n" + body.replace(old, new))
PY
cmake -S "$script_dir" -B "$root/build" -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
  -DCMAKE_BUILD_TYPE=Release -DANDROID_ABI="$abi" -DANDROID_PLATFORM=android-26 \
  -DANDROID_STL=c++_static -DNEMO_SOURCE="$source_dir"
cmake --build "$root/build" --target chronicle_nemo --parallel 4
toolchain="$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin"
lib="$root/libchronicle_nemo.so"
"$toolchain/llvm-strip" --strip-unneeded -o "$lib" "$root/build/libchronicle_nemo.so"
"$toolchain/llvm-readelf" -d "$lib" | grep NEEDED
"$toolchain/llvm-readelf" --dyn-syms "$lib" | grep Java_org_chronicleatlas
"$toolchain/llvm-readelf" --program-headers "$lib" | grep LOAD
python3 - "$lib" "$abi" <<'PY'
from pathlib import Path
import struct, sys
path = Path(sys.argv[1])
data = path.read_bytes()
assert data[:6] == b"\x7fELF\x02\x01"
assert struct.unpack_from("<H", data, 18)[0] == {"arm64-v8a": 183, "x86_64": 62}[sys.argv[2]]
offset, = struct.unpack_from("<Q", data, 32)
size, count = struct.unpack_from("<HH", data, 54)
loads = [offset+i*size for i in range(count) if struct.unpack_from("<I", data, offset+i*size)[0] == 1]
assert loads and all(struct.unpack_from("<Q", data, i+48)[0] >= 16384 for i in loads)
print(f"Validated {sys.argv[2]} ELF, {len(data)} bytes, 16 KiB load segment alignment")
PY
