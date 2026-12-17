"""Transactional XML alignment. Internal API, independent of the import write flow."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

from rekord_diagnostic import junction, regular, require_clean
from rekord_local_sync import runtime_identity, sha
from rekord_recovery import (
    DIVERGENT, REPAIR, assert_live, backup_path, backup_root, describe, operation_lock,
    read_record, stage_pair, unresolved, write_record,
)
from rekord_repair_preview import XML_NAME, media_manifest, preview_copy

PLAN_SECONDS = 600


@dataclass(frozen=True)
class RepairPlan:
    # Canonical, immutable serialized evidence. File contents stay out of the receipt.
    evidence: str
    expires: float
    nodes: tuple


def transaction_identity(db):
    identity = runtime_identity(db)
    identity["repair_modules"] = {
        name: sha(Path(__file__).with_name(name))
        for name in ("rekord_repair_preview.py", "rekord_repair_transaction.py")
    }
    return identity["version"], identity


def sync_directory(path):
    if os.name == "nt":
        return  # The files themselves are flushed. Power-loss durability is unproven.
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def journal(path, data):
    write_record(path, data)
    sync_directory(path.parent)


def valid_root(root, db, *, existing=False):
    root = Path(root).absolute()
    if (root != backup_root().absolute()
            or any(junction(p) for p in (root, *root.parents))
            or root.is_relative_to(db.parent) or db.parent.is_relative_to(root)):
        raise RuntimeError("Emplacement de sauvegarde non valide")
    if existing and not root.is_dir():
        raise RuntimeError("Dossier de sauvegarde non valide")
    return root


def source_path(db):
    db = Path(db).absolute()
    if db.name != "master.db" or any(junction(p) for p in db.parents):
        raise RuntimeError("Chemin de bibliothèque non valide")
    return db


def plan_record(db, evidence, tree):
    analysis, audio = evidence["media"]
    return {
        "source": str(db), "before": evidence["before"], "after": evidence["after"],
        "identity": evidence["runtime"], "devices": [list(map(str, row)) for row in evidence["devices"]],
        "refs": evidence["refs"], "analysis": analysis,
        "audio": {str(path): digest for path, digest in audio.items()},
        "nodes": tree,
    }


def serialized(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def prepare(db, *, factory, running, identity=transaction_identity):
    db = source_path(db)
    evidence = {}
    with preview_copy(db, factory, running, identity=identity, evidence=evidence) as (_, tree):
        if not tree:
            return None
        record = serialized(plan_record(db, evidence, tree))
    return RepairPlan(record, time.monotonic() + PLAN_SECONDS, tuple(tree.items()))


def verify_media(db, record):
    paths = [Path(p) for p in record["audio"]]
    analysis, audio = media_manifest(db.parent, record["refs"], paths)
    if analysis != record["analysis"] or {str(p): h for p, h in audio.items()} != record["audio"]:
        raise RuntimeError("Audio ou analyses modifiés")


def verify_state(db, record, expected, running, identity):
    assert_live(db, record[expected], running)
    if serialized(identity(db)) != serialized(record["identity"]):
        raise RuntimeError("Identité ou version modifiée")
    verify_media(db, record)
    assert_live(db, record[expected], running)


def install_xml(db, payload, expected, before_replace):
    regular(payload)
    fd, filename = tempfile.mkstemp(prefix=".lbr-repair-", suffix=".tmp", dir=db.parent)
    stage = Path(filename)
    try:
        with os.fdopen(fd, "wb") as writer, payload.open("rb") as reader:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
            writer.flush()
            os.fsync(writer.fileno())
        if sha(stage) != expected:
            raise RuntimeError("Copie XML temporaire non vérifiée")
        before_replace()
        os.replace(stage, db.with_name(XML_NAME))
        sync_directory(db.parent)
    finally:
        stage.unlink(missing_ok=True)


def verify_repaired(db, record, factory, running, identity):
    verify_state(db, record, "after", running, identity)
    with tempfile.TemporaryDirectory(prefix="lbr-repair-verify-") as work:
        pair = Path(work)
        stage_pair(db.parent, pair, record["after"])
        observed = describe(pair / db.name, factory)
        if serialized(observed["devices"]) != serialized(record["devices"]):
            raise RuntimeError("Identité SQLite modifiée")
        if require_clean(pair) != record["after"]:
            raise RuntimeError("Paire réparée modifiée pendant la vérification")
    verify_state(db, record, "after", running, identity)


def apply(db, plan, *, root, factory, running, confirmed=False, identity=transaction_identity,
          checkpoint=lambda _: None):
    if confirmed is not True or not isinstance(plan, RepairPlan) or time.monotonic() >= plan.expires:
        raise RuntimeError("Confirmation absente ou aperçu expiré")
    db = source_path(db)
    root = valid_root(root, db)
    with operation_lock():
        if unresolved(root):
            raise RuntimeError("Une opération interrompue doit être résolue")
        evidence = {}
        # Build and revalidate the candidate before taking the final write decision.
        with tempfile.TemporaryDirectory(prefix="lbr-repair-candidate-") as work:
            payload = Path(work) / XML_NAME
            with preview_copy(db, factory, running, identity=identity, evidence=evidence) as (copy, tree):
                if not tree or time.monotonic() >= plan.expires:
                    raise RuntimeError("Aperçu expiré ou sans divergence")
                record = json.loads(serialized(plan_record(db, evidence, tree)))
                if serialized(record) != plan.evidence or tuple(tree.items()) != plan.nodes:
                    raise RuntimeError("Plan modifié depuis la confirmation")
                shutil.copyfile(copy.with_name(XML_NAME), payload)
            verify_state(db, record, "before", running, identity)
            root.mkdir(parents=True, exist_ok=True)
            valid_root(root, db, existing=True)
            needed = sum(regular(db.parent / name).st_size for name in record["before"]) + regular(payload).st_size
            if (shutil.disk_usage(root).free < needed or
                    shutil.disk_usage(db.parent).free < needed):
                raise RuntimeError("Espace disque insuffisant")
            identifier = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
            folder = root / identifier
            folder.mkdir(mode=0o700)
            sync_directory(root)
            record.update(format=1, state="divergent", created=datetime.now(timezone.utc).isoformat())
            stage_pair(db.parent, folder, record["before"])
            journal(folder / DIVERGENT, record)
            state = {"state": "pending", "direction": "apply", "manifest_sha256": sha(folder / DIVERGENT)}
            journal(folder / REPAIR, state)
            checkpoint("apply_before_replace")
            def validate_write():
                if time.monotonic() >= plan.expires:
                    raise RuntimeError("Aperçu expiré avant le remplacement")
                if require_clean(folder) != record["before"] or sha(folder / DIVERGENT) != state["manifest_sha256"]:
                    raise RuntimeError("Sauvegarde divergente modifiée")
                verify_state(db, record, "before", running, identity)
            install_xml(db, payload, record["after"][XML_NAME], validate_write)
            checkpoint("apply_after_replace")
            verify_repaired(db, record, factory, running, identity)
            journal(folder / REPAIR, dict(state, state="verified"))
            return identifier


def recover(db, identifier, *, root, action, factory, running, confirmed=False,
            identity=transaction_identity, checkpoint=lambda _: None):
    """Finalize a recognized apply, or explicitly restore the exact divergent XML."""
    if confirmed is not True or action not in {"resume", "rollback"}:
        raise RuntimeError("Choisir et confirmer une action de récupération")
    db = source_path(db)
    root = valid_root(root, db, existing=True)
    with operation_lock():
        folder = backup_path(root, identifier)
        if any(other != identifier or kind != "repair" for other, kind, _ in unresolved(root)):
            raise RuntimeError("Une autre opération est interrompue")
        record = read_record(folder / DIVERGENT)
        state = read_record(folder / REPAIR)
        if (state.get("manifest_sha256") != sha(folder / DIVERGENT)
                or state.get("state") not in {"pending", "verified"}
                or state.get("direction") not in {"apply", "rollback"}
                or record.get("format") != 1 or record.get("state") != "divergent"
                or record.get("source") != str(db) or require_clean(folder) != record.get("before")):
            raise RuntimeError("Journal ou snapshot divergent non vérifié")
        current = require_clean(db.parent)
        if current == record["before"]:
            # Nothing needs to be overwritten. Seal an interrupted pre-write state,
            # or a rollback which already installed and verified its original bytes.
            if state["state"] == "verified" and state["direction"] == "apply":
                raise RuntimeError("Bibliothèque modifiée après la réparation")
            verify_state(db, record, "before", running, identity)
            journal(folder / REPAIR, dict(state, state="verified", direction="rollback"))
            return "divergent"
        if current != record["after"]:
            raise RuntimeError("État inconnu. Récupération refusée")
        verify_repaired(db, record, factory, running, identity)
        if action == "resume" and state["direction"] == "apply":
            journal(folder / REPAIR, dict(state, state="verified"))
            return "repaired"
        if action != "rollback" or (state["direction"] == "rollback" and state["state"] == "verified"):
            raise RuntimeError("Le retour arrière doit être confirmé")
        state = dict(state, state="pending", direction="rollback")
        journal(folder / REPAIR, state)
        checkpoint("rollback_before_replace")
        install_xml(db, folder / XML_NAME, record["before"][XML_NAME],
                    lambda: verify_state(db, record, "after", running, identity))
        checkpoint("rollback_after_replace")
        verify_state(db, record, "before", running, identity)
        journal(folder / REPAIR, dict(state, state="verified"))
        return "divergent"
