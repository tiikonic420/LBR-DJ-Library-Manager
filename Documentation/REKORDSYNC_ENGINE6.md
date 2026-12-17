# RekordSync Engine 6: technical documentation

Module: `Sources_application/rekord_engine.py` (engine) and `Sources_application/modules/rekordsync_v6.py` (LBR interface).
Pinned dependencies (unchanged): Python 3.13, rbsync 0.2.0, pyrekordbox 0.4.4, SQLAlchemy 2.0.44, sqlcipher3-wheels 0.5.7.

## 1. Why a new engine

The 5.0.6 path (PERFORMANCE 2.3 FINAL) called the `rbsync plan` CLI at least three times per playlist. The Alpha 3.x path then added these protections on every synchronisation:

- a self-test;
- a qualification on copies;
- a full simulation;
- hashing of the external ANLZ files;
- several reopenings of the database.

It also imposed these limits:

- 10 playlists per run;
- 8 tracks required to qualify;
- blocking on duplicates and on XML orphans.

The result was a heavy synchronisation that refused coherent libraries, such as an empty library (Alpha 3.2) or a library with 11 XML orphan nodes (Alpha 3.3).

Engine 6 keeps the protections that guard real risks and drops the ones that cost time without protecting data.

| Protection | Alpha 3.3 | Engine 6 |
|---|---|---|
| Rekordbox closed | yes | yes, checked again before writing |
| Preview bound to the library state | partial | SHA-256 of master.db, -wal, -shm and masterPlaylists6.xml, plus a source digest and a plan digest |
| Verified backup before writing | yes | yes: hash during the copy, re-read check, and the state must equal the preview |
| Interruption journal | yes | yes: `writing` → `committed` → `verified` states and a dedicated recovery path |
| Verification of protected data | ANLZ hashing | digest of every table (including cues, beatgrids and analyses) except the rows the operation is allowed to change |
| Self-test and qualification on every sync | yes | no; qualification runs on request, is cached per schema hash, and is only needed for an unknown major version |
| 10-playlist limit, 8-track threshold | yes | removed |
| Duplicates in the Collection | blocking | warning; the copy with the most cues is used (rbsync rule) |
| XML-only orphans | blocking | informational; new IDs avoid them |
| Live DB playlist missing from the XML | blocking | blocks only that target |
| Installed version (7.3.0) ≠ declared version (7.2.19) | treated as an incompatibility | informational note; the actual DB schema is checked |

## 2. Process and events

Each operation runs in a separate Python process: `python -s -X utf8 rekord_engine.py <op> --cancel-file <f>`.

- Parameters are passed as JSON on stdin.
- Events are emitted as JSON lines on stdout: `phase`, `progress`, `log`, `warning`, then a final `result` event.
- Exit codes: 0 means OK, 2 means a handled refusal or error, 3 means cancelled.
- The interface never blocks. Cancellation creates the cancel file, and the engine stops at the next safe point. No cancellation is possible between the start of the commit and the verification.

Operations:
- `status`, `tree`, `source`
- `analyse`, `apply`
- `diagnose`, `repair_preview`, `repair_apply`
- `backups`, `backup`, `restore`
- `resolve_journal`, `qualify`

## 3. Synchronisation

1. **Source.** Each first-level subfolder becomes a playlist. Its files are read recursively and sorted alphabetically (casefold), as in 5.0.6. A root with no subfolders becomes a single playlist. Importable formats: MP3, M4A, FLAC, WAV, AIFF, AIF. AAC, OGG, ALAC and MP4 are listed as skipped.
2. **Destination.** The destination is one of:
   - a Rekordbox folder (path `A / B`, created if missing);
   - the root;
   - an existing playlist.

   A name ambiguity or a playlist/folder type conflict is reported and blocks the target.
3. **Matching.** Matching uses the rbsync key: NFC, case-insensitive, `/` separators. A track already present in the Collection is never re-imported.
4. **Order.** The final order is the source order.
   - With playlist removals enabled, extra tracks are removed from the playlist only.
   - Otherwise they are kept and appended at the end.
5. **Collection.** Removal from the Collection is a separate, unchecked-by-default option with its own confirmation. It is never remembered between sessions. It removes only the `DjmdContent` row, through a bulk delete, so other tables are not cascaded. It never touches the physical file.
6. **Writing.** All writes go through one session and one commit:
   - structure;
   - import (`ContentImporter`, which writes the same fields as pyrekordbox `add_content`/`add_artist`/`add_album`/`add_genre`, with uniqueness checked in memory);
   - playlists (positions renumbered contiguously).
7. **Verification after the commit.** The engine checks:
   - each playlist's exact contents and order;
   - that the imports are present;
   - the protected-data digest;
   - `PRAGMA quick_check`.

## 4. Preview and changes during review

The preview is stored in `%APPDATA%\LBR-DJ-Library-Manager\rekordsync6\previews`. It is valid for one hour and is tied to the engine version.

At apply time, the engine first checks again that Rekordbox is closed and that no journal is pending. It then:

- re-reads the source and the library;
- recomputes the plan;
- compares the three fingerprints (library, source, plan).

Any difference means a refusal (`library_changed`, `source_changed`, `plan_changed`) and a new analysis. A library that changed after the preview is never overwritten.

## 5. Backups

Location: `%LOCALAPPDATA%\LBR-DJ-Library-Manager\rekordsync6-backups\<date>-<kind>`. Each backup holds copies of the database files and a `manifest.json` with SHA-256 hashes, a reason and a coherence flag.

- `pre-sync` backups (the 15 most recent are kept) and `manual` backups are coherent states.
- `pre-repair` and `safety-before-restore` backups are marked **divergent** (`consistent: false`). Restoring one needs a second, dedicated confirmation.
- Restore:
  1. Rekordbox must be closed.
  2. The backup's hashes are verified.
  3. A safety backup of the current state is taken.
  4. A `restoring` journal is written.
  5. The files are copied to temporary files, then replaced with `os.replace`.
  6. WAL/SHM files that are not in the backup are removed.
  7. The final fingerprint is checked.

## 6. Journal and interruption

`journal.json` records the expected states. On startup, or before an operation, the engine reads it:

- **`writing` and the library is still identical to the pre-write state:** the interruption happened before the commit. The journal is archived automatically and nothing has changed.
- **Otherwise:** the operation is blocked and the interface opens the recovery path, which offers:
  - verify the current library and accept it (`resolve_journal`, with confirmation and integrity check);
  - or restore the pre-operation backup.

XML and SQLite are not one atomic transaction. The XML is written after the DB commit, and a cut between the two is detected through the fingerprint and the journal.

## 7. Diagnostic and Smart Library Repair

`diagnose` reports these findings, each with a level, a message and a suggested action:

- versions and schema;
- an unverified major version;
- XML-only orphan nodes;
- live playlists missing from the XML;
- parent mismatches;
- duplicates;
- a pending journal;
- integrity.

The repair is offered only when a target is actually blocked:

- **XML-only nodes:**
  - with no DB row → removed;
  - with a live descendant → classed as unsafe and left untouched.
- **Live DB playlists missing from the XML:** the node is added, parents first.

Repair runs only after a preview and an explicit confirmation. It takes a divergent `pre-repair` backup and writes a journal. The XML is edited on a temporary copy, verified, then replaced. Afterwards the engine checks that `master.db` is unchanged.

## 8. Compatibility

Compatibility is blocked only in these cases:

- a real schema incompatibility (`DjmdContent`, `DjmdPlaylist`, `DjmdSongPlaylist` and the other written tables are compared with the pyrekordbox models);
- a major version other than 6 or 7, unless the qualification test (a full write on a temporary copy) passed for that schema hash.

A gap between the installed version (read from the executable) and the version declared in the XML is shown as a note. This is the Rekordbox 7.3.0.0379 versus 7.2.19 case on the test PC.

## 9. Windows close fix

The fix from the rbsync entry point is kept: on Windows with rbsync 0.2.0 only, the close sequence is `close()`, `engine.dispose()`, `gc.collect()`.

## 10. Tests

- `Tests/test_rekord_engine.py`: 25 tests on synthetic libraries (rbsync fakelib). Covered:
  - existing playlist;
  - creation and import, including an empty library;
  - guards for library changed, source changed, expired or forged preview, Rekordbox open, XML orphans, playlist missing from the XML, ambiguity and cancellation;
  - restore and divergent backups;
  - corrupt backup;
  - failure before commit;
  - interrupted journal;
  - killed worker;
  - Collection removal;
  - repair.
- `Tests/test_rekordsync_v6_gui.py`: end-to-end test of the real LBR window.
- `Tests/benchmark_rekordsync.py`: reproducible benchmark (`--tracks`, `--playlists`, `--out`).

These are synthetic tests. They do not replace validation on a real Rekordbox 7.3 library on the test PC.

## 11. Moteur 6.1 (Beta 2) — conservation des préparations

- `Track` porte les compteurs de préparation : Hot Cues (`djmdCue.Kind > 0`), mémoires (`Kind = 0`), boucles (`OutMsec > InMsec`), `contentCue.rb_cue_count`, références de banques de Hot Cues, `AnalysisDataPath` et UUID (`preparation_counts`, requêtes groupées).
- Choix entre doublons : score `max(djmdCue, contentCue) + banques`, puis la présence d'une analyse.
- `link_physical_aliases` : un fichier source absent de l'index texte, mais identique physiquement (`os.path.samefile`) à une entrée de même nom, reprend la clé de cette entrée. Une copie (même nom et même taille, mais un autre fichier) d'un morceau préparé est signalée dans `prepared_copies`.
- `collection_removal_candidates` exclut les morceaux préparés (listés dans `collection_kept_prepared`).
- `ContentImporter` : seule l'unicité des chemins des entrées **actives** est contrôlée.
- `verify_after` compare aussi, pour chaque morceau existant, `Track.preparation()`, et la taille et la date des fichiers ANLZ des morceaux concernés (`anlz_snapshot`).
- Opérations en lecture seule : `restore_preview` (impact d'une restauration sur les préparations, calculé sur une copie temporaire de la sauvegarde, jamais sur la sauvegarde elle-même) et `cue_report` (classement : réduit, réimporté, marqué supprimé, retiré ; plus les orphelins et les préparations bloquées sur des entrées supprimées). Le rapport est écrit dans `home()/reports`.
- Tests : `Tests/test_rekordsync_hotcues.py`. Analyse détaillée : ANALYSE_HOT_CUES_BETA2.md.