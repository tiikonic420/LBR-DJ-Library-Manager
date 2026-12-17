"""RekordSync 6 — suppression d'une playlist ou d'un dossier Rekordbox (PERFORMANCE 3.0 Beta 3).

Reprise de la suppression de RekordSync 5.0.6 (delete_selected_target, delete_rekordbox_target,
cleanup_collection_candidates) dans l'architecture du moteur 6, en parcours séparé :
rekord_engine.py (synchronisation et import validés) n'est pas modifié. Ce module réutilise
ses sauvegardes vérifiées, son journal, ses contrôles d'intégrité et de compatibilité.

  * delete_preview : lecture seule. Cible désignée par son identifiant, sous-playlists,
    références des morceaux, candidats au retrait de la Collection, blocages.
  * delete_apply   : confirmation explicite (double pour la Collection), Rekordbox fermé,
    bibliothèque identique à l'aperçu (SHA-256), plan identique, intégrité SQLite,
    sauvegarde vérifiée, journal, une seule transaction, vérification après écriture
    (données protégées, masterPlaylists6.xml), restauration possible.

Aucun fichier musical n'est jamais supprimé. Mode par défaut : playlist seule.
Worker : python rekord_delete.py delete_preview|delete_apply (même protocole JSON que le moteur).
"""
from __future__ import annotations

import datetime as _dt
import os
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rekord_engine as E  # noqa: E402
from rekord_engine import EngineError, FOLDER, PLAYLIST, SMART, SILENT, Reporter  # noqa: E402

PLAYLIST_ONLY, CLEANUP = "playlist_only", "cleanup_collection"
MODES = (PLAYLIST_ONLY, CLEANUP)
BACKUP_KIND = "pre-delete"
KIND_LABEL = {PLAYLIST: "playlist", FOLDER: "dossier", SMART: "playlist intelligente"}


def _raw(db):
    """Every playlist and playlist row, soft-deleted ones included: the ORM cascade used by
    pyrekordbox deletes them all, so the plan and the protected-data checks must see them."""
    from pyrekordbox.db6 import tables as T
    playlists = {}
    for pid, name, parent, attribute, seq, deleted in db.query(
            T.DjmdPlaylist.ID, T.DjmdPlaylist.Name, T.DjmdPlaylist.ParentID, T.DjmdPlaylist.Attribute,
            T.DjmdPlaylist.Seq, T.DjmdPlaylist.rb_local_deleted).all():
        playlists[str(pid)] = {"name": E.nfc(name), "parent": str(parent or "root"),
                               "attribute": int(attribute or 0), "seq": int(seq or 0), "deleted": bool(deleted)}
    songs = [(str(sid), str(pid)) for sid, pid in db.query(T.DjmdSongPlaylist.ID, T.DjmdSongPlaylist.PlaylistID).all()]
    return playlists, songs


def _raw_path(raw: dict, pid: str) -> str:
    parts, node, guard = [], raw.get(pid), 0
    while node is not None and guard < 64:
        parts.append(node["name"])
        node = raw.get(node["parent"])
        guard += 1
    return " / ".join(reversed(parts))


def build_plan(state, raw_playlists: dict, raw_songs: list, xml_ids: Optional[Dict[str, str]],
               target_id: str) -> dict:
    """Deterministic deletion plan. Raises EngineError for an unusable target."""
    target_id = str(target_id or "")
    node = state.playlists.get(target_id)
    if not target_id or node is None:
        raise EngineError("target_missing", "Playlist ou dossier introuvable dans Rekordbox : actualise la liste.")
    if target_id in E.SPECIAL_PLAYLIST_IDS or node.attribute not in (PLAYLIST, FOLDER):
        raise EngineError("target_protected", "Cet élément est une playlist spéciale ou intelligente de Rekordbox : "
                                              "LBR ne le supprime pas. Supprime-le dans Rekordbox si nécessaire.")
    blocking, warnings = [], []
    path = state.path_of(target_id)

    # Parent chain must reach the root through live folders (otherwise the target is orphaned).
    parent, guard = node.parent, 0
    while parent not in ("root", "0", "") and guard < 64:
        up = state.playlists.get(parent)
        if up is None or up.attribute != FOLDER:
            blocking.append("Structure incohérente : le dossier parent de « " + path + " » est introuvable. "
                            "Lance « Diagnostic et réparation ».")
            break
        parent, guard = up.parent, guard + 1

    same = sorted(pid for pid, n in state.playlists.items()
                  if pid != target_id and n.attribute in (PLAYLIST, FOLDER, SMART)
                  and state.path_of(pid).casefold() == path.casefold())
    if same:
        blocking.append(f"Cible ambiguë : {len(same) + 1} éléments s'appellent « {path} » au même endroit. "
                        "Renomme-les dans Rekordbox pour les distinguer, puis recommence.")

    # Everything the ORM cascade removes: descendants by ParentID, soft-deleted ones included.
    children: Dict[str, List[str]] = {}
    for pid, row in raw_playlists.items():
        children.setdefault(row["parent"], []).append(pid)
    deleted, stack, seen = [], [target_id], set()
    while stack:
        pid = stack.pop()
        if pid in seen:
            blocking.append("Structure cyclique dans les dossiers Rekordbox : suppression refusée.")
            break
        seen.add(pid)
        deleted.append(pid)
        stack.extend(sorted(children.get(pid, []), reverse=True))
    deleted_set = set(deleted)
    for pid in deleted:
        if pid in E.SPECIAL_PLAYLIST_IDS:
            blocking.append("Une playlist spéciale de Rekordbox se trouve sous la cible : suppression refusée.")

    elements = []
    for pid in deleted:
        row = raw_playlists[pid]
        live = pid in state.playlists
        elements.append({"id": pid, "path": state.path_of(pid) if live else _raw_path(raw_playlists, pid),
                         "kind": KIND_LABEL.get(row["attribute"], "élément"), "attribute": row["attribute"],
                         "tracks": sum(1 for _, cid, _ in state.songs.get(pid, []) if cid in state.tracks),
                         "live": live})

    # SQLite / XML consistency of everything that is removed.
    if xml_ids is None:
        blocking.append("masterPlaylists6.xml est absent : ouvre puis ferme Rekordbox pour qu'il le recrée, "
                        "puis recommence. Aucune suppression sans ce fichier.")
    else:
        missing = [pid for pid in deleted if pid not in xml_ids]
        if missing:
            blocking.append(f"Incohérence SQLite / XML : {len(missing)} élément(s) à supprimer absent(s) de "
                            "masterPlaylists6.xml. Lance « Diagnostic et réparation » avant la suppression.")
        orphans = [pid for pid, par in xml_ids.items() if par in deleted_set and pid not in deleted_set]
        if orphans:
            blocking.append(f"Incohérence SQLite / XML : {len(orphans)} entrée(s) de masterPlaylists6.xml sous la "
                            "cible n'existent pas dans master.db. Lance « Diagnostic et réparation ».")

    target_raw = raw_playlists[target_id]
    siblings = sorted(pid for pid, row in raw_playlists.items()
                      if row["parent"] == target_raw["parent"] and row["seq"] > target_raw["seq"]
                      and pid not in deleted_set)
    song_rows = sorted(sid for sid, pid in raw_songs if pid in deleted_set)

    # References: a track stays in the Collection if any other live playlist uses it.
    used_by: Dict[str, List[str]] = {}
    for pid, rows in state.songs.items():
        if pid in deleted_set:
            continue
        for _, cid, _ in rows:
            used_by.setdefault(cid, []).append(pid)
    in_target = []
    for pid in deleted:
        for _, cid, _ in state.songs.get(pid, []):
            if cid in state.tracks and cid not in in_target:
                in_target.append(cid)
    candidates, kept = [], []
    for cid in in_target:
        t = state.tracks[cid]
        item = {"id": cid, "title": t.title, "artist": t.artist, "path": t.path, "cues": t.cues}
        others = used_by.get(cid)
        if others:
            names = sorted({state.path_of(p) for p in others}, key=str.casefold)
            kept.append(item | {"used_in": names[:3], "uses": len(names)})
        else:
            candidates.append(item)
    candidates.sort(key=lambda r: (r["artist"].casefold(), r["title"].casefold(), r["id"]))
    kept.sort(key=lambda r: (r["artist"].casefold(), r["title"].casefold(), r["id"]))

    smart = sum(1 for n in state.playlists.values() if n.attribute == SMART)
    if smart and candidates:
        warnings.append(f"La bibliothèque contient {smart} playlist(s) intelligente(s) : un morceau retiré de la "
                        "Collection en disparaît aussi.")
    cues = sum(1 for c in candidates if c["cues"])
    return {"target": {"id": target_id, "path": path, "kind": KIND_LABEL[node.attribute],
                       "attribute": node.attribute},
            "elements": elements, "deleted_ids": deleted, "siblings": siblings, "song_rows": song_rows,
            "candidates": candidates, "kept": kept, "candidates_with_cues": cues,
            "blocking": blocking, "warnings": warnings,
            "totals": {"playlists": sum(1 for e in elements if e["attribute"] != FOLDER and e["live"]),
                       "folders": sum(1 for e in elements if e["attribute"] == FOLDER and e["live"]) - (
                           1 if node.attribute == FOLDER else 0),
                       "references": sum(e["tracks"] for e in elements),
                       "tracks": len(in_target), "candidates": len(candidates), "kept": len(kept),
                       "collection": len(state.tracks)}}


def plan_digest(plan: dict) -> str:
    return E.canonical_digest([plan["target"], plan["deleted_ids"], plan["siblings"], plan["song_rows"],
                               [c["id"] for c in plan["candidates"]], [k["id"] for k in plan["kept"]],
                               plan["blocking"]])


def _read(db_path: Path, *, integrity: bool = False):
    db = E.open_db(db_path)
    try:
        state = E.load_state(db)
        raw_playlists, raw_songs = _raw(db)
        compat = E.compatibility(db, db_path.parent)
        check = E.quick_check(db) if integrity else None
    finally:
        E.close_db(db)
    return state, raw_playlists, raw_songs, compat, check


def op_delete_preview(request: dict, reporter: Reporter = SILENT) -> dict:
    db_path = E._db_path(request)
    reporter.phase("fingerprint", "Empreinte de la bibliothèque Rekordbox…")
    before = E.fingerprint(db_path.parent)
    reporter.phase("read", "Lecture de la bibliothèque et des références…")
    state, raw_playlists, raw_songs, compat, _ = _read(db_path)
    xml_ids = E.xml_playlist_ids(db_path.parent)
    plan = build_plan(state, raw_playlists, raw_songs, xml_ids, request.get("target_id"))
    if not compat["write_allowed"]:
        plan["blocking"].extend(compat["blocking"])
    preview_id = uuid.uuid4().hex
    preview = {"format": E.PREVIEW_FORMAT, "kind": "delete", "id": preview_id, "engine": E.ENGINE_VERSION,
               "created": time.time(), "expires": time.time() + E.PREVIEW_TTL, "db": str(db_path),
               "fingerprint": before, "plan_digest": plan_digest(plan), "running": E.is_running(),
               "notes": compat["notes"]} | plan
    preview["can_apply"] = not plan["blocking"]
    E.atomic_write_json(E.home() / "previews" / f"{preview_id}.json", preview)
    E._cleanup_previews()
    return preview


def prune_delete_backups(keep: int = E.KEEP_BACKUPS) -> List[str]:
    journal = E.read_journal() or {}
    protected = {Path(journal.get("backup", "")).name} if journal.get("backup") else set()
    removed = []
    rows = [b for b in E.list_backups() if b["kind"] == BACKUP_KIND and b["integrity"] != "incomplete"]
    for row in rows[keep:]:
        if row["id"] in protected:
            continue
        shutil.rmtree(row["path"], ignore_errors=True)
        removed.append(row["id"])
    return removed


def _remove_content(db, cid: str) -> bool:
    """Same single-row removal as the validated sync (rekord_engine._apply_plan): related rows
    (cues, history, tags…) are left untouched, so a restore brings everything back."""
    from pyrekordbox.db6 import tables as T
    content = db.get_content(ID=cid)
    if content is None:
        return False
    db.registry.on_delete(content)
    db.session.expunge(content)
    db.query(T.DjmdContent).filter(T.DjmdContent.ID == cid).delete(synchronize_session=False)
    return True


def op_delete_apply(request: dict, reporter: Reporter = SILENT) -> dict:
    if not request.get("confirm"):
        raise EngineError("confirmation_required", "La suppression exige une confirmation explicite.")
    mode = request.get("mode") or PLAYLIST_ONLY
    if mode not in MODES:
        raise EngineError("bad_mode", "Mode de suppression inconnu.")
    if mode == CLEANUP and not request.get("confirm_collection"):
        raise EngineError("confirmation_required",
                          "Le retrait de la Collection exige une confirmation supplémentaire.")
    preview_id = str(request.get("preview_id", ""))
    preview = E.read_json(E.home() / "previews" / f"{preview_id}.json") if preview_id.isalnum() else None
    if not preview or preview.get("kind") != "delete" or preview.get("format") != E.PREVIEW_FORMAT:
        raise EngineError("preview_missing", "Aperçu de suppression introuvable : relance l'aperçu.")
    if preview.get("engine") != E.ENGINE_VERSION:
        raise EngineError("preview_stale", "Le moteur a changé depuis l'aperçu : relance l'aperçu.")
    if time.time() > float(preview.get("expires", 0)):
        raise EngineError("preview_expired", "Aperçu de suppression expiré : relance l'aperçu.")
    if preview.get("blocking"):
        raise EngineError("plan_blocked", "L'aperçu contient des blocages : " + " ; ".join(preview["blocking"]))
    db_path = Path(preview["db"])
    if E.is_running():
        raise EngineError("rekordbox_running", "Ferme complètement Rekordbox avant la suppression.")
    status = E.journal_status(db_path)
    if status["state"] != "clear":
        raise EngineError("journal_pending", status["message"])

    reporter.phase("recheck", "Vérification que rien n'a changé depuis l'aperçu…")
    before = E.fingerprint(db_path.parent)
    if before != preview["fingerprint"]:
        raise EngineError("library_changed", "La bibliothèque Rekordbox a changé depuis l'aperçu. "
                                             "Relance l'aperçu de la suppression.")
    state, raw_playlists, raw_songs, compat, integrity = _read(db_path, integrity=True)
    xml_before = E.xml_playlist_ids(db_path.parent)
    plan = build_plan(state, raw_playlists, raw_songs, xml_before, preview["target"]["id"])
    if not compat["write_allowed"]:
        plan["blocking"].extend(compat["blocking"])
    if plan_digest(plan) != preview["plan_digest"]:
        raise EngineError("plan_changed", "La suppression prévue diffère de l'aperçu confirmé. Relance l'aperçu.")
    if integrity != "ok":
        raise EngineError("integrity", "Le contrôle d'intégrité SQLite a échoué : " + integrity
                          + ". Aucune écriture. Lance le diagnostic.")
    if plan["blocking"]:
        raise EngineError("plan_blocked", " ; ".join(plan["blocking"]))
    removal = [c["id"] for c in plan["candidates"]] if mode == CLEANUP else []
    target = plan["target"]
    reporter.check_cancel()

    reporter.phase("backup", "Sauvegarde vérifiée (SHA-256) de la bibliothèque…")
    backup = E.create_backup(db_path.parent, f"Avant suppression de « {target['path']} »", BACKUP_KIND,
                             expected=before, consistent=True, reporter=reporter)
    reporter.check_cancel()
    journal = {"operation": "delete", "state": "writing", "db_dir": str(db_path.parent), "db": str(db_path),
               "backup": str(backup), "preview_id": preview_id, "fingerprint_before": before,
               "targets": [target["path"]], "mode": mode,
               "started": _dt.datetime.now().isoformat(timespec="seconds")}
    E.write_journal(journal)
    if E.is_running():
        E.clear_journal("aborted_unchanged")
        raise EngineError("rekordbox_running", "Rekordbox a été ouvert pendant la préparation. Rien n'a été écrit.")

    excluded = {"djmdPlaylist": set(plan["deleted_ids"]) | set(plan["siblings"]),
                "djmdSongPlaylist": set(plan["song_rows"]), "djmdContent": set(removal)}
    db = E.open_db(db_path)
    committed = False
    removed: List[str] = []
    try:
        protected_before = E.protected_digest(db, excluded=excluded)
        reporter.phase("delete", f"Suppression de « {target['path']} »…")
        playlist = db.get_playlist(ID=target["id"])
        if playlist is None:
            raise EngineError("plan_changed", "Cible introuvable au moment de l'écriture. Rien n'a été écrit.")
        db.delete_playlist(playlist)
        db.flush()
        if removal:
            reporter.phase("collection", "Retrait de la Collection des morceaux devenus inutilisés…")
            for i, cid in enumerate(removal, 1):
                if _remove_content(db, cid):
                    removed.append(cid)
                if i % 100 == 0 or i == len(removal):
                    reporter.progress(i, len(removal), "")
        if E.is_running():
            raise EngineError("rekordbox_running", "Rekordbox a été ouvert avant l'écriture. Rien n'a été écrit.")
        reporter.phase("commit", "Écriture de la bibliothèque…")
        db.commit()
        committed = True
        journal.update(state="committed", removed_content=removed)
        E.write_journal(journal)
    except BaseException as exc:
        try:
            if not committed:
                db.rollback()
        except Exception:
            pass
        E.close_db(db)
        if not committed and E.fingerprint(db_path.parent) == before:
            E.clear_journal("aborted_unchanged", {"error": str(exc)})
            if isinstance(exc, EngineError):
                raise
            raise EngineError("write_failed", "Suppression annulée, bibliothèque inchangée : " + str(exc)) from exc
        journal.update(state="verify_failed", error=str(exc))
        E.write_journal(journal)
        raise EngineError("write_interrupted",
                          "La suppression a été interrompue. La sauvegarde vérifiée est disponible : " + str(backup),
                          {"backup": str(backup)}) from exc
    E.close_db(db)

    reporter.phase("verify", "Vérification du résultat, de masterPlaylists6.xml et des données protégées…")
    try:
        verification = verify_after(db_path, plan, removed, mode, excluded, protected_before, xml_before)
    except Exception as exc:
        verification = {"ok": False, "problems": ["Vérification impossible : " + str(exc)]}
    if not verification["ok"]:
        journal.update(state="verify_failed", verification=verification)
        E.write_journal(journal)
        raise EngineError("verify_failed", "La vérification après suppression a détecté un écart. "
                          "Utilise « Sauvegardes » pour restaurer l'état précédent.",
                          {"problems": verification["problems"], "backup": str(backup)})
    E.clear_journal("verified", {"fingerprint_after": E.fingerprint(db_path.parent)})
    pruned = prune_delete_backups()
    E.append_history({"type": "delete", "backup": str(backup), "target": target["path"], "mode": mode,
                      "elements": len(plan["deleted_ids"]), "removed_from_collection": len(removed)})
    try:
        (E.home() / "previews" / f"{preview_id}.json").unlink()
    except OSError:
        pass
    reporter.finish()
    return {"success": True, "backup": str(backup), "pruned_backups": pruned, "target": target, "mode": mode,
            "deleted": len([e for e in plan["elements"] if e["live"]]), "removed_from_collection": len(removed),
            "kept_in_collection": plan["totals"]["tracks"] - len(removed), "timings": reporter.timings}


def verify_after(db_path: Path, plan: dict, removed: List[str], mode: str, excluded: dict,
                 protected_before: dict, xml_before: Dict[str, str]) -> dict:
    problems = []
    db = E.open_db(db_path)
    try:
        state = E.load_state(db)
        integrity = E.quick_check(db)
        if integrity != "ok":
            problems.append("Intégrité SQLite : " + integrity)
        still = [pid for pid in plan["deleted_ids"] if pid in state.all_playlist_ids]
        if still:
            problems.append(f"{len(still)} élément(s) encore présent(s) dans master.db après suppression.")
        for cid in removed:
            if cid in state.tracks:
                problems.append("Morceau toujours présent dans la Collection : " + cid)
        kept_ids = [c["id"] for c in plan["kept"]] + ([c["id"] for c in plan["candidates"]] if mode == PLAYLIST_ONLY else [])
        missing = [cid for cid in kept_ids if cid not in state.tracks]
        if missing:
            problems.append(f"{len(missing)} morceau(x) qui devai(en)t rester dans la Collection ont disparu.")
        after = E.protected_digest(db, excluded=excluded)
        for table in sorted(set(protected_before) | set(after)):
            if protected_before.get(table) != after.get(table):
                problems.append("Données protégées modifiées : table " + table)
    finally:
        E.close_db(db)
    xml_after = E.xml_playlist_ids(db_path.parent)
    if xml_after is None:
        problems.append("masterPlaylists6.xml absent après suppression.")
    else:
        expected = {pid: par for pid, par in xml_before.items() if pid not in set(plan["deleted_ids"])}
        if xml_after != expected:
            problems.append("masterPlaylists6.xml ne correspond pas à la suppression prévue.")
    return {"ok": not problems, "problems": problems}


OPERATIONS = {"delete_preview": op_delete_preview, "delete_apply": op_delete_apply}


def main(argv=None) -> int:
    E.OPERATIONS.update(OPERATIONS)
    return E.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
