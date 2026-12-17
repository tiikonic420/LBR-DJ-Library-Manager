# Compatibilité Rekordbox et Serato — PERFORMANCE 3.0 FINAL

LBR DJ Library Manager est un logiciel indépendant. Il n'est ni développé, ni approuvé, ni
soutenu par AlphaTheta / Pioneer DJ (Rekordbox) ni par Serato. Les formats de ces logiciels
ne sont pas documentés officiellement : la compatibilité décrite ici repose sur des tests
et sur une documentation publique de rétro-ingénierie.

## 1. Environnements validés

| Élément | Validé | Par qui |
|---|---|---|
| Windows 11 x64 | Oui | Product Owner (RC2) et qualification automatique |
| Rekordbox 7.3.0 installé, bibliothèque déclarée 7.2.19 dans le XML | Oui (simple note, pas une incompatibilité) | Product Owner |
| Serato DJ Pro (crates, Hot Cues transférés) | Oui | Product Owner (RC2) |
| Autres versions de Rekordbox, Serato DJ Lite, macOS, Windows 10 | **Non qualifiés** | — |

Une validation obtenue sur un environnement précis n'est **pas une garantie de
compatibilité universelle**. Après une mise à jour majeure de Rekordbox, utilise *Tester
la compatibilité* dans RekordSync (synchronisation complète sur une copie temporaire).

## 2. Rekordbox (LBR RekordSync 6.0 — Adaptive Engine)

- Écrit directement dans la bibliothèque Rekordbox (`master.db`, chiffrée SQLCipher) et
  dans les fichiers XML de playlists, via les composants tiers rbsync et pyrekordbox.
- Rekordbox doit être **fermé**.
- Le schéma réel de la base est contrôlé ; la version déclarée dans le XML n'est qu'une
  information.
- `master.db` et les XML ne forment pas une transaction atomique commune : une interruption
  ou une modification extérieure est détectée (voir `SAUVEGARDE_RECUPERATION.md`).
- **Jamais modifiés** sur les morceaux existants : Hot Cues, Beatgrids, boucles, analyses,
  métadonnées.

## 3. Serato DJ Pro (Rekordbox → Serato)

| Élément Rekordbox | Transféré vers Serato ? |
|---|---|
| Playlists (depuis l'export XML) | **Oui**, en crates |
| Hot Cues (pads A à H) | **Oui** : emplacement, position, couleur, nom |
| Boucles (hot loops, puis memory loops) | **Oui**, 8 emplacements de boucle Serato au maximum ; les boucles en trop sont signalées |
| Memory Cues | Non : pas d'équivalent dans Serato (signalés dans l'aperçu) |
| Marqueurs Fade-in / Fade-out / Load | Non (signalés dans l'aperçu) |
| **Beatgrids** | **Non : le transfert des Beatgrids n'est pas implémenté.** Serato utilise sa propre analyse. |
| Analyses (forme d'onde, tonalité, BPM) | Non |
| Marqueurs des fichiers **WAV** | Non (le WAV reste utilisable dans les crates) |

- Serato DJ Pro doit être **fermé** pendant le transfert. Si un morceau n'affiche pas ses
  marqueurs, relis ses tags dans Serato.
- Les morceaux doivent être sur le **même disque** que le dossier `_Serato_`.
- Les marqueurs Serato que Rekordbox ne définit pas sont conservés.
- Le transfert écrit le bloc `Serato Markers2` et met à jour l'ancien bloc
  `Serato Markers_` lorsqu'il existe déjà : Serato DJ Pro le lit en priorité pour les
  premiers pads. C'était la cause des Hot Cues manquants en RC1 (voir `SERATO_RC2.md`).
- **FLAC** : les marqueurs ne sont écrits que dans un FLAC déjà initialisé par Serato
  (morceau ouvert ou analysé au moins une fois dans Serato). Sinon il est signalé par le
  Diagnostic.

## 4. Formats audio pris en charge

| Format | Index, recherche, qualité | Tags (Tag Studio, MusicGenre, lots) | Crates Serato | Marqueurs Serato |
|---|---|---|---|---|
| MP3 | Oui | Oui (version ID3 d'origine conservée) | Oui | **Oui** |
| AIFF / AIF | Oui | Oui | Oui | **Oui** |
| FLAC | Oui | Oui | Oui | **Oui** (FLAC initialisé par Serato) |
| M4A (AAC, ALAC) | Oui | Oui | Oui | Non |
| WAV | Oui | Oui | Oui | Non |
| AAC brut (.aac) | Oui | Lecture ; écriture refusée sans altérer le fichier | Oui | Non |
| OGG, Opus, WMA, APE, WavPack, MPC | Indexés | Selon la prise en charge de Mutagen, non qualifiés | — | Non |

Les formats marqués « Oui » pour les tags sont couverts par les tests automatiques (écriture
puis contrôle que l'audio décodé est identique et que la restauration rend le fichier
d'origine).
