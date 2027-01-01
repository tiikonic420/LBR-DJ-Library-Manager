"""Même bibliothèque fictive, mêmes opérations : une fois par le service 3.1, une fois par le code du portable officiel 3.0.1.

argv : creer | 3.1 CAS | 3.0.1 CAS | releve CAS VERSION. Lancé par test_comparaison.py, qui remet la bibliothèque à l'identique entre les deux.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

LOCAL = Path(os.environ["LOCALAPPDATA"])
DEMO = LOCAL / "LBR-PERFORMANCE-3.1-Dev" / "terrain" / "demo"
MODELE = LOCAL / "modele"
LIB = {"db": str(DEMO / "rekordbox" / "master.db"), "source": str(DEMO / "MUSIQUE"), "xml": str(DEMO / "rekordbox.xml"), "serato": str(DEMO / "_Serato_")}
PORTABLE = Path(os.environ["LBR_PORTABLE_APP"])
# cas : opérations successives
SERATO = {"auto": ["auto", "auto"], "importer": ["importer"], "synchroniser": ["synchroniser", "marqueurs"], "reecrire": ["reecrire"]}
METHODES = {"auto": ("sync_changes", {}), "importer": ("run_sync", {"import_only": True}), "synchroniser": ("run_sync", {}),
            "reecrire": ("force_rewrite", {}), "marqueurs": ("force_markers", {})}
ANALYSE = {"db": LIB["db"], "source": LIB["source"], "selected": None, "destination": {"kind": "folder", "path": "MUSIQUE"},
           "options": {"remove_from_playlists": True, "remove_from_collection": True}}


# ------------------------------------------------------------------ relevé
def cible(chemin):
    with closing(sqlite3.connect(chemin)) as con:
        return con.execute("SELECT ID FROM djmdPlaylist WHERE Name='Réveillon 2019'").fetchone()[0]


def base(chemin):
    """Toutes les lignes de toutes les tables. Les identifiants tirés au hasard deviennent leur rang d'apparition ; dates masquées."""
    with closing(sqlite3.connect(MODELE / "rekordbox" / "master.db")) as con:
        connus = {str(v) for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                  for ligne in con.execute(f'SELECT * FROM "{t}"') for v in ligne}
    rangs, resultat = {}, {}
    with closing(sqlite3.connect(chemin)) as con:
        for (table,) in sorted(con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()):
            curseur = con.execute(f'SELECT * FROM "{table}" ORDER BY rowid')
            colonnes, lignes = [c[0] for c in curseur.description], []
            for ligne in curseur:
                propre = {}
                for nom, v in zip(colonnes, ligne):
                    if nom in ("created_at", "updated_at") and str(v) not in connus:
                        v = "date"
                    elif v is not None and str(v) not in connus and (nom.upper().endswith(("ID", "UUID"))):
                        v = f"nouveau-{rangs.setdefault(str(v), len(rangs))}"
                    propre[nom] = v if isinstance(v, (int, float, str, type(None))) else repr(v)
                lignes.append(propre)
            resultat[table] = lignes
    return resultat, rangs


def releve(cas, version):
    fichiers = {str(p.relative_to(DEMO)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DEMO.rglob("*"))
                if p.is_file() and "LBR_Backups" not in str(p) and p.parent.name != "rekordbox"}
    tables, rangs = base(LIB["db"])
    # masterPlaylists6.xml écrit les identifiants en hexadécimal, avec l'heure.
    import re
    xml = (DEMO / "rekordbox" / "masterPlaylists6.xml").read_text(encoding="utf-8")
    for identifiant, rang in rangs.items():
        if identifiant.isdigit():
            xml = re.sub(rf'"{int(identifiant):X}"', f'"nouveau-{rang}"', xml)
    xml = re.sub(r'Timestamp="[1-9]\d*"', 'Timestamp="date"', xml)
    with open(LOCAL / f"releve-{cas}-{version}.json", "w", encoding="utf-8") as flux:
        json.dump({"fichiers": fichiers, "tables": tables, "xml": xml}, flux, ensure_ascii=False, sort_keys=True)


# ------------------------------------------------------------------ 3.1
def par_service(cas):
    from lbr_qt.protection import service
    profil, prives = service.preparer(os.environ)
    garde = service.Garde(profil, prives)
    garde.installer()

    class Muet:
        def envoyer(self, *_a, **_k):
            pass

    def op(operation, **d):
        sys.modules.pop("rekordbox_serato_v1_4", None)
        return service.Service(profil, Muet(), profil.chemins["temporaire"] / "annuler", garde).traiter({"operation": operation, **d})

    def appliquer(apercu, choix=""):
        return op("executer", recu=apercu["recu"]["id"], choix=choix, confirmations=apercu["recu"]["confirmations"][choix])
    if cas == "rekordsync":
        appliquer(op("rekordsync.analyser", **{**ANALYSE, "selection": None}))
        appliquer(op("rekordsync.apercu_suppression", db=LIB["db"], cible=cible(LIB["db"])), "cleanup_collection")
        return
    for mode in SERATO[cas]:
        c = op("serato.charger", xml=LIB["xml"], serato=LIB["serato"])
        apercu = op("serato.apercu", mode=mode, xml=LIB["xml"], serato=LIB["serato"], sha256_xml=c["sha256_xml"],
                    selection=[n["id"] for n in c["noeuds"] if n["playlist"]])
        appliquer(apercu)


# ------------------------------------------------------------------ 3.0.1, code du portable officiel
def par_portable(cas):
    if cas == "rekordsync":
        env = {**os.environ, "LBR_RS_HOME": str(LOCAL / "rs301"), "LBR_RS_BACKUPS": str(LOCAL / "rs301" / "sauvegardes")}

        def moteur(script, operation, demande):
            p = subprocess.run([sys.executable, "-s", "-B", "-X", "utf8", str(PORTABLE / script), operation], input=json.dumps(demande),
                               capture_output=True, text=True, encoding="utf-8", cwd=PORTABLE, env=env)
            r = json.loads(p.stdout.splitlines()[-1])
            if not r["ok"]:
                sys.exit(str(r))
            return r["result"]
        moteur("rekord_engine.py", "apply", {"preview_id": moteur("rekord_engine.py", "analyse", ANALYSE)["id"]})
        a = moteur("rekord_delete.py", "delete_preview", {"db": LIB["db"], "target_id": cible(LIB["db"])})
        moteur("rekord_delete.py", "delete_apply", {"preview_id": a["id"], "mode": "cleanup_collection", "confirm": True,
                                                  "confirm_collection": True})
        return
    config = LOCAL / "config.json"
    config.write_text(json.dumps({"sources": str(PORTABLE), "musique": LIB["source"], "xml": LIB["xml"], "serato": LIB["serato"], "ecriture": "",
                                  "scenarios": ["comparer"], "repos_controle_s": 0, "delai_tache": 40}), encoding="utf-8")
    sys.argv = [sys.argv[0], str(config)]
    import pilote_app
    Path("sonde.ok").write_text("ok")

    class Banc(pilote_app.Banc):
        def comparer(self, app, _w):
            yield from self.page("Serato", lambda: bool(app.apps.get("Serato") and app.apps["Serato"].playlists))
            a = app.apps["Serato"]
            if os.path.normcase(a.serato_path.get()) != os.path.normcase(LIB["serato"]):
                raise RuntimeError("Dossier Serato inattendu : arrêt avant écriture")
            for mode in SERATO[cas]:
                nom, options = METHODES[mode]
                yield from self.mesurer(mode, lambda: getattr(a, nom)(**options))
    banc = Banc()
    banc.demarrer(banc.derouler())
    banc.app.mainloop()
    print(banc.dialogues[-6:], banc.plans)
    if banc.erreurs or not banc.plans:
        sys.exit("\n".join(banc.erreurs) or "aucune opération")


if __name__ == "__main__":
    if sys.argv[1] == "creer":
        from lbr_qt.protection import bibliotheque_fictive, regles, service
        service.preparer(os.environ)

        def module():
            from lbr_qt.protection.serato import sans_tk
            sans_tk()
            import rekordbox_serato_v1_4
            return rekordbox_serato_v1_4
        bibliotheque_fictive.creer(regles.Terrain(DEMO.parent), "demo", module)
        shutil.copytree(DEMO, MODELE)
    elif sys.argv[1] == "releve":
        releve(*sys.argv[2:4])
    else:
        {"3.1": par_service, "3.0.1": par_portable}[sys.argv[1]](sys.argv[2])
