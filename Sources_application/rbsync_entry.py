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


if __name__ == '__main__':
    install_windows_close_fix()
    raise SystemExit(main())
