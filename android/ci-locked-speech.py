"""Feed a fixed synthetic phrase pair to one isolated PulseAudio monitor in hosted CI."""
import os
from pathlib import Path
import signal
import subprocess
import time


def require(value):
    if not value:
        raise RuntimeError("Expected an isolated synthetic microphone runner")


def main():
    env = os.environ
    require(env["GITHUB_ACTIONS"] == "true" and env["RUNNER_ENVIRONMENT"] == "github-hosted")
    require(env["MIC_SOURCE_KIND"] == "synthetic-english")
    require(not any(Path(name).exists() for name in ("/dev/snd", "/dev/audio", "/dev/dsp")))
    require(env["PULSE_SERVER"] == "unix:" + env["RUNNER_TEMP"] + "/atlas-audio/native")
    require(env["PULSE_SOURCE"] == "atlas_tone.monitor")
    require(subprocess.check_output(["pactl", "get-default-source"]).strip() == b"atlas_tone.monitor")
    sources = subprocess.check_output(["pactl", "list", "short", "sources"]).splitlines()
    require({row.split()[1] for row in sources} == {b"atlas_silent.monitor", b"atlas_tone.monitor"})
    require(subprocess.check_output(["adb", "get-serialno"]).startswith(b"emulator-"))
    require(subprocess.check_output(["adb", "shell", "getprop", "ro.kernel.qemu"]).strip() == b"1")
    seconds = int(env["DURATION"])
    require(seconds in (180, 900, 3600, 10800))
    clip = Path("android/app/src/debug/assets/pace.pcm").read_bytes()
    require(48000 < len(clip) < 480000 and len(clip) % 2 == 0)
    block = clip + bytes(30 * 48000 - len(clip))

    # The instrumentation publishes this empty request only once AudioRecord is running.
    # A line-oriented log reader could miss the event if one of the pipes buffers status lines.
    deadline = time.monotonic() + 1500
    while time.monotonic() < deadline:
        ready = subprocess.run(["adb", "shell", "run-as", "org.chronicleatlas.app",
                                "ls", "cache/atlas-voice-request"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        if ready.returncode == 0:
            break
        time.sleep(0.2)
    else:
        raise RuntimeError("Timed out awaiting the recording-ready request")

    def interrupt(*_):
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, interrupt)
    # Play only on the named null sink. No app files are read back from the emulator.
    player = subprocess.Popen(["pacat", "--playback", "--device=atlas_tone", "--raw", "--rate=24000",
                               "--format=s16le", "--channels=1", "--latency-msec=100",
                               "--process-time-msec=20"], stdin=subprocess.PIPE)
    try:
        for _ in range(seconds // 30):
            player.stdin.write(block)
        player.stdin.close()
        require(player.wait(timeout=10) == 0)
    finally:
        if player.poll() is None:
            player.terminate()
            try:
                player.wait(timeout=3)
            except subprocess.TimeoutExpired:
                player.kill()
                player.wait()


if __name__ == "__main__":
    main()
