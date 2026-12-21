"""Feed a synthetic phrase pair or numbered chirps to one isolated CI audio monitor."""
from array import array
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def require(value):
    if not value:
        raise RuntimeError("Expected an isolated synthetic microphone runner")


def chirps():
    """A 60 ms sweep, eight FSK bits, one parity bit and 80 ms of quiet per half second."""
    rate = 24000
    def pulse(number):
        sound = array("h")
        def tone(ms, low, high):
            count = rate * ms // 1000
            for i in range(count):
                cycles = (low + (high-low) * i / (2 * count)) * i / rate
                sound.append(round(12000 * math.sin(math.tau * cycles)))
        tone(60,2000,4000)
        word = number | ((number.bit_count() % 2) << 8)
        for bit in range(9):
            hz = 1700 if word & (1 << bit) else 800
            tone(40,hz,hz)
        if sys.byteorder != "little":
            sound.byteswap()
        return sound.tobytes() + bytes(80*48)
    yield bytes(24000)
    for index in range(1,233):
        data = pulse(index)
        require(len(data) == 24000)
        yield data
    yield bytes(7*24000)


def main():
    env = os.environ
    require(env["GITHUB_ACTIONS"] == "true" and env["RUNNER_ENVIRONMENT"] == "github-hosted")
    kind = env["MIC_SOURCE_KIND"]
    require(kind in ("synthetic-english", "synthetic-chirp"))
    require(not any(Path(name).exists() for name in ("/dev/snd", "/dev/audio", "/dev/dsp")))
    require(env["PULSE_SERVER"] == "unix:" + env["RUNNER_TEMP"] + "/atlas-audio/native")
    require(env["PULSE_SOURCE"] == "atlas_tone.monitor")
    require(subprocess.check_output(["pactl", "get-default-source"]).strip() == b"atlas_tone.monitor")
    sources = subprocess.check_output(["pactl", "list", "short", "sources"]).splitlines()
    require({row.split()[1] for row in sources} == {b"atlas_silent.monitor", b"atlas_tone.monitor"})
    require(subprocess.check_output(["adb", "get-serialno"]).startswith(b"emulator-"))
    require(subprocess.check_output(["adb", "shell", "getprop", "ro.kernel.qemu"]).strip() == b"1")
    seconds = int(env["DURATION"])
    if kind == "synthetic-chirp":
        require(seconds == 120)
        blocks = chirps()
    else:
        require(seconds in (180, 900, 3600, 10800))
        clip = Path("android/app/src/debug/assets/pace.pcm").read_bytes()
        require(48000 < len(clip) < 480000 and len(clip) % 2 == 0)
        payload = clip + bytes(30 * 48000 - len(clip))
        blocks = (payload for _ in range(seconds // 30))

    # The instrumentation publishes this empty request only once AudioRecord is running.
    # A line-oriented log reader could miss the event if one of the pipes buffers status lines.
    deadline = time.monotonic() + (120 if kind == "synthetic-chirp" else 1500)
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
        for block in blocks:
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
