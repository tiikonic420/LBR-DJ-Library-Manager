"""Coordinateur des traitements : un processus par tâche, une seule tâche à la fois, comme dans la 3.0.1.

L'interface ne fait jamais le travail et ne peut pas être submergée par les résultats :
* un fil lit la sortie du processus et remplit une file bornée ; pleine, elle fait attendre le processus ;
* l'interface y puise pendant BUDGET secondes au plus, puis rend la main aux clics, au clavier et à l'affichage.

Une tâche protégée passe par `protection/service.py`. Elle n'est jamais tuée : une écriture commencée va à son terme, et
« Annuler » demande l'arrêt au prochain point sûr.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

PAQUET = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DONNEES = {"lot", "dossiers", "resume", "rangs", "recommencer"}      # messages remis à la page, au fil de l'opération
TRAVAILLEUR = os.path.join(PAQUET, "services", "travailleur.py")
PROTECTION = os.path.join(PAQUET, "protection", "service.py")
LECTEUR = os.path.join(PAQUET, "protection", "lecteur.py")
BUDGET = 0.006
PAUSE_MS = 4
ANNULEE = {"cancelled", "annulee"}


class Tache(QObject):
    disponible = Signal()

    def __init__(self, titre, arguments, sur_message, sur_fin, demande=None):
        super().__init__()
        self.demande, self.resultat, self.annulable, self.arret_demande = demande, None, True, False
        self.titre, self.sur_message, self.sur_fin = titre, sur_message, sur_fin
        self.debut, self.etat, self.detail, self.fait, self.total = datetime.now(), "En cours", "", 0, 0
        self.phase, self.raison = titre, None
        self.file, self.arret, self.annonce = queue.Queue(maxsize=8), threading.Event(), False
        programme = TRAVAILLEUR if demande is None else PROTECTION
        self.commande = [sys.executable, "-s", "-B", "-X", "utf8", programme, *map(str, arguments)]
        self.processus, self.verrou = None, threading.Lock()
        self.lecteur = threading.Thread(target=self._lire, name="LBR-lecture", daemon=True)

    def _demarrer(self):
        """Dans le fil de lecture : créer un processus prend une vingtaine de millisecondes."""
        with self.verrou:
            if not self.arret.is_set():
                # Priorité inférieure à la normale : l'interface passe toujours avant le calcul.
                self.processus = subprocess.Popen(self.commande, stdin=subprocess.DEVNULL if self.demande is None else subprocess.PIPE,
                                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=0x08000000 | 0x4000)
                if self.demande is not None:
                    self.processus.stdin.write(json.dumps(self.demande, ensure_ascii=False).encode() + b"\n"
                                               + (b"annuler\n" if self.arret_demande else b""))
                    self.processus.stdin.flush()
        return self.processus

    def _lire(self):
        fini = False
        try:
            if not self._demarrer():
                return
        except OSError as erreur:
            self._deposer({"t": "erreur", "message": str(erreur)})
            return
        # Les moteurs peuvent être bavards : cette sortie doit être vidée au fur et à mesure, sinon ils se bloquent.
        fin_erreurs = deque(maxlen=20)
        vidange = threading.Thread(target=lambda: fin_erreurs.extend(self.processus.stderr), name="LBR-erreurs", daemon=True)
        vidange.start()
        for ligne in self.processus.stdout:
            message = json.loads(ligne)
            fini = message["t"] == "fin"
            if not self._deposer(message):
                break
        self.processus.wait()
        vidange.join(2)
        erreurs = b"".join(fin_erreurs).decode("utf-8", "replace").strip()
        if not fini:
            self._deposer({"t": "erreur", "message": erreurs.splitlines()[-1] if erreurs else "Traitement interrompu."})

    def _deposer(self, message):
        while not self.arret.is_set():
            try:
                self.file.put(message, timeout=0.1)
            except queue.Full:
                continue
            if not self.annonce:
                self.annonce = True
                self.disponible.emit()
            return True
        return False

    def demander_arret(self):
        """Tâche protégée : une ligne suffit, le service choisit le moment."""
        with self.verrou:
            deja, self.arret_demande = self.arret_demande, True
            if self.processus and not deja:            # sinon la demande part avec la première ligne
                try:
                    self.processus.stdin.write(b"annuler\n")
                    self.processus.stdin.flush()
                except OSError:                       # déjà terminé
                    pass

    def arreter(self):
        with self.verrou:                             # jamais entre la demande de création et le processus créé
            self.arret.set()
            if self.processus and self.demande is None:
                self.processus.kill()
        self.lecteur.join(2)
        if self.processus:
            for flux in (self.processus.stdin, self.processus.stdout, self.processus.stderr):
                if flux:
                    try:
                        flux.close()
                    except OSError:
                        pass


class Coordinateur(QObject):
    change = Signal()          # début, fin ou annulation
    avance = Signal(int, int)
    phase = Signal(str)        # étape d'une tâche protégée

    def __init__(self):
        super().__init__()
        self.tache, self.historique, self.attente = None, [], {}
        self._minuteur = QTimer(self, singleShot=True, interval=PAUSE_MS)     # actif seulement si la file n'est pas vide
        self._minuteur.timeout.connect(self._puiser)

    def proteger(self, titre, demande, sur_resultat, sur_message=None):
        """Opération du service de protection. `sur_resultat` reçoit {"ok", "resultat"} ou {"ok", "code", "message", "details"}."""
        return self.lancer(titre, (), sur_message, sur_resultat, {"titre": titre, **demande})

    def des_que_libre(self, cle, action):
        """Lecture automatique d'une page : tout de suite, ou après les opérations en cours. Une nouvelle demande remplace l'ancienne."""
        self.attente.pop(cle, None)
        self.attente[cle] = action
        if not self.tache:
            QTimer.singleShot(0, self._suivante)

    def _suivante(self):
        while self.attente and not self.tache:
            self.attente.pop(next(iter(self.attente)))()

    def lancer(self, titre, arguments, sur_message, sur_fin=None, demande=None):
        """Renvoie faux si un traitement est déjà en cours : jamais deux charges simultanées."""
        if self.tache:
            return False
        self.tache = Tache(titre, arguments, sur_message, sur_fin, demande)
        self.tache.disponible.connect(self._puiser)
        self.tache.lecteur.start()
        self.change.emit()
        return True

    def _puiser(self):
        tache, limite = self.tache, time.perf_counter() + BUDGET
        while tache and tache is self.tache:
            try:
                message = tache.file.get_nowait()
            except queue.Empty:
                tache.annonce = False
                if tache.file.empty():
                    return
                continue                              # un message est arrivé entre les deux contrôles
            if message["t"] == "fin":
                r = tache.resultat
                if not r or r["ok"]:
                    return self._terminer("Terminée")
                return self._terminer("Annulée" if r["code"] in ANNULEE else "Refusée", r["message"].splitlines()[0])
            if message["t"] == "erreur":
                return self._terminer("Échec", message["message"])
            if tache.demande is not None:
                self._suivre(tache, message)
                if message["t"] in DONNEES and time.perf_counter() >= limite:
                    return self._minuteur.start()
                continue
            tache.sur_message(message)
            if "total" in message:
                tache.fait += len(message.get("lignes") or message.get("valeurs") or ())
                tache.total = message["total"]
                self.avance.emit(tache.fait, tache.total)
            if time.perf_counter() >= limite:
                return self._minuteur.start()

    def _suivre(self, tache, message):
        genre = message["t"]
        if genre == "phase":
            tache.phase = message["message"]
            self.phase.emit(tache.phase)
            self.avance.emit(0, 0)
        elif genre == "progres" and message["sur"]:
            self.avance.emit(message["fait"], message["sur"])
        elif genre == "annulable":
            tache.annulable = message["valeur"]
            self.phase.emit(tache.phase)
        elif genre == "resultat":
            tache.resultat = message
        elif genre == "raison_arret":                 # ce que le service dit d'avance, s'il devait s'arrêter net
            tache.raison = message
        elif genre in DONNEES and tache.sur_message:
            tache.sur_message(message)
            if "total" in message and message["total"]:
                tache.fait += len(message["lignes"])
                self.avance.emit(min(tache.fait, message["total"]), message["total"])

    def annuler(self):
        """Une tâche protégée s'arrête d'elle-même à son prochain point sûr, puis rend son résultat."""
        if self.tache and self.tache.demande is not None:
            self.tache.demander_arret()
            self.phase.emit("Annulation demandée : elle prend effet au prochain point sûr.")
        elif self.tache:
            self._terminer("Annulée")

    def _terminer(self, etat, detail=""):
        tache, self.tache = self.tache, None
        self._minuteur.stop()
        tache.arreter()
        tache.etat, tache.detail = etat, detail
        fin, tache.sur_fin, tache.sur_message = tache.sur_fin, None, None     # la tâche ne retient plus les pages
        self.historique.insert(0, (tache.titre, tache.debut, etat, detail))
        del self.historique[20:]
        if tache.demande is not None:                 # libérer d'abord : la suite peut lancer une autre opération
            self.change.emit()
            fin(tache.resultat or ({"ok": False, "details": {}, **tache.raison} if tache.raison else {
                "ok": False, "code": "service_arrete", "message": "Le service de protection s'est arrêté de façon inattendue. " + detail,
                "details": {}}))
        else:
            if fin:
                fin(etat)
            self.change.emit()
        tache.deleteLater()
        QTimer.singleShot(0, self._suivante)


class Lecteur(QObject):
    """Petites lectures à la sélection d'un morceau : la pochette. Un processus léger, gardé ouvert ; seule la dernière demande compte."""
    recu = Signal(str, str, str)                      # chemin, image en base 64, erreur

    def __init__(self):
        super().__init__()
        self.processus, self.demandes, self.lecteur = None, queue.SimpleQueue(), None

    def demander(self, chemin):
        self.demandes.put(chemin)
        if self.lecteur is None:
            self.lecteur = threading.Thread(target=self._servir, name="LBR-pochettes", daemon=True)
            self.lecteur.start()

    def _servir(self):
        while (chemin := self.demandes.get()) is not None:
            while not self.demandes.empty():          # seul le dernier morceau choisi est encore affiché
                chemin = self.demandes.get()
            if chemin is None:
                break
            try:
                if self.processus is None or self.processus.poll() is not None:
                    self.processus = subprocess.Popen([sys.executable, "-s", "-B", "-X", "utf8", LECTEUR], stdin=subprocess.PIPE,
                                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000 | 0x4000)
                self.processus.stdin.write(json.dumps(chemin).encode() + b"\n")
                self.processus.stdin.flush()
                r = json.loads(self.processus.stdout.readline())
                self.recu.emit(chemin, r["image"], r["erreur"])
            except (OSError, ValueError):
                self.recu.emit(chemin, "", "Pochette illisible.")
        if self.processus:
            self.processus.stdin.close()              # le lecteur s'arrête de lui-même
            try:
                self.processus.wait(3)
            except subprocess.TimeoutExpired:         # il ne fait que lire : l'arrêter est sans risque
                self.processus.kill()
            self.processus.stdout.close()

    def arreter(self):
        if self.lecteur:
            self.demandes.put(None)
            self.lecteur.join(4)
            self.lecteur = None
