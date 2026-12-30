"""P31 — pilote l'application réelle, sans la modifier, dans un processus confiné.

argv[1] : configuration JSON. Résultat : phases.json (instants, battements, vérifications).
Les seuls remplacements concernent l'environnement extérieur, comme dans les tests historiques :
détection de `_Serato_` limitée au dossier fictif, dialogues validés sans clic, rbsync absent.
"""
import json
import os
import sys
import time
import traceback

import verrou

if not verrou.actif():
    sys.exit("Pilote refusé : verrou de production absent")
with open(sys.argv[1], encoding="utf-8") as _f:
    C = json.load(_f)
sys.path[:0] = [C["sources"], os.path.join(C["sources"], "modules")]
os.environ["LBR_UI_SCALE"] = str(C.get("echelle", 1))
horloge = time.perf_counter


def ecrire_json(nom, valeur):
    with open(nom + ".tmp", "w", encoding="utf-8") as flux:
        json.dump(valeur, flux, ensure_ascii=False)
    os.replace(nom + ".tmp", nom)


def preparer_profil():
    """Réglages fictifs, aux emplacements que la 3.0.1 lit à son démarrage."""
    reglages = {"music": C["musique"], "xml": C["xml"], "serato": C["serato"], "theme": "sombre"}
    for base, nom, contenu in ((os.environ["APPDATA"], "interface.json", reglages),
                               (os.path.join(os.environ["LOCALAPPDATA"]), os.path.join("workspace", "config.json"), {"roots": [C["musique"]]})):
        chemin = os.path.join(base, C.get("profil", "LBR-DJ-Library-Manager-Candidates"), nom)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as flux:
            json.dump(contenu, flux)


class Banc:
    CALME = 0.25

    def __init__(self):
        self.erreurs, self.phases, self.battements, self.verifs = [], [], [], {}
        self.dialogues, self.actions = [], {}
        preparer_profil()
        import rekordbox_serato_v1_4 as se
        import rekordsync_v5_0_6 as rb5
        import studio_dialogs
        from pathlib import Path
        se.find_serato_roots = lambda: [Path(C["serato"])]
        rb5.rbsync_python = lambda: None

        def dialogue(_soi, titre, message, **k):
            self.dialogues.append([titre, str(message)[:300]])
            return (k.get("choices") or (("", None),))[-1][1]
        studio_dialogs.StudioDialogs.show = dialogue
        from LBR_DJ_Library_Manager_FINAL import LBRManager
        debut = horloge()
        self.app = app = LBRManager()
        app.report_callback_exception = lambda *a: self.erreurs.append("".join(traceback.format_exception(*a))[-1500:])
        app.report_task_error = lambda *a: self.erreurs.append(" / ".join(map(str, a))[-1500:])
        self.plans = []                               # aperçus confirmés sans fenêtre, comme dans les tests historiques
        app.workspace.confirm_plan = lambda plan: self.plans.append(len(plan.get("changes", []))) or True
        app.update()
        self.phase("S1_premier_affichage", debut, horloge())
        self.debut = debut
        self.battre()

    # -- sonde interne : voit l'attente du verrou Python (GIL) et les rappels trop longs
    def battre(self):
        self.battements.append(horloge())
        self.app.after(10, self.battre)

    def phase(self, nom, debut, fin, **plus):
        self.phases.append({"nom": nom, "debut": debut, "fin": fin, **plus})

    def occupe(self):
        h = self.app.hub
        return h.busy or not h.messages.empty() or bool(h.deferred)

    # -- déroulement dans la vraie boucle Tk : chaque scénario est un générateur de conditions
    def demarrer(self, scenario):
        self.scenario, self.condition, self.limite = scenario, None, 0
        self.app.after(10, self.pas)

    def pas(self):
        try:
            if self.condition is not None and not self.condition():
                if horloge() > self.limite:
                    raise TimeoutError("Attente dépassée : " + self.libelle)
            else:
                self.libelle, self.condition, delai = next(self.scenario)
                self.limite = horloge() + delai
        except StopIteration:
            return self.terminer()
        except Exception:
            self.erreurs.append(traceback.format_exc()[-2000:])
            return self.terminer()
        self.app.after(10, self.pas)

    def calme(self, pret=lambda: True):
        """Vrai quand l'application est inactive depuis CALME s ; self.fin garde le début du calme."""
        etat = {"depuis": None}

        def test():
            if self.occupe() or not pret():
                etat["depuis"] = None
                return False
            etat["depuis"] = etat["depuis"] or horloge()
            self.fin = etat["depuis"]
            return horloge() - etat["depuis"] >= self.CALME
        return test

    def mesurer(self, nom, action, pret=lambda: True, naviguer=False, **plus):
        yield "avant " + nom, self.calme(), 120
        debut = horloge()
        if naviguer:
            self.navigation(nom, debut)
        action()
        yield nom, self.calme(pret), C["delai_tache"]
        self._naviguer = False
        self.phase(nom, debut, self.fin, **plus)

    def navigation(self, nom, _debut):
        self._naviguer, pages = True, list(self.app.nav)
        durees = self.actions.setdefault("S12_navigation_pendant_" + nom, [])

        def suivante(i=0):
            if not self._naviguer:
                return
            t = horloge()
            self.app.show_page(pages[i % len(pages)])
            self.app.update_idletasks()
            durees.append(round((horloge() - t) * 1000, 3))
            self.app.after(250, suivante, i + 1)
        self.app.after(1, suivante)

    def action(self, nom, fait, pret=lambda: True):
        """Une action utilisateur : de la demande jusqu'à la fin de l'affichage."""
        yield "avant " + nom, self.calme(), 120
        debut = horloge()
        fait()
        yield nom, self.calme(pret), C["delai_tache"]
        self.app.update_idletasks()
        self.actions.setdefault(nom, []).append(round((self.fin - debut) * 1000, 3))
        self.phase(nom, debut, self.fin)

    def terminer(self):
        ecrire_json("phases.json", {"phases": self.phases, "battements": self.battements, "actions": self.actions,
                                    "verifs": self.verifs, "erreurs": self.erreurs, "dialogues": self.dialogues[-40:], "plans": self.plans,
                                    "reperes": {p["nom"]: p["fin"] for p in self.phases[:2]}, **self.complement()})
        self.fermer()

    def complement(self):
        return {"journal": self.app.workspace.journal.list(1000)}

    def fermer(self):
        self.app.hub.shutdown()
        self.app.destroy()

    # ---------------------------------------------------------------- scénarios
    def derouler(self):
        app, w = self.app, self.app.workspace
        choisis = C["scenarios"]
        yield "accueil", lambda: self.app.dashboard._built, 120
        yield "démarrage", self.calme(), 120
        self.phase("S1_demarrage_complet", self.debut, self.fin)
        ecrire_json("pret.json", {"fenetre": int(app.wm_frame(), 16), "t": horloge()})
        yield "sonde externe", lambda: os.path.exists("sonde.ok"), 30
        t = horloge()
        yield "repos", lambda: horloge() - t > C["repos_controle_s"], 3600
        self.phase("S0_controle_repos", t, horloge())
        for nom in choisis:
            yield from getattr(self, nom)(app, w)
        yield "fin", self.calme(), 120

    def page(self, cle, pret=lambda: True):
        yield from self.mesurer("ouverture_" + cle, lambda: self.app.show_page(cle), pret)

    def S2(self, app, w):
        yield from self.page("Serato", lambda: bool(app.apps.get("Serato") and app.apps["Serato"].playlists))
        avant, t = len(w.journal.list(1000)), horloge()
        yield "repos avec surveillance XML", lambda: horloge() - t > C["repos_s"], C["repos_s"] + 60
        self.phase("S2_repos_surveillance_xml", t, horloge())
        self.verifs["S2_lignes_journal"] = len(w.journal.list(1000)) - avant

    def S3(self, app, w):
        yield from self.page("Bibliotheque")
        bib = app.spaces["Bibliotheque"]
        bib.show_section("roots")
        yield from self.mesurer("S3_indexation_initiale", bib.index, naviguer=C.get("naviguer", False))
        app.show_page("Bibliotheque")
        yield from self.mesurer("S4_reindexation_sans_changement", bib.index)
        self.verifs["S3_morceaux_indexes"] = w.catalogue.overview()["tracks"] if "tracks" in w.catalogue.overview() else w.catalogue.stats()

    def S5(self, app, w):
        yield from self.page("TagStudio")
        a = app.apps["TagStudio"]
        a.folder = C["musique"]
        for nom in ("S5_analyse_tags", "S5_seconde_analyse"):
            anciennes = a.rows
            yield from self.mesurer(nom, a.refresh, lambda: a.rows is not anciennes and len(a._rendered_rows) == len(a.rows) > 0,
                                    naviguer=C.get("naviguer", False))
            app.show_page("TagStudio")
        self.verifs["S5_morceaux"] = len(a.rows)

    def S6(self, app, w):
        if "TagStudio" not in app.apps or not app.apps["TagStudio"].rows:
            yield from self.S5(app, w)
        app.show_page("TagStudio")
        a = app.apps["TagStudio"]
        for i in range(C["repetitions_actions"]):
            yield from self.action("S6_tri", lambda: a.sort_by(("title", "bpm", "artist")[i % 3]))
            texte = ("nuit", "", "réunion 0", "")[i % 4]
            yield from self.action("S6_recherche", lambda: a.search.set(texte), lambda: a._populate_job is None)
            yield from self.action("S6_tout_selectionner", lambda: a.tree.selection_set(a.tree.get_children()))
            premier = a.tree.get_children()[0]
            yield from self.action("S6_selection_un", lambda: a.tree.selection_set(premier))

            def editer():
                a.pending.setdefault(premier, {})["title"] = f"Édition {i}"
                a.populate()
            yield from self.action("S6_edition_cellule", editer)
            yield from self.action("S6_defilement", lambda: a.tree.yview_moveto((i % 10) / 10))
        a.pending.clear()
        a.populate()

    def S7(self, app, w):
        yield from self.page("MusicGenre")
        a = app.apps["MusicGenre"]
        a.folder, a.mode = C["ecriture"], "music"
        a.path.set(C["ecriture"])
        a.year.set("2026")
        yield from self.mesurer("S7_analyse_genres", a.scan)
        self.verifs["S7_a_modifier"] = sum(r[5] == "À modifier" for r in a.rows)
        yield from self.mesurer("S7_application_genres", a.apply)
        self.verifs["S7_restant"] = sum(r[5] == "À modifier" for r in a.rows)

    def S8(self, app, w):
        a = app.apps.get("Serato")
        yield from self.page("Serato", lambda: bool(app.apps.get("Serato") and app.apps["Serato"].playlists))
        a = app.apps["Serato"]
        yield from self.mesurer("S8_chargement_xml", a.load_xml, naviguer=C.get("naviguer", False))
        app.show_page("Serato")
        yield from self.mesurer("S8_comparaison_playlists", a.refresh_statuses)
        self.verifs["S8_playlists"] = len(a.playlists)

    def S9(self, app, w):
        if "Serato" not in app.apps:
            yield from self.S8(app, w)
        a = app.apps["Serato"]
        self.verifs["S9_dossier_serato_fictif"] = os.path.normcase(a.serato_path.get()) == os.path.normcase(C["serato"])
        if not self.verifs["S9_dossier_serato_fictif"]:
            raise RuntimeError("Dossier Serato inattendu : arrêt avant écriture")
        yield from self.mesurer("S9_synchronisation_serato", a.run_sync)
        yield from self.mesurer("S9_synchronisation_identique", a.run_sync)
        self.verifs["S9_crates"] = sum(n.endswith(".crate") for n in os.listdir(os.path.join(C["serato"], "Subcrates")))

    def S11(self, app, w):
        yield from self.page("TagStudio")
        a = app.apps["TagStudio"]
        a.folder, anciennes = C["ecriture"], a.rows
        yield from self.mesurer("S11_lecture", a.refresh, lambda: a.rows is not anciennes and len(a._rendered_rows) == len(a.rows) > 0)
        for p in a.rows:
            a.pending[p] = {"title": "P31 écriture protégée"}
        nombre = len(a.pending)
        yield from self.mesurer("S11_ecriture_protegee", a.save, lambda: not a.pending, fichiers=nombre)
        self.verifs["S11_ecrits"] = sum(r["title"] == "P31 écriture protégée" for r in a.rows.values())
        self.verifs["S11_attendus"] = nombre

    def S13(self, app, w):
        yield from self.page("Bibliotheque")
        bib = app.spaces["Bibliotheque"]
        bib.show_section("roots")
        yield "avant annulation", self.calme(), 120
        bib.index()
        t = horloge()
        yield "début indexation", lambda: horloge() - t > C["avant_annulation_s"] or not app.hub.busy, 60
        self.verifs["S13_tache_encore_active"] = bool(app.hub.busy)
        debut = horloge()
        w.cancel.set()
        app.close()                                   # la 3.0.1 refuse de se fermer pendant une tâche
        self.verifs["S13_fermeture_refusee"] = bool(app.winfo_exists()) and any(t == "Traitement en cours" for t, _ in self.dialogues)
        yield "annulation", self.calme(), C["delai_tache"]
        self.phase("S13_annulation_indexation", debut, self.fin)


if __name__ == "__main__":
    banc = Banc()
    banc.demarrer(banc.derouler())
    banc.app.mainloop()
    sys.exit(1 if banc.erreurs else 0)
