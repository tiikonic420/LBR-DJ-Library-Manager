"""Manual deletion of selected backups (PERFORMANCE 3.0 RC1).

Only backups explicitly selected in « Sauvegardes et récupération » are deleted, and only
from the three locations LBR itself writes:

* RekordSync 6.0 library backups: ``<backups_root>/<AAAAMMJJ-HHMMSS-xxxxxx>``;
* the common store (Tag Studio, MusicGenre, Serato markers and crates, library tools):
  ``<store.root>/<32 hex>`` with a valid manifest;
* historical Serato archives: ``<_Serato_>/LBR_Backups/<HotCues-…|avant-restauration-…|stamp>``.

Every folder is checked again right before deletion (name, exact location, no symbolic link,
junction or other reparse point anywhere inside, no active library or music root inside,
not needed by an unresolved operation). Deletion first renames the folder to a residue
name in the same location, so a partly deleted backup is never presented as valid: it is
listed as « Suppression inachevée » and can be deleted again. Nothing else is touched.
"""
import datetime as _dt
import json
import os
import re
import shutil
import stat
from pathlib import Path

REKORD_NAME = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
STORE_NAME = re.compile(r"^[0-9a-f]{32}$")
SERATO_NAME = re.compile(r"^(HotCues-\d{8}-\d{6}|avant-restauration-\d{8}-\d{6}|\d{8}-\d{6}-\d{6})$")
RESIDUE = ".lbr-suppression"
UNRESOLVED_REKORD = ("writing", "committed", "verify_failed", "restoring", "interrupted")
REPARSE = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT (symbolic links, junctions, mount points…)


class DeletionRefused(RuntimeError):
    pass


def log_path():
    base = Path(os.environ.get("APPDATA") or Path.home()) / "LBR-DJ-Library-Manager"
    return base / "backup_deletions.jsonl"


def _norm(path):
    return os.path.normcase(os.path.abspath(str(path)))


def is_link(path):
    """Symbolic link, junction or any other reparse point (never followed)."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    if getattr(info, "st_file_attributes", 0) & REPARSE:
        return True
    is_junction = getattr(os.path, "isjunction", None)
    return bool(is_junction and is_junction(path))


def scan(folder):
    """(size, files) of a folder without following any link; refuses any link inside."""
    size = files = 0
    stack = [str(folder)]
    while stack:
        current = stack.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                if is_link(entry.path):
                    raise DeletionRefused("Lien symbolique ou jonction dans la sauvegarde : " + entry.path)
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    size += entry.stat(follow_symlinks=False).st_size
                    files += 1
                else:
                    raise DeletionRefused("Élément inattendu dans la sauvegarde : " + entry.path)
    return size, files


class Context:
    """Locations and protections, gathered on the UI side and re-read before deleting."""

    def __init__(self, rekord_root=None, store=None, serato_root="", protected=(), journal=lambda: None):
        self.rekord_root = Path(rekord_root) if rekord_root else None
        self.store = store
        self.serato_root = str(serato_root or "")
        self.protected = [p for p in protected if p]
        self.journal = journal  # callable returning the RekordSync journal (or None)

    def root_for(self, source):
        if source == "rekordsync":
            return self.rekord_root
        if source == "store":
            return Path(self.store.root) if self.store is not None else None
        if source == "serato":
            return Path(self.serato_root) / "LBR_Backups" if self.serato_root else None
        return None


def _name_ok(source, name):
    if name.endswith(RESIDUE):
        name = name[:-len(RESIDUE)]
    return {"rekordsync": REKORD_NAME, "store": STORE_NAME, "serato": SERATO_NAME}[source].match(name) is not None


def check(row, ctx):
    """Validate one backup row. Returns (folder, size, files); raises DeletionRefused."""
    source = row.get("source")
    if source not in ("rekordsync", "store", "serato"):
        raise DeletionRefused("Cette ligne n'est pas une sauvegarde supprimable.")
    root = ctx.root_for(source)
    if root is None or not root.is_dir():
        raise DeletionRefused("Emplacement des sauvegardes introuvable.")
    if is_link(root):
        raise DeletionRefused("L'emplacement des sauvegardes est un lien ou une jonction : suppression refusée.")
    name = Path(str(row.get("path", ""))).name
    if not name or not _name_ok(source, name):
        raise DeletionRefused("Nom de sauvegarde non reconnu : " + (name or "?"))
    folder = root / name
    if _norm(folder) != _norm(row.get("path", "")):
        raise DeletionRefused("La sauvegarde n'est pas à l'emplacement attendu.")
    if not folder.exists():
        raise DeletionRefused("Sauvegarde déjà absente.")
    if is_link(folder) or not folder.is_dir():
        raise DeletionRefused("Lien symbolique ou jonction refusé.")
    if _norm(folder.resolve()).rstrip("\\/") != _norm(folder).rstrip("\\/"):
        raise DeletionRefused("Chemin résolu hors de l'emplacement des sauvegardes.")
    f = _norm(folder).rstrip("\\/")
    for protected in ctx.protected:
        # An active library, a music folder or a Serato database must never be inside
        # (or be) the folder about to be deleted.
        p = _norm(protected).rstrip("\\/")
        if p == f or p.startswith(f + os.sep):
            raise DeletionRefused("Emplacement protégé (bibliothèque active ou musique) : " + str(protected))
    residue = name.endswith(RESIDUE)
    if source == "rekordsync" and not residue:
        journal = ctx.journal() or {}
        names = {Path(str(journal.get("backup") or "")).name, str(journal.get("restoring") or "")} - {""}
        if journal.get("state") and name in names:
            raise DeletionRefused("Nécessaire à une opération RekordSync non résolue (journal en cours).")
        manifest_journal = _read_json(folder / "journal.json")
        if (manifest_journal or {}).get("state") in UNRESOLVED_REKORD:
            raise DeletionRefused("Liée à une opération RekordSync interrompue ou non résolue.")
    if source == "store" and not residue:
        try:
            data = ctx.store.load(name)
        except Exception:
            raise DeletionRefused("Manifeste de sauvegarde illisible : identité non vérifiable.") from None
        if store_unresolved(ctx.store, data):
            raise DeletionRefused("Liée à une écriture en cours ou interrompue (transaction non résolue).")
    size, files = scan(folder)
    return folder, size, files


def store_unresolved(store, data):
    """True when a common-store backup belongs to a write that has not been resolved.

    Snapshots are « prepared » until the operation that took them marks them. A snapshot
    still « prepared » therefore means a write in progress or interrupted (protected).
    Exception: safety snapshots « Avant restauration <id> » taken by versions before RC1
    were never marked; they are resolved when the restored backup records its files as
    « restored »."""
    files = data.get("files", [])
    if not any(item.get("state") == "prepared" for item in files):
        return False
    label = str(data.get("label", ""))
    prefix = "Avant restauration "
    if label.startswith(prefix):
        try:
            source = store.load(label[len(prefix):].strip())
        except Exception:
            return True
        restored = {item["path"] for item in source.get("files", []) if item.get("state") == "restored"}
        return not {item["path"] for item in files} <= restored
    return True


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def plan(selected, all_rows, ctx):
    """Preview: what would be deleted, refused, and which modules lose their last backup."""
    items, refused = [], []
    for row in selected:
        try:
            folder, size, files = check(row, ctx)
            items.append({"row": row, "id": row["id"], "module": row["module"], "kind": row.get("kind", ""),
                          "created": row.get("created", ""), "path": str(folder), "size": size, "files": files})
        except (DeletionRefused, OSError) as exc:
            refused.append({"id": row.get("id"), "module": row.get("module", "?"), "kind": row.get("kind", ""),
                            "created": row.get("created", ""), "reason": str(exc)})
    chosen = {i["id"] for i in items}
    last = []
    for module in sorted({i["module"] for i in items}):
        remaining = [r for r in all_rows if r.get("module") == module and r.get("id") not in chosen
                     and r.get("source") in ("rekordsync", "store", "serato") and not str(r.get("id", "")).endswith(RESIDUE)
                     and r.get("integrity") not in ("corrupt", "incomplete")]
        if not remaining:
            last.append(module)
    return {"items": items, "refused": refused, "last_of_module": last,
            "bytes": sum(i["size"] for i in items), "count": len(items)}


def _remove_tree(path):
    errors = []

    def onexc(function, target, exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            function(target)
        except OSError as again:
            errors.append(f"{target} : {again}")
    shutil.rmtree(path, onexc=onexc)
    return errors


def delete(preview, ctx, checkpoint=lambda: None):
    """Delete the previewed backups, each one validated again first. Never reports a
    partial or failed deletion as a success."""
    lock = getattr(ctx.store, "lock", None)
    deleted, failed = [], []
    freed = 0
    if lock is not None:
        lock.acquire()
    try:
        for item in preview["items"]:
            checkpoint()
            row = item["row"]
            try:
                folder, size, _ = check(row, ctx)
            except (DeletionRefused, OSError) as exc:
                failed.append(dict(_public(item), reason="Refusée au contrôle final : " + str(exc)))
                continue
            target = folder
            if not folder.name.endswith(RESIDUE):
                target = folder.with_name(folder.name + RESIDUE)
                try:
                    os.rename(folder, target)
                except OSError as exc:
                    failed.append(dict(_public(item), reason="Sauvegarde en cours d'utilisation, rien n'a été supprimé : "
                                                            + str(exc)))
                    continue
            errors = _remove_tree(target)
            if errors or target.exists():
                failed.append(dict(_public(item), reason="Suppression partielle : la sauvegarde n'est plus utilisable "
                                                        "et apparaît comme « Suppression inachevée ». " + "; ".join(errors[:3])))
                continue
            deleted.append(_public(item))
            freed += size
    finally:
        if lock is not None:
            lock.release()
    result = {"deleted": deleted, "failed": failed, "refused": preview["refused"], "freed": freed,
              "complete": not failed and not preview["refused"]}
    _log(result)
    return result


def _public(item):
    return {k: item[k] for k in ("id", "module", "kind", "created", "path", "size")}


def _log(result):
    entry = {"at": _dt.datetime.now().isoformat(timespec="seconds"), "operation": "backup_deletion",
             "deleted": result["deleted"], "failed": result["failed"], "refused": result["refused"],
             "freed": result["freed"]}
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def residues(ctx):
    """Folders left by an unfinished deletion, so they can be deleted again."""
    rows = []
    for source in ("rekordsync", "store", "serato"):
        root = ctx.root_for(source)
        if root is None or not root.is_dir():
            continue
        for folder in root.iterdir():
            if folder.name.endswith(RESIDUE) and folder.is_dir() and _name_ok(source, folder.name):
                try:
                    size = scan(folder)[0]
                except (DeletionRefused, OSError):
                    size = None
                rows.append({"source": source, "id": f"{source}:{folder.name}", "module": "Suppression inachevée",
                             "created": _dt.datetime.fromtimestamp(folder.stat().st_mtime).isoformat(timespec="seconds"),
                             "kind": "Reste d'une suppression interrompue", "size": size, "integrity": "incomplete",
                             "version": "—", "operation": "Sauvegarde inutilisable, à supprimer", "special": None,
                             "path": str(folder), "restore": "Impossible"})
    return rows
