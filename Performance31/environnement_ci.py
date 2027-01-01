"""P31 — environnement neuf du test du moteur sur la CI.

    environnement_ci.py creer              environnement vide, mis en tête du PATH des étapes suivantes
    environnement_ci.py verifier           à lancer dedans : exactement les paquets verrouillés, rien d'autre

pip ne contrôle pas l'empreinte d'un paquet déjà installé dans la même version : il le garde. Installer dans le Python du runner laisserait donc passer ce
que son image contient déjà. Ici, l'environnement part de zéro et ne voit pas les paquets du runner : tout ce qui y entre est passé par une empreinte."""
import importlib.metadata
import os
import re
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
INTERDITES = ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE")       # pourraient faire charger des paquets d'un autre dossier


def normaliser(nom):
    return re.sub(r"[-_.]+", "-", nom).lower()


def attendus():
    with open(os.path.join(ICI, "requirements-ci.txt"), encoding="utf-8") as flux:
        verrou = {normaliser(n): v for n, v in re.findall(r"^([\w.-]+)==([\w.]+)", flux.read(), re.M)}
    return verrou | {"rekordbox-playlist-sync": "0.2.0"}


def ecarts(vus, voulus):
    """`vus` : liste (nom, version), pour qu'un paquet présent deux fois se voie."""
    vus = [(normaliser(n), v) for n, v in vus if normaliser(n) != "pip"]
    fautes = [f"en trop ou en double : {n} {v}" for i, (n, v) in enumerate(vus) if voulus.get(n) != v or (n, v) in vus[:i]]
    return fautes + [f"absent : {n} {v}" for n, v in voulus.items() if (n, v) not in vus]


def dossier():
    return os.path.join(os.path.abspath(os.environ["RUNNER_TEMP"]), "moteur")


def creer():
    cible = dossier()
    if os.path.exists(cible):
        return ["l'environnement existe déjà : " + cible]
    subprocess.run([sys.executable, "-I", "-m", "venv", cible], check=True)
    programmes = os.path.join(cible, "Scripts" if os.name == "nt" else "bin")
    liste = "import importlib.metadata as m; print(*[d.metadata['Name'] for d in m.distributions()])"
    presents = subprocess.run([os.path.join(programmes, "python"), "-I", "-c", liste], capture_output=True, text=True, check=True).stdout.split()
    if presents != ["pip"]:
        return [f"l'environnement neuf contient déjà : {presents}"]
    with open(os.environ["GITHUB_PATH"], "a", encoding="utf-8") as flux:
        flux.write(programmes + "\n")
    return []


def verifier():
    fautes = [f"variable interdite : {v}" for v in INTERDITES if os.environ.get(v)]
    if os.path.realpath(sys.prefix) != os.path.realpath(dossier()) or sys.prefix == sys.base_prefix:
        fautes.append("Python du runner utilisé au lieu de l'environnement neuf : " + sys.prefix)
    return fautes + ecarts([(d.metadata["Name"], d.version) for d in importlib.metadata.distributions()], attendus())


def main(arguments):
    action = {("creer",): creer, ("verifier",): verifier}.get(tuple(arguments))
    if not action:
        sys.exit(__doc__)
    try:
        fautes = action()
    except Exception as erreur:
        fautes = [f"{type(erreur).__name__} : {erreur}"]
    for faute in fautes:
        print("::error::" + faute.replace("\n", " "))
    print("ENVIRONNEMENT", arguments[0], ":", "ÉCHEC" if fautes else "réussi", flush=True)
    return int(bool(fautes))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
