# Compatibilité et limites — PERFORMANCE 3.1.0 RC1

Ce tableau dit ce qui a été **essayé**, et non ce qui est garanti. Tous les essais ont utilisé des bibliothèques fictives ou des copies.

## Environnement

| Élément | État |
| --- | --- |
| Windows 11 x64 | Essayé, sur l'ordinateur de test seulement |
| Windows 10 | Non qualifié |
| Serato DJ Pro 5.2.0 | Playlists, Hot Cues et boucles vérifiés dans Serato, sur le périmètre testé |
| Autres versions de Serato, dont 3, 4 et Lite | Non qualifiées |
| Rekordbox | Synchronisation vérifiée par des tests automatisés et sur des copies de bibliothèque. Repères non revérifiés dans Rekordbox avec la 3.1 |
| Écriture dans une bibliothèque DJ réelle | **Non qualifiée** |

Une mise à jour de Rekordbox ou de Serato peut changer leur comportement : leurs formats ne sont pas documentés officiellement.

## Rekordbox → Serato

| Élément | Transféré ? |
| --- | --- |
| Playlists | Oui |
| Hot Cues A à H | Oui pour MP3 et AIFF, et pour certains FLAC (voir plus bas) |
| Boucles | Oui, huit au maximum par morceau. Les autres sont signalées |
| Memory Cues | Non, signalés dans l'aperçu |
| Beatgrids | Non. Serato utilise sa propre analyse |
| Marqueurs des WAV et des M4A | Non. Les morceaux apparaissent dans les playlists |
| Marqueurs des FLAC | Seulement si un Hot Cue a déjà été posé sur le morceau dans Serato |

Les morceaux et le dossier `_Serato_` doivent être sur le même disque.

**Où Serato lit sa bibliothèque.** Sur le disque du dossier Musique de Windows, même déplacé : `Musique\_Serato_`. Sur un autre disque : `_Serato_` à la
racine. Avec Serato 5, LBR refuse un dossier que Serato ignorerait ou n'a pas encore créé. Un cas douteux demande ton accord.

## Fichiers audio

- Les pochettes des fichiers OGG et Opus ne peuvent pas être modifiées : l'écriture échoue et le fichier reste intact.
- L'écriture des tags dans un `.aac` brut est refusée, sans toucher au fichier.
- Un fichier dont le chemin dépasse 259 caractères est signalé, jamais modifié.

## Espace disque

Chaque écriture crée une sauvegarde, jamais supprimée automatiquement. Prévois autant d'espace libre que les fichiers audio que tu vas modifier.

## Windows peut bloquer le logiciel

Il n'est pas signé. SmartScreen peut afficher un avertissement. Le Contrôle intelligent des applications, s'il est actif, bloque LBR dès le lancement, et
rien n'est écrit. Laisse cette protection activée : cette version ne convient alors pas à ton PC.
