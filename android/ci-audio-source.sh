#!/usr/bin/env bash
set -euo pipefail
# Use only a disposable GitHub-hosted VM without physical sound devices. No default PulseAudio
# script, hardware detection modules, TCP server, real samples or developer desktop audio.
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test ! -e /dev/snd && test ! -e /dev/dsp && test ! -e /dev/audio || exit 1
sudo apt-get -o Acquire::Retries=3 update -qq
sudo apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
    pulseaudio pulseaudio-utils libpulse-dev xvfb xauth x11-utils libxkbcommon-x11-0 \
    libxcb-xinerama0 libxcb-keysyms1 libxcb-image0 libxcb-shape0 libxcb-xinput0 \
    libxcb-randr0 libxcb-render-util0 libxcb-cursor0 libopengl0 libglu1-mesa libnss3 \
    libxcomposite1 libxcursor1 libxi6 libxrandr2 libxtst6
export PULSE_RUNTIME_PATH="$RUNNER_TEMP/atlas-audio"
mkdir -m 700 "$PULSE_RUNTIME_PATH"
# The emulator's headless binary may compile out PulseAudio. Run the full emulator on a
# private virtual screen, inaccessible over TCP, without changing the runner's normal display.
export DISPLAY=:89
export XAUTHORITY="$PULSE_RUNTIME_PATH/xauthority"
touch "$XAUTHORITY"
chmod 600 "$XAUTHORITY"
xauth add "$DISPLAY" MIT-MAGIC-COOKIE-1 "$(openssl rand -hex 16)"
Xvfb "$DISPLAY" -screen 0 1440x1080x24 -nolisten tcp -auth "$XAUTHORITY" \
    > "$PULSE_RUNTIME_PATH/xvfb.log" 2>&1 &
for attempt in {1..30}; do
  if xdpyinfo >/dev/null 2>&1; then break; fi
  sleep 0.25
done
xdpyinfo >/dev/null
export PULSE_STATE_PATH="$PULSE_RUNTIME_PATH/state"
export PULSE_COOKIE="$PULSE_RUNTIME_PATH/cookie"
# PulseAudio 16's module-sine-source pushes fixed two-second blocks. The emulator needs
# ~10 ms chunks. Use a dynamic-latency null-sink monitor with an isolated generated source.
case "${MIC_SOURCE_KIND:-tone}" in
  tone) source_args=("--load=module-sine sink=atlas_tone rate=48000 frequency=997") ;;
  synthetic-english|synthetic-chirp) source_args=() ;;
  *) exit 1 ;;
esac
pulseaudio -n --daemonize=yes --exit-idle-time=-1 --fail=yes \
    --load="module-native-protocol-unix socket=$PULSE_RUNTIME_PATH/native" \
    --load="module-null-sink sink_name=atlas_silent rate=48000" \
    --load="module-null-sink sink_name=atlas_tone rate=48000 channels=1 norewinds=yes" \
    "${source_args[@]}"
export PULSE_SERVER="unix:$PULSE_RUNTIME_PATH/native"
pactl set-default-sink atlas_silent
pactl set-default-source atlas_tone.monitor
test "$(pactl get-default-source)" = atlas_tone.monitor
pactl list short sources | awk '$2 != "atlas_silent.monitor" && $2 != "atlas_tone.monitor" {exit 1}'
{
  echo "DISPLAY=$DISPLAY"
  echo "XAUTHORITY=$XAUTHORITY"
  echo "PULSE_RUNTIME_PATH=$PULSE_RUNTIME_PATH"
  echo "PULSE_COOKIE=$PULSE_COOKIE"
  echo "PULSE_SERVER=$PULSE_SERVER"
  echo 'PULSE_SOURCE=atlas_tone.monitor'
  echo 'PULSE_SINK=atlas_silent'
  echo 'QEMU_AUDIO_DRV=pa'
  echo "QEMU_PA_SERVER=$PULSE_SERVER"
  echo 'QEMU_PA_SOURCE=atlas_tone.monitor'
  echo 'QEMU_PA_SINK=atlas_silent'
} >> "$GITHUB_ENV"
