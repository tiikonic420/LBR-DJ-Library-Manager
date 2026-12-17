# Licences et crédits — PERFORMANCE 3.0 FINAL

## LBR DJ Library Manager

Les éléments originaux de LBR DJ Library Manager (code, scripts, tests, images propres à
LBR) sont distribués sous **GNU GPL version 3 ou toute version ultérieure**
(`GPL-3.0-or-later`). Texte intégral : `LICENSE.txt` et `Licences/LBR-GPL-3.0.txt`.
Détail et obligations de redistribution : `LICENSING.md` et `REVUE_LICENCES.md` du dépôt.

LBR DJ Library Manager est indépendant d'AlphaTheta / Pioneer DJ et de Serato. Rekordbox et
Serato DJ Pro sont des marques de leurs propriétaires respectifs ; aucun agrément n'est
revendiqué.

## Composants tiers

Ces composants ne sont **pas** développés par LBR. Ils sont intégrés tels quels, avec leurs
licences et leurs auteurs, dont les notices sont livrées dans le dossier `Licences` du paquet
et dans le runtime.

### Moteur de synchronisation Rekordbox

**LBR RekordSync 6.0 — Adaptive Engine** est la couche LBR (planification adaptative,
contrôles, sauvegardes, vérification, reprise). Elle s'appuie sur :

| Composant | Version | Licence | Rôle |
|---|---|---|---|
| rbsync (rekordbox-playlist-sync), Yasi Saps | 0.2.0 | MIT | Planification de la synchronisation des playlists ; source fournie (`Licences/rbsync-source.zip`) |
| pyrekordbox | 0.4.4 | MIT | Accès à la base Rekordbox |
| SQLAlchemy | 2.0.44 | MIT | Accès SQL |
| sqlcipher3-wheels | 0.5.7 | Zlib (module) | Liaison Python de SQLCipher |
| SQLCipher (Zetetic) | 4.12.0 | BSD-3-Clause | Chiffrement de la base SQLite de Rekordbox |
| OpenSSL | 3.5 / 3.6 | Apache-2.0 | Cryptographie de SQLCipher et de Python |

### Autres bibliothèques

| Composant | Version | Licence |
|---|---|---|
| Python (runtime privé) | 3.13 | PSF-2.0 (+ composants incorporés, dont Tcl/Tk) |
| Mutagen | 1.48.1 | GPL-2.0-or-later (source fournie) |
| Pillow | 13.0.0 | MIT-CMU (notice dans le runtime livré) |
| NumPy | 2.2.6 | BSD-3-Clause + notices incorporées |
| bidict | 0.24.1 | MPL-2.0 (sources Python livrées) |
| construct | 2.10.70 | MIT |
| greenlet | 3.2.4 | MIT et PSF-2.0 |
| packaging | 26.3 | Apache-2.0 ou BSD-2-Clause |
| psutil | 7.0.0 | BSD-3-Clause |
| python-dateutil | 2.9.0.post0 | Apache-2.0 ou BSD-3-Clause |
| six | 1.17.0 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| zlib, Expat, XZ Utils | voir `Licences/Native` | Licences propres |

Cette distribution utilise FreeType (https://freetype.org), OpenSSL (https://openssl.org),
SQLCipher de Zetetic et du code XZ Utils (https://tukaani.org/xz/).

## Documentation de référence

Le format des marqueurs Serato a été étudié à partir de la documentation publique de
rétro-ingénierie *serato-tags* et du comportement documenté par le projet Mixxx (documentation consultée ; Serato n'a fourni aucune spécification).

## Sources

Le code source complet, les tests et les scripts de construction sont publiés dans le dépôt
GitHub du projet et joints à la Release, sans surcoût. Les sources de rbsync et de Mutagen
sont fournies dans `Licences`.

Ce document résume une revue technique ; il ne constitue pas un avis juridique.
