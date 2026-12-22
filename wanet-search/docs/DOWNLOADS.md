# Téléchargements

Les gestionnaires de téléchargement sont natifs à chaque plateforme pour que le
téléchargement survive au changement d’onglet.

- **Android** : Android DownloadManager. Une notification système est générée;
  l’onglet Téléchargements relit l’état réel, la taille et le progrès lors de son
  ouverture. Le système contrôle pause/reprise/annulation. Les téléchargements en
  privé sont refusés.
- **iOS/iPadOS et macOS** : WKDownload et choix du dossier local à l’application
  (Documents sur iOS, `~/Downloads/Wanet Search` sur macOS). Les lignes affichent
  pour l’instant l’état terminé/échec; progrès et actions de contrôle restent à
  compléter.
- **Windows** : WebView2 DownloadStarting dirige le fichier vers le dossier
  Downloads Windows. Le panneau liste l’historique local; contrôles de progrès,
  pause/reprise/annulation à compléter.

Les téléchargements privés ne sont pas journalisés sur Android/Windows; les
fichiers sont refusés. Les gestionnaires natifs vérifient toujours TLS et ne
contournent pas le certificat serveur.
