"""P31 — portable 3.1.0 RC1, reconstruit de zéro et sans téléchargement.

    portable31.py DOSSIER_DE_TRAVAIL DOSSIER_DE_SORTIE --qualification resume.json

Portes, sans aucune option pour les sauter :
* l'arbre Git suivi doit être propre : le portable vient du commit, jamais de fichiers en cours de modification ;
* `resume.json` (qualifier.py) doit décrire CE commit et ne contenir que des étapes réussies ;
* le Python et les dépendances viennent du ZIP officiel 3.0.1, vérifié par son SHA-256 puis fichier par fichier ;
* Qt vient des deux paquets officiels dont l'empreinte est épinglée ;
* aucun chemin privé ni nom de session ne doit rester dans un fichier livré.
La chaîne de la 3.0.1 (Build/build_portable.ps1) n'est ni utilisée ni modifiée."""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

import commun

ICI = os.path.dirname(os.path.abspath(__file__))
# Windows et son explorateur refusent un chemin de plus de 259 caractères, et « Extraire tout » ajoute un dossier au nom du ZIP. La RC2, dont le
# long nom comptait deux fois, dépassait cette limite depuis le Bureau (BUG-001).
NOM, DOSSIER = "LBR_DJ_Library_Manager_PERFORMANCE_3.1.0_RC1_Windows_x64", "LBR_3.1.0_RC1"         # le ZIP, puis le dossier qu'il contient
VERSION, ETAT = "PERFORMANCE 3.1.0 RC1", "candidate, version non stable"
CHEMIN_WINDOWS, CHEMIN_MAX = 259, 110                          # `CHEMIN_MAX` : à partir du dossier du logiciel
PARENT_MAX = CHEMIN_WINDOWS - CHEMIN_MAX - len(NOM) - len(DOSSIER) - 3      # longueur du dossier où l'utilisateur peut extraire
EXE = "LBR_DJ_Library_Manager_3.1.exe"
ZIP_301 = os.path.join(commun.BASE, "portable-3.0.1", "LBR_DJ_Library_Manager_PERFORMANCE_3.0.1_Windows_x64.zip")
PAQUETS = os.path.join(commun.BASE, "env-qt", "paquets")
EPINGLES = {"pyside6_essentials-6.12.1-cp310-abi3-win_amd64.whl": "b5b31abbf2d5c64e8b756d81b198744ef62b0a3c47f0e33ca87523fdd369a9ea",
            "shiboken6-6.12.1-cp310-abi3-win_amd64.whl": "2f1946526681a6b18c5cb9bc3dd40c30d1eb1e074d5ae092ab05ecdd9b50b8ff"}
# Seulement ce que l'interface utilise : ni QML, ni réseau, ni base de données, ni outils de développement.
QT = re.compile(r"""PySide6/(__init__\.py|_config\.py|_git_pyside_version\.py|py\.typed|Qt(Core|Gui|Widgets)\.pyd|Qt6(Core|Gui|Widgets)\.dll|pyside6\.abi3\.dll
                    |msvcp140\w*\.dll|vcruntime140\w*\.dll|concrt140\.dll|plugins/platforms/qwindows\.dll|plugins/imageformats/q(jpeg|ico)\.dll
                    |plugins/styles/qmodernwindowsstyle\.dll|translations/qtbase_fr\.qm|support/.*|resources/icudtl\.dat)$
                    |shiboken6/(?!.*\.(lib|pyi)$).*$|[^/]+\.dist-info/.*$""", re.X)
# L'ancienne interface n'a rien à faire dans ce paquet : lancée par erreur, elle ouvrirait le profil de la 3.0.1.
SANS = {"start.pyw", "LBR_DJ_Library_Manager_FINAL.py", "rekord_diagnostic_ui.pyw"}

# Failles publiées sans version corrigée : le code en cause, inutilisé, n'est pas livré. qualifier.py vérifie que rien ne s'en sert.
# GHSA-rr9w-vmjp-9cg9 (CVE-2026-137940) : ImageMath peut arrêter le programme ; toutes les versions de Pillow jusqu'à la 13.0.0 sont touchées.
RETIRES = {"GHSA-rr9w-vmjp-9cg9": ("ImageMath", ("PIL/ImageMath.py", "PIL/_imagingmath.cp313-win_amd64.pyd", "PIL/_imagingmath.pyi"))}


class Blocage(RuntimeError):
    pass


def sha256(chemin):
    with open(chemin, "rb") as flux:
        return hashlib.file_digest(flux, "sha256").hexdigest()


def git(*arguments, texte=True):
    r = subprocess.run(["git", "-C", commun.DEPOT, *arguments], capture_output=True, check=True)
    return r.stdout.decode("utf-8").strip() if texte else r.stdout


def exiger(condition, message):
    if not condition:
        raise Blocage(message)


def fichiers(racine):
    for base, _, noms in os.walk(racine):
        for nom in noms:
            yield os.path.join(base, nom)


def runtime(travail, paquet):
    """Python 3.13.16 et dépendances de la 3.0.1 publiée, octet pour octet."""
    exiger(sha256(ZIP_301) == commun.SHA256_PORTABLE, "Le ZIP officiel 3.0.1 n'a pas l'empreinte publiée")
    officiel = os.path.join(travail, "officiel")
    with zipfile.ZipFile(ZIP_301) as z:
        z.extractall(officiel)
    officiel = os.path.join(officiel, os.listdir(officiel)[0])
    attendus = {}
    with open(os.path.join(officiel, "SHA256_FICHIERS.txt"), encoding="utf-8-sig") as flux:
        for ligne in flux.read().splitlines():
            attendus[ligne[66:].replace("/", "\\")] = ligne[:64]
    python, n = os.path.join(officiel, "_internal", "python"), 0
    for chemin in fichiers(python):
        exiger(attendus.get(os.path.relpath(chemin, officiel)) == sha256(chemin), "Fichier du portable officiel modifié : " + chemin)
        n += 1
    copie = os.path.join(paquet, "_internal", "python")
    shutil.copytree(python, copie)
    for _, noms in RETIRES.values():
        for nom in noms:
            os.remove(os.path.join(copie, "Lib", "site-packages", nom))
    return officiel, n


def qt(paquet):
    site, n = os.path.join(paquet, "_internal", "python", "Lib", "site-packages"), 0
    for nom, empreinte in EPINGLES.items():
        chemin = os.path.join(PAQUETS, nom)
        exiger(sha256(chemin) == empreinte, "Paquet Qt différent de celui qui est épinglé : " + nom)
        with zipfile.ZipFile(chemin) as z:
            for membre in z.namelist():
                if QT.match(membre) and not membre.endswith("/"):
                    z.extract(membre, site)
                    n += 1
    return n


def application(paquet):
    """Le code vient du commit, par `git archive`."""
    app = os.path.join(paquet, "_internal", "app")
    with tarfile.open(fileobj=io.BytesIO(git("archive", "HEAD", "Application_Qt/lbr_qt", "Application_Qt/demarrer.pyw", "Application_Qt/CREDITS.md", "Sources_application",
                                             "Licences", "LICENSE", "Application_Qt/portable", "Documentation/PERFORMANCE31", texte=False))) as a:
        a.extractall(app, filter="data")
    for nom in SANS:
        os.remove(os.path.join(app, "Sources_application", nom))
    with open(os.path.join(app, "Application_Qt", "lbr_qt", "CANAL_RC"), "w", encoding="utf-8") as flux:
        flux.write(f"{VERSION} : {ETAT}\n")
    shutil.move(os.path.join(app, "Licences"), os.path.join(paquet, "Licences"))
    shutil.move(os.path.join(app, "LICENSE"), os.path.join(paquet, "LICENSE.txt"))
    modeles = os.path.join(app, "Application_Qt", "portable")
    shutil.move(os.path.join(modeles, "LISEZ-MOI.txt"), os.path.join(paquet, "LISEZ-MOI.txt"))
    shutil.move(os.path.join(modeles, "Licences-Qt"), os.path.join(paquet, "Licences", "Qt"))
    shutil.move(os.path.join(modeles, "Licences-complement"), os.path.join(paquet, "Licences", "Complements"))
    shutil.move(os.path.join(modeles, "INVENTAIRE_DES_COMPOSANTS.md"), os.path.join(paquet, "Licences", "INVENTAIRE_DES_COMPOSANTS.md"))
    shutil.copyfile(os.path.join(app, "Application_Qt", "CREDITS.md"), os.path.join(paquet, "Licences", "ORIGINE_DES_COMPOSANTS.md"))
    shutil.move(os.path.join(app, "Documentation", "PERFORMANCE31"), os.path.join(paquet, "Documents"))
    os.rmdir(os.path.join(app, "Documentation"))
    notices_exactes(paquet)
    os.rmdir(modeles)
    # Inventaires de Qt (SBOM), jamais lus par le logiciel : les plus longs chemins du paquet. Rangés avec les licences de Qt, rien n'est supprimé.
    site, inventaires = os.path.join(paquet, "_internal", "python", "Lib", "site-packages"), os.path.join(paquet, "Licences", "Qt", "inventaires")
    os.makedirs(inventaires)
    for dossier in sorted(d for d in os.listdir(site) if os.path.isdir(os.path.join(site, d, "sboms"))):
        for nom in os.listdir(os.path.join(site, dossier, "sboms")):
            exiger(not os.path.exists(os.path.join(inventaires, nom)), "Deux inventaires portent le même nom : " + nom)
            shutil.move(os.path.join(site, dossier, "sboms", nom), os.path.join(inventaires, nom))
        os.rmdir(os.path.join(site, dossier, "sboms"))


def notices_exactes(paquet):
    """Le dossier `Licences` de la 3.0.1 cite Pillow 12.3.0 et un autre Python. Dans le portable, les notices sont celles des versions livrées."""
    licences, python = os.path.join(paquet, "Licences"), os.path.join(paquet, "_internal", "python")
    shutil.copyfile(os.path.join(python, "LICENSE.txt"), os.path.join(licences, "Python.txt"))
    pillow = [d for d in os.listdir(os.path.join(python, "Lib", "site-packages")) if re.fullmatch(r"pillow-[\d.]+\.dist-info", d)]
    exiger(len(pillow) == 1, f"version de Pillow ambiguë : {pillow}")
    for ancien in [d for d in os.listdir(licences) if d.startswith("pillow-")]:
        shutil.rmtree(os.path.join(licences, ancien))
    shutil.copytree(os.path.join(python, "Lib", "site-packages", pillow[0], "licenses"), os.path.join(licences, pillow[0], "licenses"))


def licences_manquantes(paquet):
    """Chaque texte cité par l'inventaire existe, chaque paquet Python livré y figure, et chaque fichier de licence de Qt y est cité."""
    licences = os.path.join(paquet, "Licences")
    with open(os.path.join(licences, "INVENTAIRE_DES_COMPOSANTS.md"), encoding="utf-8") as flux:
        texte = flux.read()
    lieux = (licences, os.path.join(licences, "Qt", "composants"), paquet)
    cites = {c for ligne in texte.splitlines() if ligne.startswith("| ") for c in re.findall(r"`([^`]+)`", ligne.rstrip(" |").split(" | ")[-1])}
    fautes = [c for c in cites if not any(os.path.exists(os.path.join(lieu, c)) for lieu in lieux)]
    for nom in os.listdir(os.path.join(paquet, "_internal", "python", "Lib", "site-packages")):
        if nom.endswith(".dist-info"):
            paquet_python, version = nom[:-10].replace("_", "-").rsplit("-", 1)
            if not re.search(r"(?i)\| " + re.escape(paquet_python).replace(r"\-", "[-_]") + r"[^|]*\| " + re.escape(version) + r" \|", texte):
                fautes.append(f"{nom} absent de l'inventaire")
    return fautes + [c + " non cité" for c in os.listdir(os.path.join(licences, "Qt", "composants")) if c not in cites]


def trop_longs(paquet):
    return [c for c in (os.path.relpath(f, paquet) for f in fichiers(paquet)) if len(c) > CHEMIN_MAX]


def lanceur(paquet):
    csc = os.path.join(os.environ["WINDIR"], "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe")
    r = subprocess.run([csc, "/nologo", "/codepage:65001", "/target:winexe", "/platform:x64", "/optimize+", "/reference:System.Windows.Forms.dll",
                        "/win32icon:" + os.path.join(paquet, "_internal", "app", "Sources_application", "assets", "lbr.ico"),
                        "/out:" + os.path.join(paquet, EXE), os.path.join(commun.DEPOT, "Performance31", "Lanceur31.cs")], capture_output=True)
    exiger(r.returncode == 0, "Lanceur : " + (r.stdout + r.stderr).decode("oem", "replace"))


# Seuls fichiers du paquet où le nom de session des runners GitHub, « runneradmin », est admis : leurs auteurs publics les ont compilés sur ces machines.
# Chemin exact dans le paquet, empreinte du ZIP officiel 3.0.1. Toute version nouvelle de ces fichiers demande de modifier cette liste.
SITE = "_internal\\python\\Lib\\site-packages\\"
NOM_PUBLIC = "runneradmin"
FICHIERS_PUBLICS = {
    SITE + "numpy-2.2.6.dist-info\\DELVEWHEEL": "d45cffce47c2d7e68f0f4d9be20037f150e5ab9288d447d198f8220d94b173b9",
    SITE + "numpy\\__config__.py": "42e58fb0ac2538001595b66a6593efb0ca0f60a5cadf9482981c85bc9ff76caf",
    SITE + "sqlcipher3\\_sqlite3.cp313-win_amd64.pyd": "91b55c364e42b3dee7f214afa385bcb3a1a4626acb592ebbcead744009ad3119"}


def chemins_prives(paquet):
    """Nom de session Windows, nom du PC, dossiers de travail : recherchés dans tous les fichiers, en UTF-8 et en UTF-16.

    Une seule tolérance, celle de FICHIERS_PUBLICS : sur un runner hébergé par GitHub, dans une session nommée « runneradmin », pour ce nom seulement.
    Le nom de la machine et les dossiers de travail restent interdits partout, y compris dans ces fichiers."""
    coder = lambda mots: [m.lower().encode(c) for m in mots for c in ("utf-8", "utf-16-le")]
    session = coder([os.environ["USERNAME"]])
    interdits = coder([os.environ["COMPUTERNAME"], "C:\\LBR-P31", "C:/LBR-P31", "E:\\LBR-P31", "E:\\Musique"])
    tolere = commun.runner_heberge() and os.environ["USERNAME"].lower() == NOM_PUBLIC
    trouves = []
    for chemin in fichiers(paquet):
        relatif = os.path.relpath(chemin, paquet)
        with open(chemin, "rb") as flux:
            contenu = flux.read().lower()
        public = tolere and FICHIERS_PUBLICS.get(relatif) == sha256(chemin)
        if any(m in contenu for m in interdits) or (any(m in contenu for m in session) and not public):
            trouves.append(relatif)
    return trouves


def construire(travail, sortie, qualification):
    exiger(not git("status", "--porcelain", "--untracked-files=no"), "Des fichiers suivis par Git sont modifiés : enregistre-les d'abord")
    commit = git("rev-parse", "HEAD")
    exiger(qualification.get("commit") == commit, f"La qualification décrit un autre commit : {qualification.get('commit')}")
    refusees = [e["etape"] for e in qualification["etapes"] if e["etat"] != "réussi"]
    exiger(qualification.get("complete") is True and not refusees, "Qualification incomplète ou en échec : " + ", ".join(refusees or ["étapes manquantes"]))
    exiger(not os.path.exists(travail), "Le dossier de compilation doit être neuf : " + travail)
    cible = os.path.join(sortie, NOM + ".zip")
    exiger(not os.path.exists(cible), "Ce portable existe déjà : " + cible)
    paquet = os.path.join(travail, DOSSIER)
    os.makedirs(paquet)
    officiel, n_python = runtime(travail, paquet)
    n_qt = qt(paquet)
    application(paquet)
    lanceur(paquet)
    with open(os.path.join(officiel, "DEPENDANCES_INSTALLEES.txt"), encoding="utf-8-sig") as flux:
        dependances = [x for x in flux.read().splitlines() if x and not x.startswith("pip==")] + ["PySide6-Essentials==6.12.1", "shiboken6==6.12.1"]
    with open(os.path.join(paquet, "DEPENDANCES_INSTALLEES.txt"), "w", encoding="utf-8") as flux:
        flux.write("\n".join(sorted(dependances, key=str.lower)) + "\n")
    versions = {"produit": "LBR DJ Library Manager", "version": VERSION, "etat": ETAT, "stable": False, "publie": False, "signature": "aucune",
                "commit_source": commit, "date": time.strftime("%Y-%m-%d %H:%M:%S"), "python": "3.13.16 et dépendances du portable officiel 3.0.1, sans les fichiers de `fichiers_retires`",
                "fichiers_retires": {faille: list(noms) for faille, (_, noms) in RETIRES.items()}, "zip_officiel_3_0_1_sha256": commun.SHA256_PORTABLE,
                "qt": "6.12.1", "paquets_qt_sha256": EPINGLES, "tests_locaux": "réussis (voir le rapport)",
                "tests_non_executes": [],
                "tests_executes_dans_un_bac_a_sable_windows": [t for e in qualification["etapes"] if isinstance(e["detail"], dict)
                                                               for t in e["detail"].get("executes_dans_le_bac_a_sable", [])], "ci_hebergee_github": qualification.get("ci_hebergee") or "non exécutée",
                "validation_product_owner": "RC1 locale (commit 3074718) validée le 30/12/2026 sur le périmètre testé, avec une réserve documentaire ; ce portable, reconstruit, n'est pas encore validé",
                "sources": "code complet dans _internal\\app ; commit indiqué : celui de la construction" + (" par GitHub Actions" if qualification.get("ci_hebergee") else ", non présenté comme publié sur GitHub"), "publication_officielle": "non réalisée"}
    with open(os.path.join(paquet, "VERSIONS.json"), "w", encoding="utf-8") as flux:
        json.dump(versions, flux, ensure_ascii=False, indent=2)
    prives = chemins_prives(paquet)
    exiger(not prives, "Chemins privés dans : " + ", ".join(prives[:20]))
    fautes = licences_manquantes(paquet)
    exiger(not fautes, "Licences : " + ", ".join(fautes[:20]))
    longs = trop_longs(paquet)
    exiger(not longs, f"Chemins de plus de {CHEMIN_MAX} caractères : " + ", ".join(longs[:10]))
    lignes = [f"{sha256(c)}  {os.path.relpath(c, paquet)}" for c in sorted(fichiers(paquet))]
    with open(os.path.join(paquet, "SHA256_FICHIERS.txt"), "w", encoding="utf-8") as flux:
        flux.write("\n".join(lignes) + "\n")
    os.makedirs(sortie, exist_ok=True)
    provisoire = cible + ".partiel"
    with zipfile.ZipFile(provisoire, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for chemin in sorted(fichiers(paquet)):
            z.write(chemin, os.path.join(DOSSIER, os.path.relpath(chemin, paquet)))
    os.replace(provisoire, cible)
    empreinte = sha256(cible)
    with open(cible + ".sha256", "w", encoding="ascii") as flux:
        flux.write(f"{empreinte}  {NOM}.zip\n")
    return {"zip": cible, "sha256": empreinte, "octets": os.path.getsize(cible), "commit": commit, "fichiers": len(lignes), "fichiers_python": n_python, "fichiers_qt": n_qt}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("travail")
    a.add_argument("sortie")
    a.add_argument("--qualification", required=True)
    o = a.parse_args()
    with open(o.qualification, encoding="utf-8") as f:
        q = json.load(f)
    try:
        print(json.dumps(construire(os.path.abspath(o.travail), os.path.abspath(o.sortie), q), ensure_ascii=False, indent=1))
    except Blocage as erreur:
        print("COMPILATION BLOQUÉE :", erreur)
        sys.exit(1)
