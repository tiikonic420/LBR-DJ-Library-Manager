"""Beta 1 vs Beta 2 comparison on synthetic data (no real music, isolated profile).

Run once per source tree, same machine, same arguments:
    python Tests/benchmark_beta2.py --source <repo>/Sources_application --label beta2 --output out.json
Measures common to both versions: re-index of an unchanged library, catalogue search,
application start-up to first idle, page switching. Beta 2 only: 50 000-row table load
with UI heartbeat (DataTable), library overview statistics.
"""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True, type=Path)
parser.add_argument("--label", required=True)
parser.add_argument("--output", required=True, type=Path)
parser.add_argument("--files", type=int, default=20000)
args = parser.parse_args()
temp = tempfile.TemporaryDirectory(prefix="lbr-bench-")
for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
    os.environ[key] = temp.name
sys.path[:0] = [str(args.source), str(args.source / "modules")]
report = {"label": args.label, "python": sys.version.split()[0], "files": args.files, "results": {}}
R = report["results"]


def memory_mb():
    """Working set and peak working set of this process, in MB (Windows; None elsewhere)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None
    return {"working_set_mb": round(counters.WorkingSetSize / 2**20, 1),
            "peak_mb": round(counters.PeakWorkingSetSize / 2**20, 1)}


MEMORY = R.setdefault("memory", {})
MEMORY["process_start"] = memory_mb()

# ------------------------------------------------------------- catalogue
from library_services import Catalogue
music = Path(temp.name) / "music"
for i in range(args.files):
    folder = music / f"Genre {i % 40}" / f"Album {i % 400}"
    if i % 400 < 40 and i < 400 * 40:
        folder.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{i:06d} Artiste {i % 300} - Titre {i}.mp3").write_bytes(b"ID3" + bytes(64))
catalogue = Catalogue(Path(temp.name) / "catalogue.sqlite")
start = time.perf_counter()
catalogue.index([music])
R["index_first_s"] = round(time.perf_counter() - start, 3)
start = time.perf_counter()
catalogue.index([music])
R["reindex_unchanged_s"] = round(time.perf_counter() - start, 3)
samples = []
for _ in range(5):
    for query in ("titre 99", "artiste 12", "absent", "genre"):
        start = time.perf_counter()
        catalogue.search(query, page_size=500)
        samples.append((time.perf_counter() - start) * 1000)
R["search_median_ms"] = round(statistics.median(samples), 2)
R["search_max_ms"] = round(max(samples), 2)
if hasattr(catalogue, "overview"):
    start = time.perf_counter()
    catalogue.overview()
    R["overview_ms"] = round((time.perf_counter() - start) * 1000, 1)
MEMORY["after_catalogue_index"] = memory_mb()

# ------------------------------------------------------------- GUI
import rekordbox_serato_v1_4 as se
se.find_serato_roots = lambda: []
try:
    import rekordsync_v5_0_6 as rb
    rb.rbsync_python = lambda: None
except Exception:
    pass
start = time.perf_counter()
from LBR_DJ_Library_Manager_FINAL import LBRManager
app = LBRManager()
app.update()
R["startup_to_first_paint_s"] = round(time.perf_counter() - start, 3)


def settle(limit=30):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        app.update()
        if not app.hub.busy and app.hub.messages.empty() and not app.hub.deferred:
            return
        time.sleep(0.002)


dash = getattr(app, "dashboard", None)
while dash is not None and getattr(dash, "_built", True) is False:
    app.update()
    time.sleep(0.001)
if dash is not None and getattr(dash, "first_paint", None):
    R["first_frame_s"] = round(dash.first_paint - start, 3)  # Beta 2: window on screen, banner and indicators
    R["home_complete_s"] = round(time.perf_counter() - start, 3)
settle()
R["startup_to_idle_s"] = round(time.perf_counter() - start, 3)
MEMORY["app_idle"] = memory_mb()
first, again = {}, {}
for key in list(app.nav):
    t = time.perf_counter()
    app.show_page(key)
    app.update()
    first[key] = round((time.perf_counter() - t) * 1000, 1)
    settle()
for key in list(app.nav):
    t = time.perf_counter()
    app.show_page(key)
    app.update()
    again[key] = round((time.perf_counter() - t) * 1000, 1)
R["page_first_open_ms"] = first
R["page_switch_ms"] = again
R["page_switch_median_ms"] = round(statistics.median(again.values()), 1)
R["page_switch_max_ms"] = max(again.values())
MEMORY["all_pages_open"] = memory_mb()
try:
    import lbr_design as D
    from tkinter import ttk
    app.show_page(list(app.nav)[0])
    host = ttk.Frame(app.content)
    table = D.DataTable(host, [("a", "Artiste", 160), ("t", "Titre", 220), ("g", "Genre", 100), ("b", "BPM", 60)], height=10)
    host.place(x=0, y=0, relwidth=1, relheight=1)
    rows = [{"a": f"Artiste {i % 300}", "t": f"Titre {i}", "g": f"Genre {i % 40}", "b": 80 + i % 90} for i in range(50000)]
    beats, done = [], []
    def tick():
        beats.append(time.perf_counter())
        if not done:
            app.after(10, tick)
    t = time.perf_counter()
    app.after(10, tick)
    table.load(rows, key=lambda r: r["t"], done=lambda: done.append(time.perf_counter()))
    while not done:
        app.update()
        time.sleep(0.001)
    gaps = [(b - a) * 1000 for a, b in zip(beats, beats[1:])]
    R["table_50k_load_s"] = round(done[0] - t, 3)
    R["table_50k_max_ui_gap_ms"] = round(max(gaps), 1) if gaps else None
    R["table_50k_rows"] = len(table.tree.get_children())
    MEMORY["table_50k_loaded"] = memory_mb()
    host.destroy()
    del rows, table
    import gc
    gc.collect()
    settle()
    MEMORY["table_50k_released"] = memory_mb()
except ImportError:
    R["table_50k_load_s"] = "absent de cette version"
app.hub.shutdown()
app.destroy()
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
