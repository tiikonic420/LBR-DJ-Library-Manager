"""Single source of truth for product, module and engine identity, versions and status.

PERFORMANCE 3.0.1 (3.0 FINAL edition, home page fix). Every visible name, version and
validation state shown by the home page (« État des modules »), the settings (« À propos »), RekordSync, the
diagnostic report and the documentation comes from here.

Honesty rules:
* nothing here claims a validation that did not happen. Statuses that depend on the
  build (automated qualification) are read from the package's VERSIONS.json, written
  by Build/build_portable.ps1 only after every qualification suite passed;
* PERFORMANCE 3.0 FINAL (product version 3.0.0) follows the Product Owner's validation of
  the RC2 on the Product Owner's test environment, and was itself validated by the Product
  Owner. 3.0.1 only fixes the home page layout (cut « État des modules » card). A module
  is shown « FINAL » only when the package records that the build passed the complete qualification; from the sources it never is;
* a validation obtained on one environment is never presented as a universal guarantee;
* third-party components (rbsync, pyrekordbox, SQLAlchemy, SQLCipher) are credited
  as such and never presented as developed by LBR.
"""
import json
from pathlib import Path

from release_info import VERSION

PRODUCT = "LBR DJ Library Manager"
RELEASE = VERSION                                  # « PERFORMANCE 3.0.1 »
PRODUCT_VERSION = "3.0.1"
RELEASE_STAGE = "FINAL"                            # RC2 validated by the Product Owner
RELEASE_NOTE = ("Version finale : validée par le Product Owner sur son environnement de test (3.0.0) ; "
                "la 3.0.1 corrige uniquement l'affichage de l'accueil. "
                "Cette validation n'est pas une garantie de compatibilité avec toutes les configurations.")
LAUNCHER_VERSION = "3.0.1.7"

REKORDSYNC_NAME = "LBR RekordSync"
REKORDSYNC_VERSION = "6.0"
REKORDSYNC_ENGINE = "Adaptive Engine"
REKORDSYNC_FULL = f"{REKORDSYNC_NAME} {REKORDSYNC_VERSION} — {REKORDSYNC_ENGINE}"   # official name
REKORDSYNC_BADGE = "LBR Adaptive Engine"           # discreet mention in the module header

THIRD_PARTY = [
    ("rbsync", "0.2.0", "bibliothèque tierce (MIT, Yasi Saps) intégrée telle quelle"),
    ("pyrekordbox", "0.4.4", "bibliothèque tierce (MIT) d'accès à la base Rekordbox"),
    ("SQLAlchemy", "2.0.44", "bibliothèque tierce (MIT)"),
    ("SQLCipher (sqlcipher3-wheels)", "0.5.7", "bibliothèque tierce de chiffrement SQLite"),
]

APP_ROOT = Path(__file__).resolve().parent


def package_record(root=None):
    """VERSIONS.json of the portable package (absent when running from the sources)."""
    base = Path(root) if root else APP_ROOT.parents[1]     # <portable>/_internal/app -> <portable>
    try:
        data = json.loads((base / "VERSIONS.json").read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def rekordsync_qualified(record=None):
    """True only when the build recorded a confirmed final qualification of the engine."""
    record = package_record() if record is None else record
    return bool(record) and record.get("tests") == "passed" and record.get("rekordsync_qualification") == "confirmed"


def modules(record=None):
    """Ordered module rows: name, version, engine, development state, validation, issues."""
    record = package_record() if record is None else record
    final = rekordsync_qualified(record)
    status = "FINAL" if final else "Qualification finale en attente"
    kind = "ok" if final else "warn"
    confirmed = "Validé par le Product Owner (RC1, confirmé avec la RC2)"
    return [
        dict(key="RekordSync", name=REKORDSYNC_NAME, version=REKORDSYNC_VERSION, engine=REKORDSYNC_ENGINE,
             status=status, status_kind=kind,
             validation="Validé par le Product Owner",
             compatibility="Aucun problème connu · Rekordbox 7.3.0 installé lisant une bibliothèque déclarée 7.2.19 : "
                           "information, pas une incompatibilité"),
        dict(key="TagStudio", name="Tag Studio", version="1.6", engine="Intégré",
             status=status, status_kind=kind,
             validation=confirmed, compatibility="Aucun problème connu"),
        dict(key="MusicGenre", name="MusicGenre", version="V2", engine="Intégré",
             status=status, status_kind=kind,
             validation=confirmed, compatibility="Aucun problème connu"),
        dict(key="Serato", name="Rekordbox → Serato", version="1.4", engine="Intégré",
             status=status, status_kind=kind,
             validation="Validé par le Product Owner dans Serato DJ Pro (RC2) : crates et Hot Cues transférés",
             compatibility="WAV : marqueurs non transférés · Beatgrids non transférés (non implémenté) · "
                           "validé sur l'environnement de test du Product Owner"),
        dict(key="Bibliotheque", name="Bibliothèque intelligente", version="3.0", engine="Intégré",
             status=status, status_kind=kind, validation=confirmed,
             compatibility="Aucun problème connu"),
        dict(key="Sauvegardes", name="Sauvegardes et récupération", version="3.0", engine="Intégré",
             status=status, status_kind=kind,
             validation="Validé par le Product Owner : restauration et suppression manuelle (RC1, confirmé avec la RC2)",
             compatibility="Aucun problème connu"),
        dict(key="Historique", name="Historique des tâches", version="3.0", engine="Intégré",
             status=status, status_kind=kind,
             validation="Validé par le Product Owner (validation globale de la RC2)",
             compatibility="Aucun problème connu"),
    ]


def software():
    record = package_record()
    return dict(name=PRODUCT, release=RELEASE, product_version=PRODUCT_VERSION, stage=RELEASE_STAGE,
                launcher=LAUNCHER_VERSION,
                note=RELEASE_NOTE, stable=bool(record and record.get("stable") is True),
                package=bool(record))


def report():
    """Identity block added to diagnostic and operation reports."""
    return dict(application=f"{PRODUCT} — {RELEASE}", product_version=PRODUCT_VERSION, stage=RELEASE_STAGE,
                launcher=LAUNCHER_VERSION, note=RELEASE_NOTE,
                rekordsync=REKORDSYNC_FULL,
                modules=[{k: m[k] for k in ("name", "version", "engine", "status", "validation", "compatibility")}
                         for m in modules()],
                third_party=[{"name": n, "version": v, "note": d} for n, v, d in THIRD_PARTY])
