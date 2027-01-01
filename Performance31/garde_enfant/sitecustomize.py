"""Chargé automatiquement au démarrage de chaque Python lancé par le banc (via PYTHONPATH).

Si le verrou ne peut pas être installé, le processus s'arrête : jamais d'exécution sans verrou.
"""
import os
import sys

try:
    _dossier = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, _dossier)
    try:
        import verrou
        if os.environ.get("LBR_P31_CONTENEUR") == "1":
            import peripherique_nul
            peripherique_nul.installer()          # sans effet quand Windows accorde « nul » au conteneur
    finally:
        sys.path.remove(_dossier)
    if os.environ.get("LBR_P31_CONTENEUR") == "1":
        # Python 3.13 réserve les dossiers temporaires (mode 0o700) au compte Windows, ce qui exclut le
        # conteneur qui vient de les créer. Dans un essai, ils gardent les droits du dossier d'essai.
        _mkdir = os.mkdir
        os.mkdir = lambda chemin, mode=0o777, **k: _mkdir(chemin, 0o777 if mode == 0o700 else mode, **k)
        # WMI est inaccessible depuis le conteneur : `platform` lancerait alors « cmd /c ver », interdit ici.
        import platform
        platform._syscmd_ver = lambda system="", release="", version="", supported_platforms=(): (system, release, version)
    verrou.installer_depuis_environnement()
except BaseException as erreur:  # site.py ignorerait l'erreur et continuerait sans protection
    try:
        sys.stderr.write(f"[P31] verrou non installé : {erreur!r}\n")
    finally:
        os._exit(97)
