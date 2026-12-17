"""PERFORMANCE 3.0 RC1 — reproducible benchmark on 20 000, 50 000 and 100 000 fictional tracks.

Nothing real is read or written: isolated profile in a temporary folder, fictional music
tree (placeholder files), synthetic Rekordbox-style master.db (Tests/benchmark_rekordsync.py).

Usage (one size, fresh process each time; the orchestrator does all sizes):
    python Tests/benchmark_rc1.py --tracks 50000 --output bench-50k.json
    python Tests/benchmark_rc1.py --all --output-dir Results/rc1-bench [--runs 2]

Measures for N tracks:
  * startup to first paint / complete home page / idle;
  * initial indexing, incremental indexing (unchanged; then 1 % modified + 0.5 % added + 0.5 % removed);
  * catalogue search (median / max, 4 queries x 5) and overview statistics;
  * table loading of N rows with UI heartbeat (largest UI freeze), then column sorts;
  * page switching; working-set memory at each stage and after release;
  * RekordSync (LBR RekordSync 6.0 — Adaptive Engine) analysis of a synchronised library and
    analysis + apply of a 5 % delta, through benchmark_rekordsync.py, in its own process.
"""
import argparse
import gc
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Sources_application"
SIZES = (20000, 50000, 100000)


def memory_mb():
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
    return {"working_set_mb": round(counters.WorkingSetSize / 2**20, 1), "peak_mb": round(counters.PeakWorkingSetSize / 2**20, 1)}


def machine():
    info = {"python": sys.version.split()[0], "platform": platform.platform(), "processor": platform.processor(),
            "cpus": os.cpu_count()}
    try:
        import psutil
        info["ram_gb"] = round(psutil.virtual_memory().total / 2**30, 1)
        info["cpu_load_percent_1s"] = psutil.cpu_percent(interval=1)
        info["ram_used_percent"] = psutil.virtual_memory().percent
    except Exception:
        pass
    return info


def timed(fn):
    start = time.perf_counter()
    value = fn()
    return value, round(time.perf_counter() - start, 3)


def one_size(tracks: int) -> dict:
    temp = tempfile.TemporaryDirectory(prefix="lbr-rc1-bench-")
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        os.environ[key] = temp.name
    os.environ["LBR_RS_HOME"] = str(Path(temp.name) / "rs-home")
    os.environ["LBR_RS_BACKUPS"] = str(Path(temp.name) / "rs-backups")
    sys.path[:0] = [str(SOURCE), str(SOURCE / "modules")]
    R = {"tracks": tracks, "machine_before": machine()}
    M = R.setdefault("memory", {})
    M["process_start"] = memory_mb()

    # ------------------------------------------------------------ library (catalogue)
    from library_services import Catalogue
    music = Path(temp.name) / "music"
    files = []
    for i in range(tracks):
        folder = music / f"Genre {i % 40}" / f"Album {i % 400}"
        if i < 400:
            folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{i:06d} Artiste {i % 300} - Titre {i}.mp3"
        path.write_bytes(b"ID3" + bytes(64))
        files.append(path)
    catalogue = Catalogue(Path(temp.name) / "catalogue.sqlite")
    _, R["index_initial_s"] = timed(lambda: catalogue.index([music]))
    _, R["index_incremental_unchanged_s"] = timed(lambda: catalogue.index([music]))
    step = 100
    for path in files[::step]:                                     # 1 % modified
        path.write_bytes(b"ID3" + bytes(96))
    for path in files[50::200]:                                    # 0.5 % removed
        path.unlink()
    for i in range(tracks // 200):                                 # 0.5 % added
        (music / "Genre 0" / "Album 0" / f"new {i:06d} Artiste - Nouveau {i}.mp3").write_bytes(b"ID3" + bytes(64))
    _, R["index_incremental_2pct_changes_s"] = timed(lambda: catalogue.index([music]))
    samples = []
    for _ in range(5):
        for query in ("titre 99", "artiste 12", "absent", "genre"):
            start = time.perf_counter()
            catalogue.search(query, page_size=500)
            samples.append((time.perf_counter() - start) * 1000)
    R["search_median_ms"] = round(statistics.median(samples), 2)
    R["search_max_ms"] = round(max(samples), 2)
    _, overview_s = timed(catalogue.overview)
    R["overview_ms"] = round(overview_s * 1000, 1)
    M["after_catalogue_index"] = memory_mb()

    # ------------------------------------------------------------ application
    import rekordbox_serato_v1_4 as se
    se.find_serato_roots = lambda: []
    import rekordsync_v5_0_6 as rb5
    rb5.rbsync_python = lambda: None
    import studio_dialogs
    studio_dialogs.StudioDialogs.show = lambda self, title, message, **k: (k.get("choices") or (("", None),))[-1][1]
    start = time.perf_counter()
    from LBR_DJ_Library_Manager_FINAL import LBRManager
    app = LBRManager()
    app.update()
    R["startup_to_first_paint_s"] = round(time.perf_counter() - start, 3)

    def settle(limit=60):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            app.update()
            if not app.hub.busy and app.hub.messages.empty() and not app.hub.deferred:
                return
            time.sleep(0.002)

    dash = app.dashboard
    while not dash._built:
        app.update()
        time.sleep(0.001)
    R["home_complete_s"] = round(time.perf_counter() - start, 3)
    settle()
    R["startup_to_idle_s"] = round(time.perf_counter() - start, 3)
    M["app_idle"] = memory_mb()
    for key in list(app.nav):
        app.show_page(key)
        app.update()
        settle()
    switches = []
    for key in list(app.nav):
        t = time.perf_counter()
        app.show_page(key)
        app.update()
        switches.append((time.perf_counter() - t) * 1000)
    R["page_switch_median_ms"] = round(statistics.median(switches), 1)
    R["page_switch_max_ms"] = round(max(switches), 1)
    M["all_pages_open"] = memory_mb()

    # ------------------------------------------------------------ table of N rows + sorts
    import lbr_design as D
    from tkinter import ttk
    app.show_page("Accueil")
    host = ttk.Frame(app.content)
    host.place(x=0, y=0, relwidth=1, relheight=1)
    table = D.DataTable(host, [("a", "Artiste", 160), ("t", "Titre", 220), ("g", "Genre", 100), ("b", "BPM", 60),
                               ("s", "Taille", 80)], height=10)
    rows = [{"a": f"Artiste {i % 300}", "t": f"Titre {i}", "g": f"Genre {i % 40}", "b": 80 + i % 90,
             "s": D.human_size(1000 + (i * 7919) % 9_000_000), "_sort_s": 1000 + (i * 7919) % 9_000_000}
            for i in range(tracks)]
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
    R["table_load_s"] = round(done[0] - t, 3)
    R["table_load_max_ui_gap_ms"] = round(max(gaps), 1) if gaps else None
    R["table_rows"] = len(table.tree.get_children())
    M["table_loaded"] = memory_mb()
    sorts, sort_gaps = {}, {}
    for column in ("b", "t", "s"):
        t = time.perf_counter()
        last, worst = t, 0.0
        table.sort(column)
        app.update()
        while table._job:                       # sorted rows are re-inserted in chunks
            now = time.perf_counter()
            worst, last = max(worst, now - last), now
            app.update()
            time.sleep(0.001)
        worst = max(worst, time.perf_counter() - last)
        sorts[column] = round(time.perf_counter() - t, 3)
        sort_gaps[column] = round(worst * 1000, 1)
    R["table_sort_s"] = {"bpm_numeric": sorts["b"], "title_text": sorts["t"], "size_formatted": sorts["s"]}
    R["table_sort_max_ui_gap_ms"] = {"bpm_numeric": sort_gaps["b"], "title_text": sort_gaps["t"],
                                     "size_formatted": sort_gaps["s"]}
    host.destroy()
    del rows, table
    gc.collect()
    settle()
    M["table_released"] = memory_mb()
    app.hub.shutdown()
    app.destroy()
    gc.collect()
    M["app_closed"] = memory_mb()

    # ------------------------------------------------------------ RekordSync (own process)
    out = Path(temp.name) / "rekordsync.json"
    playlists = max(40, tracks // 125)
    cmd = [sys.executable, str(ROOT / "Tests" / "benchmark_rekordsync.py"), "--tracks", str(tracks),
           "--playlists", str(playlists), "--out", str(out), "--skip-rebuild"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
    if proc.returncode == 0 and out.is_file():
        data = json.loads(out.read_text(encoding="utf-8"))
        R["rekordsync"] = {k: data[k] for k in ("playlists", "db_mb", "engine6_noop_analyse_s", "engine6_delta_analyse_s",
                                                 "engine6_delta_apply_s", "engine6_delta_imports", "engine") if k in data}
    else:
        R["rekordsync"] = {"error": (proc.stderr or proc.stdout)[-1500:]}
    R["machine_after"] = machine()
    temp.cleanup()
    return R


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tracks", type=int)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.all:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        report = {"protocol": "PERFORMANCE 3.0 RC1, données fictives, un processus neuf par mesure",
                  "date": time.strftime("%Y-%m-%dT%H:%M:%S"), "runs": []}
        for run in range(args.runs):
            for size in SIZES:
                target = args.output_dir / f"bench-{size // 1000}k-run{run + 1}.json"
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
                proc = subprocess.run([sys.executable, __file__, "--tracks", str(size), "--output", str(target)],
                                      env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=7200)
                entry = json.loads(target.read_text(encoding="utf-8")) if proc.returncode == 0 and target.is_file() \
                    else {"tracks": size, "error": (proc.stderr or proc.stdout)[-2000:]}
                entry["run"] = run + 1
                report["runs"].append(entry)
                print(f"{size} pistes, essai {run + 1} : {'OK' if 'error' not in entry else 'ÉCHEC'}", flush=True)
        (args.output_dir / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    result = one_size(args.tracks)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
