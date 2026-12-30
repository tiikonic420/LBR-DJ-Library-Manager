"""P31 — une opération d'index, dans le conteneur. argv : moteur (3.0.1 ou 3.1), opération, dossier musical, fichier de résultat.

3.1 : le vrai service de protection, lancé comme le fait l'interface. 3.0.1 : `library_services.Catalogue.index`, son propre moteur."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ANCIEN = """
import sys, json
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/modules"]
import library_services as L
r = L.Catalogue(sys.argv[2]).index([sys.argv[3]])
print(json.dumps({"t": "fin", "code": 0, "resultat": r}, default=str), flush=True)
"""


def surveiller(p, sortie):
    import psutil
    try:
        s = psutil.Process(p.pid)
        while p.poll() is None:
            sortie["ram_max_mo"] = max(sortie["ram_max_mo"], s.memory_info().rss / 1e6)
            io, cpu = s.io_counters(), s.cpu_times()
            sortie |= {"lus_mo": io.read_bytes / 1e6, "lectures": io.read_count, "ecrits_mo": io.write_bytes / 1e6, "cpu_s": cpu.user + cpu.system}
            time.sleep(.02)
    except psutil.Error:
        pass


def main():
    moteur, operation, musique, sortie = sys.argv[1:]
    r = {"moteur": moteur, "operation": operation, "ram_max_mo": 0.0, "premier_lot_s": None, "resultat": None, "morceaux": 0}
    if moteur == "3.1":
        profil = Path(os.environ["LOCALAPPDATA"]) / "LBR-PERFORMANCE-3.1" / "config"
        profil.mkdir(parents=True, exist_ok=True)
        (profil / "emplacements.json").write_text(json.dumps({"racines": [musique]}), encoding="utf-8")
        service = Path(os.environ["LBR_SERVICE"])
        commande, demande = [str(service)], {"operation": "bibliotheque." + operation, "racines": [musique], "titre": "Mesure", "affiches": operation == "actualiser"}
    else:
        base = Path(os.environ["LOCALAPPDATA"]) / "ancien"
        base.mkdir(parents=True, exist_ok=True)
        commande, demande = ["-c", ANCIEN, os.environ["LBR_SOURCES_301"], str(base / "library.sqlite3"), musique], None
    debut = time.perf_counter()
    p = subprocess.Popen([sys.executable, "-s", "-B", "-X", "utf8", *commande], stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=0x08000000)
    threading.Thread(target=surveiller, args=(p, r), daemon=True).start()
    if demande:
        p.stdin.write(json.dumps(demande).encode() + b"\n")
        p.stdin.flush()
    code = None
    for ligne in p.stdout:
        if ligne.startswith(b'{"t": "lot"'):
            r["premier_lot_s"] = r["premier_lot_s"] or time.perf_counter() - debut
            r["morceaux"] += len(json.loads(ligne)["lignes"])
            continue
        if ligne.startswith((b'{"t": "rangs"', b'{"t": "prog')):
            continue
        m = json.loads(ligne)
        if m["t"] == "resultat":
            r["resultat"] = m
        elif m["t"] == "fin":
            code, r["resultat"] = m.get("code", 0), r["resultat"] or m.get("resultat")
            break
    r["duree_s"] = time.perf_counter() - debut
    p.stdin.close()
    r["code"] = p.wait(60) if code is None else code
    with open(sortie, "w", encoding="utf-8") as flux:
        json.dump(r, flux, ensure_ascii=False, default=str)
    sys.exit(0 if r["duree_s"] and r["resultat"] else 1)


if __name__ == "__main__":
    main()
