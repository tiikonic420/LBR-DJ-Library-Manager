"""P31 — lance tous les tests légers, une suite par processus, six au plus en même temps, jamais pendant un travail prioritaire."""
import glob
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import conditions

SUITES = [(f, ()) for f in ("test_verrou.py", "test_mesures.py", "test_isolation.py", "test_ci.py", "test_environnement_essai.py")]
SUITES += [("test_banc_reel.py", (c,)) for c in ("Generation", "Fonctions", "Application")]
SUITES += [("test_interface_comparee.py", (c,)) for c in ("Regles", "Reel")]
QT = os.path.join(os.path.dirname(ICI), "Application_Qt", "tests")
SUITES += [(os.path.join(QT, f), ()) for f in ("test_services.py", "test_destinations.py")]


def declares(fichier, motif):
    with open(os.path.join(QT, fichier), encoding="utf-8") as flux:
        return re.findall(motif, flux.read(), re.M)


# Lus dans les fichiers : un test ajouté ne peut pas être oublié ici.
SUITES += [(os.path.join(QT, f), (f"{c}.{n}",)) for f, c in (("test_interface.py", "Interface"), ("test_comparaison.py", "Comparaison"))
           for n in declares(f, r"^    def (test_\w+)")]
CLASSES = [n for s in ("scenario_protection.py", "scenario_fichiers.py") for n in declares(s, r"^class (\w+)\((?:Cas\w*|unittest\.TestCase)\)") if not n.startswith("Cas")]
SUITES += [(os.path.join(QT, "test_protection.py"), (c,)) for c in ("Separation", *("Scenario.test_" + n for n in CLASSES))]


# Hors du conteneur, sans adaptation de Python. La classe Portable demande le portable compilé : verifier_portable.py la lance.
SUITES += [(os.path.join(QT, "test_reel.py"), (c,)) for c in ("RekordSync.test_lecture_analyse_synchronisation", "RekordSync.test_aucun_processus_dans_aucun_module",
                                                              "Lancements", "Detection", "Serato")]
SUITES += [(os.path.join(QT, "test_ecritures.py"), (n,)) for n in ("Contenu", "Windows", "Verrous", "Apparence",
                                                                  *("Interruptions." + t for t in declares("test_ecritures.py", r"^    def (test_pendant_\w+)")))]


def lancer(suite):
    fichier, options = suite
    debut = time.perf_counter()
    if conditions.travaux_prioritaires():                       # revérifié avant chaque suite, pas seulement au départ
        return " ".join((os.path.basename(fichier), *options)), "NON LANCÉE", 0.0, "un travail prioritaire a démarré entre-temps"
    p = subprocess.run([sys.executable, "-B", "-s", "-X", "utf8", os.path.join(ICI, "tests", fichier), *options],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
    return " ".join((os.path.basename(fichier), *options)), p.returncode, time.perf_counter() - debut, p.stderr


def executer(progression=lambda _r: None):
    """Une ligne par suite : (nom, code, durée, sortie). Refuse de commencer si une suite est oubliée ou si un travail prioritaire est en cours."""
    connus = {os.path.join(ICI, "tests", f) for f, _ in SUITES}
    presents = {f for d in (os.path.join(ICI, "tests"), QT) for f in glob.glob(os.path.join(d, "test_*.py"))}
    if connus != presents:
        sys.exit(f"Suites oubliées ou absentes : {connus ^ presents}")
    actifs = conditions.travaux_prioritaires()
    if actifs:
        sys.exit("Aucun test lancé, travail prioritaire en cours : " + " ; ".join(actifs))
    # Celles qui chronomètrent l'interface de la 3.0.1 tournent seules : à côté d'autres suites, elle dépasse son délai.
    seules = [s for s in SUITES if {"Reel", "Application"} & set(s[1])]
    resultats = []
    for groupe, largeur in ((seules, 1), ([s for s in SUITES if s not in seules], max(2, min(6, (os.cpu_count() or 4) // 2)))):
        with ThreadPoolExecutor(largeur) as x:
            for r in x.map(lancer, groupe):
                resultats.append(r)
                progression(r)
    return resultats


def main():
    resultats = executer()
    for nom, code, duree, texte in resultats:
        bilan = [ligne for ligne in texte.splitlines() if ligne.startswith("Ran ")]
        print(f"{'OK   ' if code == 0 else 'ECHEC'} {nom:52} {duree:5.1f} s  {''.join(bilan)}")
        if code:
            print(texte[-5000:])
    return any(code for _, code, _, _ in resultats)


if __name__ == "__main__":
    sys.exit(main())
