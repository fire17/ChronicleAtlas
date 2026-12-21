#!/usr/bin/env bash
# Aggregate diagnostics only. No process command lines, user identities or recordings.
set -euo pipefail
exec python3 -u - "$@" <<'PY'
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

if os.getenv("GITHUB_ACTIONS") != "true":
    sys.exit("Runner-only metrics")
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
signal.signal(signal.SIGINT, lambda *_: stop.set())
start = time.monotonic()
def read(path):
    try:
        return pathlib.Path(path).read_text()
    except OSError:
        return ""

def number(data, key):
    match = re.search(r"^" + re.escape(key) + r":?\s+(\d+)", data, re.M)
    return int(match[1]) if match else None

def shell(command):
    try:
        p = subprocess.run(["adb", "-e", "shell", command], text=True,
                           capture_output=True, check=False, timeout=6)
        return p.stdout if p.returncode == 0 else ""
    except (subprocess.TimeoutExpired, OSError):
        return ""

def collect(stage):
    host = read("/proc/meminfo")
    events = read("/sys/fs/cgroup/memory.events")
    qemu = []
    java = []
    for pid in pathlib.Path("/proc").glob("[0-9]*"):
        name = read(pid / "comm").strip()
        target = qemu if name.startswith("qemu-system") else java if name == "java" else None
        if target is not None:
            target.append(number(read(pid / "status"), "VmRSS") or 0)
    row = {
        "stage": stage, "elapsedS": round(time.monotonic() - start), "unixS": int(time.time()),
        "hostAvailableKiB": number(host, "MemAvailable"),
        "hostTotalKiB": number(host, "MemTotal"),
        "hostSwapFreeKiB": number(host, "SwapFree"),
        "hostDiskFreeKiB": shutil.disk_usage(".").free // 1024,
        "hostOomKills": number(read("/proc/vmstat"), "oom_kill"),
        "cgroupOomKills": number(events, "oom_kill"),
        "qemuRssKiB": sum(qemu), "qemuCount": len(qemu), "javaRssKiB": sum(java),
    }
    data = shell("cat /proc/meminfo; stat -f -c 'atlas-free %a %S' /data 2>/dev/null; "
                 "df -k /data; pidof org.chronicleatlas.app || true")
    blocks = re.search(r"^atlas-free\s+(\d+)\s+(\d+)\s*$", data, re.M)
    disk = re.search(r"^\S+\s+\d+\s+\d+\s+(\d+)\s+\d+%\s+/data(?:/[^\s]+)?\s*$", data, re.M)
    row.update(adbOnline=bool(data), guestTotalKiB=number(data, "MemTotal"),
               guestAvailableKiB=number(data, "MemAvailable"),
               guestDataFreeKiB=int(blocks[1]) * int(blocks[2]) // 1024 if blocks else
               int(disk[1]) if disk else None)
    if data and re.fullmatch(r"[\d ]+", data.strip().splitlines()[-1]):
        proc = shell("dumpsys meminfo org.chronicleatlas.app")
        pss = re.search(r"TOTAL PSS:\s*(\d+)", proc)
        rss = re.search(r"TOTAL RSS:\s*(\d+)", proc)
        row.update(appPssKiB=int(pss[1]) if pss else None, appRssKiB=int(rss[1]) if rss else None)
    if os.getenv("MIC_REVIEW") == "true":
        proc = shell("dumpsys meminfo org.chronicleatlas.app:acoustics")
        pss = re.search(r"TOTAL PSS:\s*(\d+)", proc)
        row["acousticPssKiB"] = int(pss[1]) if pss else None
    if os.getenv("MIC_CAPTIONS") == "true":
        proc = shell("dumpsys meminfo org.chronicleatlas.app:captions")
        pss = re.search(r"TOTAL PSS:\s*(\d+)", proc)
        row["captionProcessPssKiB"] = int(pss[1]) if pss else None
    print(json.dumps(row, separators=(",", ":")), flush=True)

collect("start")
if "--once" not in sys.argv:
    while not stop.wait(20):
        collect("interval")
    collect("exit")
PY
