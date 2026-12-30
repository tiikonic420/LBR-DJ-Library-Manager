"""Ouvre la 3.1 sur ton écran, dans le conteneur du banc : elle ne peut lire ni écrire aucune donnée réelle.

    python lancer.py [--theme clair|sombre] [--morceaux 5000|20000|57000|100000]
"""
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "Performance31"))
import commun


def main():
    racine = commun.preparer_banc()
    essai = commun.Essai(racine, "a", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT])
    try:
        # Dossier local court : le module Serato double la longueur des chemins dans ses sauvegardes, et Windows s'arrête à 260.
        env = {**commun.environnement_qt(), "LOCALAPPDATA": essai.chemin("l")}
        with essai.lancer(os.path.join(ICI, "lbr_qt", "__main__.py"), *sys.argv[1:], env=env) as p:
            code = p.attendre(24 * 3600)
        if code or essai.refus():
            print(essai.sortie()[-3000:], essai.refus())
        return code
    finally:
        essai.supprimer()


if __name__ == "__main__":
    sys.exit(main())
