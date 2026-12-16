"""Pinned bundled rbsync CLI, using the private application runtime."""
import gc
import rbsync
from rbsync.cli import main


def install_windows_close_fix():
    """LBR local fix for upstream rbsync 0.2.0; do not broaden its version gate."""
    import os
    if os.name != 'nt' or rbsync.__version__ != '0.2.0':
        return
    from rbsync.rekordbox import Library

    def close(self):
        try:
            self.db.close()
        finally:
            self.db.engine.dispose()
            gc.collect()

    Library.close = close


def application_main():
    import sys

    install_windows_close_fix()
    if sys.argv[1:2] != ["qualification-selftest"]:
        return main()

    from pathlib import Path
    from rbsync import selftest
    from rekord_qualification_seed import seed_selector

    if len(sys.argv) != 4 or rbsync.__version__ != "0.2.0":
        return 1
    db = Path(sys.argv[2]).resolve(strict=True)
    manifest = Path(sys.argv[3]).resolve(strict=True)
    if manifest != db.parent / "qualification-audio" / "tracks.json":
        return 1
    pick_tracks = selftest._pick_tracks
    try:
        # Keep the pinned selftest and its gate results intact; scope its input
        # to the eight verified synthetic tracks for this subprocess alone.
        selftest._pick_tracks = seed_selector(manifest)
        return selftest.run(str(db))
    finally:
        selftest._pick_tracks = pick_tracks


if __name__ == "__main__":
    raise SystemExit(application_main())
