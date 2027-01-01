"""P31 — essais impossibles sur le PC sans droit d'administrateur, joués dans un Bac à sable Windows : une machine jetable, sans réseau, qui ne voit que
le Python du portable et le dossier préparé ici. Rien n'est installé, désactivé ou modifié sur le PC.

    bac_a_sable.py DOSSIER_NEUF

Sur un runner GitHub, il n'y a pas de Bac à sable : la machine est elle-même jetable et administrateur. Les mêmes commandes y sont exécutées directement, dans
les mêmes dossiers, avec les mêmes exigences.

* les deux suites historiques qui créent des liens symboliques, complètes et non modifiées : aucun de leurs tests ne doit être ignoré ;
* les écritures de la 3.1 sur de vrais volumes exFAT, FAT32 et NTFS, puis réellement pleins (Application_Qt/tests/scenario_disques.py)."""
import json
import os
import re
import shutil
import subprocess
import sys
import time

import commun

SUITES = {"library": ("Tests/test_library.py", 14), "safety": ("Tests/test_reliability.py", 15)}
VOLUMES = {"exfat": "R:", "fat32": "S:", "ntfs": "T:"}
NOMS = ("cbr.mp3", "a.flac", "aac.m4a", "s16.wav", "a.aiff")
DELAI = 420
WSB = """<Configuration><Networking>Disable</Networking><VGpu>Disable</VGpu><ClipboardRedirection>Disable</ClipboardRedirection><AudioInput>Disable</AudioInput>
<VideoInput>Disable</VideoInput><PrinterRedirection>Disable</PrinterRedirection><MemoryInMB>4096</MemoryInMB><MappedFolders>
<MappedFolder><HostFolder>{python}</HostFolder><SandboxFolder>C:\\py</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
<MappedFolder><HostFolder>{entree}</HostFolder><SandboxFolder>C:\\entree</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
<MappedFolder><HostFolder>{sortie}</HostFolder><SandboxFolder>C:\\sortie</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>
</MappedFolders><LogonCommand><Command>cmd.exe /c C:\\entree\\lancer.cmd</Command></LogonCommand></Configuration>"""


def _commandes(eteindre=True):
    lignes = ["@echo off", "set PATH=%SystemRoot%\\System32;%PATH%", "whoami /priv > C:\\sortie\\identite.txt", "ver >> C:\\sortie\\identite.txt", "mkdir C:\\t\\d", "tar -xf C:\\entree\\depot.tar -C C:\\t\\d",
              "set PYTHONIOENCODING=utf-8", "set PYTHONDONTWRITEBYTECODE=1", "set PYTHONPATH=C:\\t\\d\\Application_Qt", "cd /d C:\\t\\d",
              "diskpart /s C:\\entree\\disques.txt > C:\\sortie\\diskpart.log 2>&1"]
    for nom, lettre in VOLUMES.items():
        lignes += [f"mkdir C:\\sortie\\{nom}", f"C:\\py\\python.exe -B -s -X utf8 Application_Qt\\tests\\scenario_disques.py {lettre} C:\\entree\\modeles C:\\sortie\\{nom} > C:\\sortie\\{nom}.log 2>&1",
                   f"echo %ERRORLEVEL% > C:\\sortie\\{nom}.code"]
    lignes += ["set PYTHONPATH=", "set LBR_TEST_MODE=1"]
    for nom, (fichier, _n) in SUITES.items():
        lignes += [f"mkdir C:\\t\\{nom}", *(f"set {v}=C:\\t\\{nom}" for v in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")),
                   f"mkdir C:\\t\\temporaire-{nom}", *(f"set {v}=C:\\t\\temporaire-{nom}" for v in ("TEMP", "TMP", "TMPDIR")),      # propre à la suite, jamais en nom court
                   f"C:\\py\\python.exe {fichier.replace('/', chr(92))} -v > C:\\sortie\\{nom}.log 2>&1", f"echo %ERRORLEVEL% > C:\\sortie\\{nom}.code"]
    return "\r\n".join([*lignes, "echo fini > C:\\sortie\\fini.txt", *(["shutdown /s /t 2"] if eteindre else []), ""])


def _disques():
    lignes = []
    for i, (systeme, lettre) in enumerate(VOLUMES.items()):
        lignes += [f"create vdisk file=C:\\t\\v{i}.vhdx maximum=1200 type=expandable", "attach vdisk", "create partition primary", f"format fs={systeme} quick",
                   f"assign letter={lettre[0]}"]
    return "\r\n".join([*lignes, "exit", ""])


def _actif():
    r = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace", creationflags=0x08000000).stdout.lower()
    return "windowssandbox" in r


def _directement(dossier, entree, sortie):
    """Runner GitHub seulement. `entree` et `sortie` sont recopiés aux emplacements du bac à sable ; le script est le même, sans l'arrêt de la machine."""
    commun_c = {r"C:\entree": entree, r"C:\py": os.path.dirname(commun.python())}
    if not commun.runner_heberge() or not commun.machine_jetable() or any(os.path.exists(c) for c in (*commun_c, r"C:\sortie", r"C:\t", *(v + "\\" for v in VOLUMES.values()))):
        raise RuntimeError("exécution directe réservée à un runner GitHub neuf")
    for cible, source in commun_c.items():
        shutil.copytree(source, cible)
    os.makedirs(r"C:\sortie"), os.makedirs(r"C:\t")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("LBR_", "PYTHON", "GITHUB_", "RUNNER_", "ACTIONS_"))}
    subprocess.run(["cmd.exe", "/c", r"C:\entree\lancer.cmd"], env=env, timeout=DELAI, check=False)
    shutil.copytree(r"C:\sortie", sortie, dirs_exist_ok=True)
    if not os.path.exists(os.path.join(sortie, "fini.txt")):
        raise RuntimeError("les commandes ne sont pas allées jusqu'au bout")


def executer(dossier):
    direct = commun.runner_heberge()
    if direct and not commun.machine_jetable():              # avant toute création : rien n'a encore été écrit
        raise RuntimeError("variables de GitHub présentes, mais Windows ne reconnaît pas une machine jetable : rien n'est lancé")
    os.makedirs(dossier)                                     # toujours neuf
    if not direct and _actif():
        raise RuntimeError("un Bac à sable Windows est déjà ouvert : il n'est pas touché, relance après l'avoir fermé")
    sys.path.insert(0, os.path.join(commun.APPLICATION_QT, "tests"))
    import test_ecritures as T
    entree, sortie = os.path.join(dossier, "entree"), os.path.join(dossier, "sortie")
    os.makedirs(os.path.join(entree, "modeles")), os.makedirs(sortie)
    T.fabriquer(os.path.join(entree, "modeles"), NOMS)
    subprocess.run(["git", "-C", commun.DEPOT, "archive", "-o", os.path.join(entree, "depot.tar"), "HEAD"], check=True)
    for nom, texte in (("lancer.cmd", _commandes(not direct)), ("disques.txt", _disques())):
        with open(os.path.join(entree, nom), "w", encoding="ascii", newline="") as flux:
            flux.write(texte)
    if direct:
        _directement(dossier, entree, sortie)
        return analyser(entree, sortie, T)
    wsb = os.path.join(dossier, "essai.wsb")
    with open(wsb, "w", encoding="utf-8") as flux:
        flux.write(WSB.format(python=os.path.dirname(commun.python()), entree=entree, sortie=sortie))
    subprocess.Popen([os.path.join(os.environ["SystemRoot"], "System32", "WindowsSandbox.exe"), wsb])
    limite = time.monotonic() + DELAI
    while not os.path.exists(os.path.join(sortie, "fini.txt")):
        if time.monotonic() > limite:
            raise RuntimeError(f"aucun résultat après {DELAI} s ; ferme la fenêtre du Bac à sable")
        time.sleep(1)
    limite = time.monotonic() + 60                            # la machine s'éteint seule ; sa fermeture libère les dossiers partagés
    while _actif() and time.monotonic() < limite:
        time.sleep(1)
    return analyser(entree, sortie, T)


def analyser(entree, sortie, T):
    def lire(nom):
        with open(os.path.join(sortie, nom), encoding="utf-8", errors="replace") as flux:
            return flux.read()
    bilan, fautes = {}, []
    for nom, (_f, attendus) in SUITES.items():
        texte = lire(nom + ".log")
        tests = int((re.findall(r"^Ran (\d+) test", texte, re.M) or [0])[-1])
        bilan[nom] = {"tests": tests, "ignores": len(re.findall(r"\.\.\. skipped", texte)), "liens": re.findall(r"^(test_\w*symlink\w*).*\.\.\. ok", texte, re.M)}
        if lire(nom + ".code").strip() != "0" or tests != attendus or bilan[nom]["ignores"] or not bilan[nom]["liens"]:
            fautes.append(nom)
    for nom in VOLUMES:
        if lire(nom + ".code").strip() != "0":
            fautes.append(f"{nom} : {lire(nom + '.log')[-1500:]}")
            continue
        bilan[nom] = json.loads(lire(os.path.join(nom, "bilan.json")))
        for fichier in NOMS:                                  # même son avant et après, contrôlé hors du bac à sable
            if T.son(os.path.join(entree, "modeles", fichier)) != T.son(os.path.join(sortie, nom, fichier)):
                fautes.append(f"{nom} : son différent, {fichier}")
    with open(os.path.join(os.path.dirname(sortie), "bilan.json"), "w", encoding="utf-8") as flux:
        json.dump(bilan | {"fautes": fautes}, flux, ensure_ascii=False, indent=1)
    if fautes:
        raise RuntimeError(" | ".join(fautes))
    return bilan


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(json.dumps(executer(os.path.abspath(sys.argv[1])), ensure_ascii=False, indent=1))
