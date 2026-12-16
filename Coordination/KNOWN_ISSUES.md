# Limites connues
Alpha 2.2 : restauration intégrée absente; lot non atomique, récupération après interruption limitée; protection externe ANLZ et export USB après import automatique à qualifier; autres modules volontairement désactivés durant le pilote. Chrome a signalé l'ancien paquet Alpha 2; aucun verdict officiel de réexamen Google établi. La qualification de grandes bibliothèques reste à faire.

- Alpha 3.1 : la qualification exige huit pistes locales existantes avant import; une bibliothèque vide ou trop peu peuplée peut être refusée. Correctif A3-002 r1 en préparation. Ne pas contourner les contrôles ni amorcer la base réelle pour passer la qualification.

- Alpha 3.2 r1 : le démarrage à froid atteint le contrôle de paire/identité mais le refuse sur la bibliothèque de test réelle. Le message générique ne distingue pas la cause. A3-002 r2 en cours de coordination, aucune suppression de fichiers ni désactivation des gardes.

- Diagnostic réel Alpha 3.2 : neuf entrées XML-only, zéro autre écart, source inchangée. Cause du décalage à classifier (tombstones ou autres); ne pas ignorer ni supprimer arbitrairement les nœuds.

- Alpha 3.3 A3-003 : divergence XML-only sans ligne SQLite, cause de création/variation non démontrée. Développement approuvé pour réconciliation contrôlée du cas borné ; conserver blocage si sûreté ou retour arrière non démontrable.
