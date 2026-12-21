#!/usr/bin/env bash
set -euo pipefail
# Use only a disposable GitHub-hosted VM without physical sound devices. No default PulseAudio
# script, hardware detection modules, TCP server, real samples or developer desktop audio.
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test ! -e /dev/snd && test ! -e /dev/dsp && test ! -e /dev/audio || exit 1
sudo apt-get -o Acquire::Retries=3 update -qq
sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends pulseaudio pulseaudio-utils
export PULSE_RUNTIME_PATH="$RUNNER_TEMP/atlas-audio"
mkdir -m 700 "$PULSE_RUNTIME_PATH"
export PULSE_STATE_PATH="$PULSE_RUNTIME_PATH/state"
export PULSE_COOKIE="$PULSE_RUNTIME_PATH/cookie"
pulseaudio -n --daemonize=yes --exit-idle-time=-1 --fail=yes \
    --load="module-native-protocol-unix socket=$PULSE_RUNTIME_PATH/native" \
    --load="module-null-sink sink_name=atlas_silent rate=48000" \
    --load="module-sine-source source_name=atlas_tone rate=48000 frequency=997"
export PULSE_SERVER="unix:$PULSE_RUNTIME_PATH/native"
pactl set-default-sink atlas_silent
pactl set-default-source atlas_tone
test "$(pactl get-default-source)" = atlas_tone
pactl list short sources | awk '$2 != "atlas_silent.monitor" && $2 != "atlas_tone" {exit 1}'
{
  echo "PULSE_RUNTIME_PATH=$PULSE_RUNTIME_PATH"
  echo "PULSE_COOKIE=$PULSE_COOKIE"
  echo "PULSE_SERVER=$PULSE_SERVER"
  echo 'PULSE_SOURCE=atlas_tone'
  echo 'PULSE_SINK=atlas_silent'
  echo 'QEMU_AUDIO_DRV=pa'
  echo "QEMU_PA_SERVER=$PULSE_SERVER"
  echo 'QEMU_PA_SOURCE=atlas_tone'
  echo 'QEMU_PA_SINK=atlas_silent'
} >> "$GITHUB_ENV"
