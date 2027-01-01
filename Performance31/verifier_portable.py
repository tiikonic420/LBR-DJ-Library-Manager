"""P31 — contrôle du portable tel que livré : le ZIP est extrait dans un dossier neuf, puis essayé.

    verifier_portable.py CHEMIN_DU_ZIP DOSSIER_NEUF

Tout s'exécute sur des bibliothèques fictives, dans le conteneur, sauf deux contrôles qui n'ont de sens que dans les conditions d'un vrai PC :
« conditions_reelles » (test_reel.py, avec un faux profil Windows) et « logiciels_ouverts », qui lit la liste des programmes de Windows, avec de faux
Rekordbox et Serato (une copie de ping.exe renommée)."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

import commun
import historiques
import portable31
import processus_windows as pw

exiger, sha256 = portable31.exiger, portable31.sha256
TESTS = os.path.join(commun.APPLICATION_QT, "tests")


# Le portable est essayé sans le reste du banc : « nul », refusé au conteneur par Windows Server 2025, doit y être remplacé ici aussi.
NUL = f"""
import sys
sys.path.insert(0, {commun.verrou.ICI!r})
try:
    import peripherique_nul
    peripherique_nul.installer()
finally:
    del sys.path[0]
"""


class Controle:
    def __init__(self, zip_, dossier):
        self.zip, self.dossier = zip_, dossier
        os.makedirs(dossier)

    def integrite(self):
        with open(self.zip + ".sha256", encoding="ascii") as flux:
            exiger(flux.read().split()[0] == sha256(self.zip), "l'empreinte du ZIP ne correspond pas")
        with zipfile.ZipFile(self.zip) as z:
            exiger(z.testzip() is None, "ZIP abîmé")
            z.extractall(self.dossier)
        self.paquet = os.path.join(self.dossier, portable31.DOSSIER)
        self.python = os.path.join(self.paquet, "_internal", "python", "python.exe")
        self.app = os.path.join(self.paquet, "_internal", "app", "Application_Qt")
        with open(os.path.join(self.paquet, "SHA256_FICHIERS.txt"), encoding="utf-8") as flux:
            attendus = {ligne[66:]: ligne[:64] for ligne in flux.read().splitlines()}
        presents = {os.path.relpath(c, self.paquet): sha256(c) for c in portable31.fichiers(self.paquet)}
        presents.pop("SHA256_FICHIERS.txt")
        exiger(presents == attendus, "des fichiers diffèrent du manifeste")
        exiger(len(attendus) > 1000, "manifeste trop court")
        self.empreintes = presents
        return {"fichiers": len(attendus)}

    def contenu(self):
        with open(os.path.join(self.paquet, "VERSIONS.json"), encoding="utf-8") as flux:
            v = json.load(flux)
        exiger((v["version"], v["etat"]) == (portable31.VERSION, portable31.ETAT) and not v["publie"] and not v["stable"], "statut ambigu")
        exiger(v["commit_source"] == portable31.git("rev-parse", "HEAD"), "le portable vient d'un autre commit")
        prives = portable31.chemins_prives(self.paquet)
        exiger(not prives, "chemin privé dans : " + ", ".join(prives[:20]))
        for nom in ("LISEZ-MOI.txt", "LICENSE.txt", r"Licences\Qt\LGPL-3.0.txt", r"Licences\Qt\inventaires\pyside6-essentials-6.12.1.spdx.json",
                    r"Licences\pillow-13.0.0.dist-info\licenses\LICENSE", r"Licences\INVENTAIRE_DES_COMPOSANTS.md", r"Documents\GUIDE_UTILISATEUR.md", r"Licences\LBR-GPL-3.0.txt", r"Licences\rbsync-source.zip", portable31.EXE):
            exiger(os.path.isfile(os.path.join(self.paquet, nom)), "absent : " + nom)
        fautes = portable31.licences_manquantes(self.paquet)
        exiger(not fautes, "licences : " + ", ".join(fautes[:20]))
        retires = [n for _, noms in portable31.RETIRES.values() for n in noms if os.path.exists(os.path.join(os.path.dirname(self.python), "Lib", "site-packages", n))]
        exiger(not retires, f"code vulnérable livré : {retires}")
        moteurs = os.path.join(self.paquet, "_internal", "app", "Sources_application")
        for chemin in portable31.fichiers(moteurs):
            officiel = os.path.join(commun.sources("3.0.1"), os.path.relpath(chemin, moteurs))
            exiger(sha256(chemin) == sha256(officiel), "moteur différent de la 3.0.1 : " + chemin)
        return {"commit": v["commit_source"], "moteurs": "identiques à la 3.0.1"}

    def _essai(self, nom):
        """Conteneur sans aucun Python installé : ni PATH, ni variable d'environnement ne peut fournir autre chose que le paquet."""
        essai = commun.Essai(commun.preparer_banc(), nom, lecture=[self.paquet])
        pw.accorder_conteneur(self.paquet)
        essai.env["LOCALAPPDATA"] = essai.chemin("l")
        return essai

    def demarrage(self):
        """Le vrai lanceur, comme par un double-clic, sur un bureau caché. Deux fois : profil neuf, puis profil existant."""
        essai, bureau, durees = self._essai("e"), pw.Bureau(), []
        journal = os.path.join(essai.chemin("l"), "LBR-PERFORMANCE-3.1", "journaux", "demarrage.log")
        essai.env |= {"PYTHONHOME": r"C:\inexistant", "LBR_P31_SOURCES": r"C:\inexistant", "LBR_P31_CANAL": "dev"}      # doivent être ignorées
        essai.env.pop("PYTHONPATH", None)
        try:
            for _ in range(2):
                debut = time.perf_counter()
                with pw.ProcessusConfine([os.path.join(self.paquet, portable31.EXE), "--auto-test"], essai.env, essai.dossier, essai.chemin("sortie.log"), bureau) as p:
                    code = p.attendre(120)
                durees.append(round(time.perf_counter() - debut, 1))
                texte = open(journal, encoding="utf-8").read() if os.path.exists(journal) else "aucun journal"
                exiger(code == 0, f"auto-test : code {code}\n{texte[-3000:]}\n{essai.sortie()[-1500:]}")
            pages = len(re.findall(r"^page \S+ ouverte", texte, re.M))
            racines = os.listdir(essai.chemin("l"))
            exiger(racines == ["LBR-PERFORMANCE-3.1"], f"dossiers créés hors du profil 3.1 : {racines}")
            exiger(pages == 18, f"{pages} pages ouvertes au lieu de 18")
            return {"durees_s": durees, "pages_par_demarrage": pages // 2, "profil": racines[0]}
        finally:
            bureau.fermer()
            essai.supprimer()

    def parcours(self):
        """scenario_rc.py contre le code du portable : emplacements, index, RekordSync, blocages, réouverture."""
        essai, bureau = commun.Essai(commun.preparer_banc(), "r", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT, self.paquet]), pw.Bureau()
        pw.accorder_conteneur(self.paquet)
        script, env = os.path.join(TESTS, "scenario_rc.py"), {"LOCALAPPDATA": essai.chemin("l"), "LBR_ESSAI_BIB": essai.chemin("b"),
                                                                   "LBR_ESSAI_MUSIQUE": essai.chemin("b", "bib")}
        try:
            code = essai.executer(script, "--creer", bureau=bureau, delai=60, env={**commun.environnement_qt(), **env})
            exiger(code == 0, essai.sortie()[-3000:])
            essai.python = self.python
            os.makedirs(essai.chemin("adaptation"))
            with open(essai.chemin("adaptation", "sitecustomize.py"), "w", encoding="utf-8") as flux:       # propre au conteneur, voir historiques.py
                flux.write(historiques.ADAPTATION + NUL)
            for nom in ("Canal.test_parcours_complet", "Canal.test_reouverture", "Canal.test_destination"):
                code = essai.executer(script, nom, bureau=bureau, delai=90, env={**env, "PYTHONPATH": essai.chemin("adaptation") + os.pathsep + self.app, "LBR_P31_CANAL": "rc", "LBR_ESSAI_PAQUET": self.app})
                exiger(code == 0, f"{nom} : code {code}\n" + essai.sortie()[-4000:])
            return {"parcours": 3}
        finally:
            bureau.fermer()
            essai.supprimer()

    def explorateur(self):
        """« Extraire tout » de l'explorateur Windows, dans des dossiers de la longueur d'un Bureau, puis d'un Bureau OneDrive d'entreprise."""
        script, resultat = os.path.join(portable31.ICI, "extraire_explorateur.ps1"), {}
        cas = {"Bureau": len(r"C:\Users\utilisateur\Desktop"), "Bureau OneDrive": len(r"C:\Users\prenom.nom-compose\OneDrive - Entreprise au nom long\Bureau")}
        exiger(max(cas.values()) < portable31.PARENT_MAX, "marge insuffisante")
        lances = {}
        for nom, longueur in cas.items():
            parent = os.path.join(self.dossier, "").ljust(longueur, "x")
            exiger(len(parent) == longueur, "dossier de contrôle trop long : " + self.dossier)
            os.makedirs(parent)
            lances[nom] = parent, subprocess.Popen(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", script, "-Zip", self.zip, "-Parent", parent],
                                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=0x08000000)
        for nom, (parent, p) in lances.items():
            sortie = p.communicate(timeout=700)[0].decode("oem", "replace")
            paquet = os.path.join(parent, portable31.NOM, portable31.DOSSIER)
            exiger(p.returncode == 0 and os.path.isdir(paquet), f"{nom} : {sortie[-1500:]}")
            extraits = {os.path.relpath(c, paquet): sha256(c) for c in portable31.fichiers(paquet)}
            extraits.pop("SHA256_FICHIERS.txt", None)
            manquants = {*self.empreintes} - {*extraits}
            exiger(extraits == self.empreintes, f"{nom} : {len(manquants)} fichier(s) manquant(s), ou contenu différent")
            resultat[nom] = {"longueur_du_dossier": len(parent), "fichiers_identiques": len(extraits), "chemin_le_plus_long": max(len(paquet) + 1 + len(c) for c in extraits)}
        return resultat | {"longueur_maximale_du_dossier": portable31.PARENT_MAX}

    def conditions_reelles(self):
        """Les quatre anomalies de la RC2, sur le portable, hors du conteneur : test_reel.py. Une classe par processus."""
        env = os.environ | {"LBR_ESSAI_PORTABLE": self.paquet}
        lances = [(c, subprocess.Popen([commun.python(), "-B", "-s", "-X", "utf8", os.path.join(TESTS, "test_reel.py"), c], env=env, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, creationflags=0x08000000)) for c in ("RekordSync", "Lancements", "Detection", "Serato", "Portable")]
        resultat = {}
        for classe, p in lances:
            sortie = p.communicate(timeout=600)[0].decode("utf-8", "replace")
            fait = re.search(r"Ran (\d+) tests? .*\n\s*\nOK\s", sortie)
            exiger(p.returncode == 0 and fait, f"{classe} : {sortie[-5000:]}")
            resultat[classe] = int(fait[1])
        return resultat

    def logiciels_ouverts(self):
        """Vraie liste des programmes de Windows, sans aucun réglage d'essai."""
        code = ("import sys,json;sys.path[:0]=[sys.argv[1],sys.argv[2],sys.argv[2]+r'\\modules']\n"
                "from lbr_qt.protection.regles import exiger_fermes, Refus\n"
                "import rekord_engine as E\n"
                "r={}\n"
                "for l in ('Rekordbox','Serato'):\n"
                " try: exiger_fermes((l,)); r[l]='ferme'\n"
                " except Refus as e: r[l]=e.code\n"
                "r['moteur']=E.is_running()\n"
                "print(json.dumps(r))")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("LBR_", "PYTHON"))} | {"APPDATA": self.dossier, "LOCALAPPDATA": self.dossier}

        def etat():
            r = subprocess.run([self.python, "-I", "-B", "-c", code, self.app, os.path.join(self.paquet, "_internal", "app", "Sources_application")], capture_output=True, text=True, env=env)
            exiger(r.returncode == 0, r.stderr[-2000:])
            return json.loads(r.stdout)
        vus = {"aucun": etat()}
        exiger((vus["aucun"]["Rekordbox"], vus["aucun"]["Serato"]) == ("ferme", "ferme"), f"un vrai logiciel DJ est ouvert : {vus['aucun']}")
        for nom, attendu in (("rekordbox.exe", ("logiciel_ouvert", "ferme")), ("Serato DJ Pro.exe", ("ferme", "logiciel_ouvert")),
                             ("Serato DJ Lite.exe", ("ferme", "logiciel_ouvert")), ("rekordboxAgent.exe", ("ferme", "ferme"))):
            faux = os.path.join(self.dossier, nom)
            shutil.copyfile(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), faux)
            p = subprocess.Popen([faux, "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
            try:
                time.sleep(0.5)
                exiger(p.poll() is None, "le faux programme ne reste pas ouvert")
                vus[nom] = etat()
                exiger((vus[nom]["Rekordbox"], vus[nom]["Serato"]) == attendu, f"{nom} : {vus[nom]}")
                exiger(nom != "rekordbox.exe" or vus[nom]["moteur"], "le moteur historique ne voit pas Rekordbox")
            finally:
                p.kill()
                p.wait()
                os.remove(faux)
        return vus

    def antivirus(self):
        """Microsoft Defender, tel qu'il est réglé sur ce PC, sur le ZIP et sur le dossier extrait. Une analyse sautée compte comme un échec."""
        ps = lambda c: subprocess.run(["powershell", "-NoProfile", "-Command", c], capture_output=True, text=True, encoding="oem", errors="replace").stdout
        etat = json.loads(ps("Get-MpComputerStatus | Select-Object AMRunningMode,AntivirusEnabled,AntivirusSignatureVersion,"
                             "@{n='Age';e={((Get-Date)-$_.AntivirusSignatureLastUpdated).TotalDays}} | ConvertTo-Json"))
        exiger(etat["AntivirusEnabled"] and etat["AMRunningMode"] == "Normal" and etat["Age"] < 2, f"Defender inactif ou signatures anciennes : {etat}")
        outil = os.path.join(os.environ["ProgramFiles"], "Windows Defender", "MpCmdRun.exe")
        for cible in (self.zip, self.paquet):
            r = subprocess.run([outil, "-Scan", "-ScanType", "3", "-File", cible, "-DisableRemediation"], capture_output=True, text=True, encoding="oem", errors="replace")
            exiger(r.returncode == 0 and "skipped" not in (r.stdout + r.stderr).lower() and re.search(r"found no threats", r.stdout),
                   f"Defender, {os.path.basename(cible)} : code {r.returncode} {r.stdout[-600:]}")
        return {"signatures": etat["AntivirusSignatureVersion"], "zip": "aucune menace", "dossier_extrait": "aucune menace"}

    def intact(self):
        """Après tous les essais, le programme livré n'a pas changé : rien ne s'écrit dans son dossier."""
        apres = {os.path.relpath(c, self.paquet): sha256(c) for c in portable31.fichiers(self.paquet)}
        apres.pop("SHA256_FICHIERS.txt")
        exiger(apres == self.empreintes, "fichiers changés : " + ", ".join(sorted(c for c in {*apres, *self.empreintes} if apres.get(c) != self.empreintes.get(c))[:10]))
        return {"fichiers": len(apres)}


ETAPES = ("integrite", "contenu", "explorateur", "demarrage", "parcours", "conditions_reelles", "logiciels_ouverts", "antivirus", "intact")


def main(zip_, dossier):
    controle, lignes = Controle(os.path.abspath(zip_), os.path.abspath(dossier)), []
    for nom in ETAPES:
        debut = time.perf_counter()
        try:
            etat, detail = "réussi", getattr(controle, nom)()
        except Exception as erreur:
            etat, detail = "échec", f"{type(erreur).__name__} : {erreur}"
        lignes.append({"etape": nom, "etat": etat, "secondes": round(time.perf_counter() - debut, 1), "detail": detail})
        print(etat.upper(), nom, detail, flush=True)
        if etat != "réussi" and nom == "integrite":
            break
    with open(os.path.join(dossier, "controle.json"), "w", encoding="utf-8") as flux:
        json.dump({"zip": zip_, "sha256": sha256(zip_), "etapes": lignes}, flux, ensure_ascii=False, indent=1)
    return int(len(lignes) != len(ETAPES) or any(x["etat"] != "réussi" for x in lignes))


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
