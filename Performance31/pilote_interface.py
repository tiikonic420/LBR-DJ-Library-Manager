"""P31 — même déroulé pour les deux interfaces : Tkinter (3.0.1) et Qt (3.1), sur les mêmes morceaux en mémoire.

argv[1] : configuration JSON ; « moteur » vaut tk ou qt. Aucun fichier musical n'est lu ni créé : seul l'affichage
est comparé. Les deux pilotes partagent la boucle, les sondes et les points de mesure de pilote_app.Banc.
"""
import hashlib
import os
import sys
import threading

from pilote_app import C, Banc, ecrire_json, horloge

RECHERCHES = ("nuit", "réunion", "AFRO", "zzzz", "")
TRIS = ("titre", "artiste", "album", "bpm")   # bpm en dernier : la 3.0.1 le trie comme du texte, Qt comme un nombre
TAILLES = [(1440 - 20 * i, 900 - 12 * i) for i in range(1, 21)]


class Commun(Banc):
    """Scénarios. Chaque action est chronométrée de la demande à la fin de l'affichage."""

    def mesurer_action(self, nom, fait, pret=lambda: True):
        debut = horloge()
        fait()
        self.peindre()
        if self.occupe() or not pret():
            yield nom, lambda: not self.occupe() and pret(), C["delai_tache"]
            self.peindre()
        self.actions.setdefault(nom, []).append(round((horloge() - debut) * 1000, 3))

    def phase(self, nom, debut, fin, **plus):
        super().phase(nom, debut, fin, **plus)
        print(nom, round(fin - debut, 3), flush=True)          # situe un essai interrompu

    def serie(self, nom, etapes):
        """Suite d'actions formant une phase ; une respiration de 10 ms entre deux, comme une main très rapide."""
        yield "avant " + nom, self.calme(), 120
        debut = horloge()
        for fait, *pret in etapes:
            yield from self.mesurer_action(nom, fait, *pret)
            yield "respiration", lambda: True, 5
        self.phase(nom, debut, horloge())

    def derouler(self):
        n = C["repetitions"]
        yield "démarrage", self.calme(self.accueil_pret), 120
        self.phase("S1_demarrage_complet", self.debut, self.fin)
        ecrire_json("pret.json", {"fenetre": self.identifiant(), "t": horloge()})
        yield "sonde externe", lambda: os.path.exists("sonde.ok"), 30
        yield from self.attente("I0_repos_initial", C["repos_s"])
        pages = self.pages_a_visiter()
        yield from self.serie("I1_premiere_visite", [(lambda c=c: self.aller(c),) for c in pages])
        self.aller("TagStudio")
        yield "avant chargement", self.calme(), 120
        self.preparer_chargement()
        yield from self.mesurer("I2_chargement", self.charger, lambda: self.affiches() == C["nombre"])
        yield from self.serie("I3_navigation", [(lambda c=c: self.aller(c),) for c in pages * n])
        self.aller("TagStudio")
        self.verifs["tris"], self.verifs["recherches"] = [], []
        for _ in range(n):
            for champ in TRIS:
                yield from self.serie("I4_tri", [(lambda: self.trier(champ),)])
                if champ != "bpm":
                    self.verifs["tris"].append(self.premiere_ligne())
            for texte in RECHERCHES:
                yield from self.serie("I5_recherche", [(lambda: self.chercher(texte), self.recherche_affichee)])
                self.verifs["recherches"].append(self.affiches())
        yield from self.serie("I6_defilement", [(lambda: self.defiler(3),)] * (40 * n))
        yield from self.serie("I6_defilement_saut", [(lambda i=i: self.sauter(i / 10),) for i in range(1, 11)])
        yield from self.serie("I7_selection", [(lambda i=i: self.choisir(i),) for i in range(10 * n)])
        yield from self.serie("I7_tout_selectionner", [(self.tout_choisir,), (lambda: self.choisir(0),)])
        for cle in ("Accueil", "TagStudio"):
            self.aller(cle)
            yield from self.serie("I8_redimensionnement_" + cle, [(lambda t=t: self.redimensionner(*t),) for t in (TAILLES + TAILLES[::-1])[:C["pas_taille"]] * n])
        yield "avant charge", self.calme(), 120
        self.charge(True)
        yield "charge démarrée", self.charge_active, 30
        yield from self.serie_sous_charge(pages)
        self.verifs["charge_encore_active"] = bool(self.charge_active())
        self.charge(False)
        yield from self.attente("I10_repos_final", C["repos_s"])

    def serie_sous_charge(self, pages):
        """Navigation pendant un calcul long : la même charge, exécutée selon l'architecture de chaque version."""
        nom, debut = "I9_navigation_sous_charge", horloge()
        for i in range(C["pas_sous_charge"]):
            yield from self.mesurer_sans_attente(nom, lambda: self.aller(pages[i % len(pages)]))
            t = horloge()
            yield "respiration", lambda: horloge() - t > 0.05, 5
        self.phase(nom, debut, horloge())

    def mesurer_sans_attente(self, nom, fait):
        debut = horloge()
        fait()
        self.peindre()
        self.actions.setdefault(nom, []).append(round((horloge() - debut) * 1000, 3))
        yield nom, lambda: True, 5

    def attente(self, nom, secondes):
        yield "avant " + nom, self.calme(), 120
        t = horloge()
        yield nom, lambda: horloge() - t > secondes, secondes + 60
        self.phase(nom, t, horloge())


class Tk(Commun):
    DOSSIER = os.path.abspath("musique-fictive")      # n'existe pas : seules des lignes en mémoire sont affichées
    CHAMPS = {"titre": "title", "artiste": "artist", "bpm": "bpm", "album": "album"}

    def accueil_pret(self):
        return self.app.dashboard._built

    def identifiant(self):
        return int(self.app.wm_frame(), 16)

    def peindre(self):
        """Événements de fenêtre et affichage, sans les minuteurs : `update()` enchaînerait les redessins différés
        de l'Accueil sans jamais finir. Ces redessins restent visibles dans les battements et la sonde externe."""
        limite = horloge() + 5
        while self.app.tk.dooneevent(2 | 4 | 32) and horloge() < limite:
            pass

    def pages_a_visiter(self):
        return list(self.app.nav)

    def aller(self, cle):
        self.app.show_page(cle)

    @property
    def tag(self):
        return self.app.apps["TagStudio"]

    def preparer_chargement(self):
        import generateur
        self.tag.folder, self.lignes = self.DOSSIER, {}
        for i in range(C["nombre"]):
            f = generateur.fiche("P31-1", i)
            chemin = os.path.join(self.DOSSIER, f["chemin"])
            self.lignes[chemin] = {"title": f["titre"], "artist": f["artiste"], "album": f["album"], "genre": f["genre"], "date": f["annee"],
                                   "track": str(f["piste"]), "bpm": str(f["bpm"]), "key": f["tonalite"], "comment": "", "file": os.path.basename(chemin),
                                   "path": chemin, "serato": "", "rekordbox": ""}

    def charger(self):
        self.tag.events.put(("loaded", self.lignes))  # le chemin qu'emprunte une vraie analyse terminée
        self.tag.consume_events()

    def affiches(self):
        return len(self.tag.tree.get_children())

    def premiere_ligne(self):
        return self.tag.rows[self.tag.tree.get_children()[0]]["file"]

    def trier(self, champ):
        self.tag.sort_by(self.CHAMPS[champ])

    def chercher(self, texte):
        self.tag.search.set(texte)

    def recherche_affichee(self):
        return self.tag._populate_job is None

    def defiler(self, lignes):
        self.tag.tree.yview_scroll(lignes, "units")

    def sauter(self, part):
        self.tag.tree.yview_moveto(part)

    def choisir(self, ligne):
        a = self.tag.tree
        a.selection_set(a.get_children()[ligne])

    def tout_choisir(self):
        self.tag.tree.selection_set(self.tag.tree.get_children())

    def redimensionner(self, largeur, hauteur):
        self.app.geometry(f"{largeur}x{hauteur}")

    def charge(self, active):
        if active:                                    # la 3.0.1 analyse dans un fil du même processus
            self.arret = threading.Event()

            def calculer():
                i = 0
                while not self.arret.is_set():
                    empreinte, i = str(i).encode(), i + 1
                    for _ in range(150):
                        empreinte = hashlib.sha256(empreinte * 20).digest()
            self.fil = threading.Thread(target=calculer, daemon=True)
            self.fil.start()
        else:
            self.arret.set()
            self.fil.join(5)

    def charge_active(self):
        return self.fil.is_alive()


class Boucle:
    """Même appel que Tk : `after(délai, fonction, arguments)`."""

    def __init__(self):
        from PySide6.QtCore import QTimer             # précis sous 2 s
        self.minuteur = QTimer

    def after(self, delai, fonction, *arguments):
        self.minuteur.singleShot(delai, lambda: fonction(*arguments))


class Qt(Commun):
    def __init__(self):
        self.erreurs, self.phases, self.battements, self.verifs = [], [], [], {}
        self.dialogues, self.actions, self.plans = [], {}, []
        import traceback

        def noter(*e):
            texte = "".join(traceback.format_exception(*e))[-1500:]
            self.erreurs.append(texte)
            print(texte, flush=True)
        sys.excepthook = noter
        from lbr_qt.ui.app import ouvrir, preparer
        self.debut = horloge()
        self.application = preparer()
        self.fenetre = ouvrir("sombre", 1440, 900)
        self.app = Boucle()
        self.peindre()
        self.phase("S1_premier_affichage", self.debut, horloge())
        self.battre()

    def occupe(self):
        """Les lectures qu'une page demande au service à son ouverture n'occupent pas l'interface : la page est déjà affichée et utilisable.
        Leur effet éventuel sur la fluidité est vu par les battements, mesurés tout du long."""
        tache = self.fenetre.coordinateur.tache
        return bool(tache and tache.demande is None) and not getattr(self, "en_charge", False)

    def complement(self):
        return {}

    def fermer(self):
        self.fenetre.close()
        self.application.exit(1 if self.erreurs else 0)

    def accueil_pret(self):
        return True

    def identifiant(self):
        return int(self.fenetre.winId())

    def peindre(self):
        self.application.processEvents()

    def pages_a_visiter(self):
        return list(self.fenetre.navigation)

    def aller(self, cle):
        self.fenetre.aller(cle)

    @property
    def tableau(self):
        return self.fenetre.pages["TagStudio"].tableau

    def preparer_chargement(self):
        pass

    def charger(self):
        self.fenetre.coordinateur.des_que_libre("mesure", lambda: self.fenetre.donnees.charger(C["nombre"]))

    def affiches(self):
        return len(self.tableau.modele.vue)

    def premiere_ligne(self):
        return self.tableau.modele.index(0, 0).data()

    def trier(self, champ):
        m = self.tableau.modele
        m.descendant = True                           # toujours croissant, comme la 3.0.1
        self.tableau.trier([c[0] for c in m.colonnes].index(champ))
        if m.descendant:
            raise RuntimeError("Sens de tri inattendu")

    def chercher(self, texte):
        self.fenetre.pages["TagStudio"].recherche.setText(texte)

    def recherche_affichee(self):
        return True

    def defiler(self, lignes):
        barre = self.tableau.verticalScrollBar()
        barre.setValue(barre.value() + lignes * self.tableau.verticalHeader().defaultSectionSize())

    def sauter(self, part):
        barre = self.tableau.verticalScrollBar()
        barre.setValue(round(part * barre.maximum()))

    def choisir(self, ligne):
        self.tableau.selectRow(ligne)

    def tout_choisir(self):
        self.tableau.selectAll()

    def redimensionner(self, largeur, hauteur):
        self.fenetre.resize(largeur, hauteur)

    def charge(self, active):
        self.en_charge = active
        if active:                                    # la 3.1 calcule dans un autre processus et affiche en direct
            self.relancer = True
            self._relance()
        else:
            self.relancer = False
            self.fenetre.coordinateur.change.disconnect(self._relance)
            self.fenetre.coordinateur.annuler()

    def _relance(self):
        if self.relancer and not self.fenetre.coordinateur.tache:
            if not getattr(self, "relie", False):
                self.relie = True
                self.fenetre.coordinateur.change.connect(self._relance)
            self.fenetre.donnees.occuper()

    def charge_active(self):
        return self.fenetre.coordinateur.tache


if __name__ == "__main__":
    banc = {"tk": Tk, "qt": Qt}[C["moteur"]]()
    banc.demarrer(banc.derouler())
    if C["moteur"] == "tk":
        banc.app.mainloop()
        sys.exit(1 if banc.erreurs else 0)
    sys.exit(banc.application.exec())
