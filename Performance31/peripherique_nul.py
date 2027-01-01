"""P31 — le périphérique « nul » dans le conteneur du banc.

Windows 11 accorde « nul » aux conteneurs ; Windows Server 2025 le leur refuse. Le logiciel livré, lui, ne tourne jamais dans un conteneur.

Aucun droit n'est ajouté, ni au conteneur, ni à « nul ». Si Windows refuse « nul », et seulement alors, trois fichiers vides du dossier temporaire de l'essai le
remplacent ; Windows les efface à la fin du processus. Ils sont ouverts une seule fois, ici, avant que les gardes du banc et du logiciel soient posées : ouvrir
« nul » plus tard ne crée aucun fichier, donc aucune garde n'a d'exception à faire. Elles voient toujours la demande d'ouverture de « nul ».

* lecture : un fichier que personne ne peut écrire, donc toujours vide ;       * écriture : un fichier que personne ne peut lire ;
* lecture et écriture ensemble : un troisième. Seule différence avec « nul » : revenir en arrière permet d'y relire ce qui vient d'y être écrit.

Rien d'autre n'est intercepté : tout autre chemin, tout autre refus et toute autre erreur restent ceux de Windows."""
import builtins
import io
import os
import sys


def est_nul(chemin):
    return isinstance(chemin, (str, bytes)) and os.fsdecode(chemin).lower() == os.devnull


def installer(sonde=os.open):
    """Vrai si « nul » a été remplacé. `sonde` ne sert qu'aux tests : elle imite le refus là où Windows accorde « nul »."""
    try:
        os.close(sonde(os.devnull, os.O_RDWR))
        return False
    except PermissionError:                                   # seul ce refus est traité ; toute autre erreur arrête le processus
        import processus_windows
        if not processus_windows.en_conteneur():
            raise
    ouvrir, ouvrir_fd = io.open, os.open
    vides = {acces: ouvrir_fd(os.path.join(os.environ["TEMP"], f"nul-{os.getpid()}-{acces}"), acces | os.O_CREAT | os.O_EXCL | os.O_TEMPORARY | os.O_BINARY | os.O_NOINHERIT, 0o600)
             for acces in (os.O_RDONLY, os.O_WRONLY, os.O_RDWR)}

    def vide(_chemin, drapeaux):
        return os.dup(vides[drapeaux & (os.O_WRONLY | os.O_RDWR)])

    def open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
        return ouvrir(file, mode, buffering, encoding, errors, newline, closefd, vide if opener is None and est_nul(file) else opener)

    def open_fd(path, flags, mode=0o777, *, dir_fd=None):
        if not est_nul(path):
            return ouvrir_fd(path, flags, mode, dir_fd=dir_fd)
        sys.audit("open", path, None, flags)                  # même événement que le vrai os.open
        return vide(path, flags)

    builtins.open = io.open = open
    os.open = open_fd
    return True
