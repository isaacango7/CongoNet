# Validation CongoChat 0.2 — 27 septembre 2026

- Suite Wanet complète : 47 tests réussis (comptes, console, MyTube, CongoChat).
- Après le dernier ajustement du relais : 16 tests CongoChat réussis, incluant le
  nouveau test de base de données ralentie. Cela couvre 48 tests distincts.
- Audio TLS : une minute de trames PCM bidirectionnelles, silence initial de
  sept secondes, fragmentation TCP, remplacement d’une connexion et expiration
  d’un correspondant absent. Le contrôle de session ralenti ne bloque pas le flux.
- Profils : édition, accès authentifié aux photos, invisibilité pour un tiers,
  masquage des présences et statuts côté serveur, confidentialité des reçus.
- Médias : conservation temporaire, vérification avant accusé de téléchargement,
  purge après tous les destinataires, écoute d’un vocal après téléchargement.
- Compilation Android et Android Lint : réussis, sans erreur bloquante. Les
  avertissements restants portent notamment sur les libellés français intégrés,
  certaines API historiques et l’accessibilité des gestes personnalisés.
- Le paquet conserve `com.wanet.congochat`, avec versionCode 2 / versionName 0.2.0.

## Vérification sur le Tecno Camon 40 / Android 16

Aucun téléphone n’était connecté par ADB pendant cette construction. Les tests
serveur ne mesurent ni l’annulation d’écho réelle, ni la latence du microphone du
Tecno, ni son rendu à l’écran. La validation appareil reste nécessaire :

1. Mettre à jour les deux téléphones sans désinstaller l’ancienne version, et
   redémarrer le serveur HTTPS Wanet.
2. Ouvrir une discussion, afficher le clavier, taper plusieurs lignes, le fermer
   et le rouvrir. Le compositeur et le bouton Envoyer doivent rester visibles.
3. Appeler dans les deux sens pendant plusieurs minutes. Vérifier écouteur,
   haut-parleur, micro coupé, retour à la discussion et raccrochage.
4. Couper brièvement le Wi-Fi pendant l’appel et le rétablir ; contrôler la
   reconnexion. Le serveur finit par terminer un appel dont un participant reste
   absent, même si l’autre est toujours connecté.
5. Envoyer une image et une vidéo ; suivre la progression, télécharger et lire
   directement dans CongoChat. L’ouverture d’une application externe n’est plus
   le comportement par défaut.
6. Enregistrer un vocal en maintenant le micro, glisser vers le haut pour le
   verrouiller, essayer pause/reprise et préécoute. Vérifier lecture, déplacement,
   vitesse 1×/1,5×/2× et confirmation d’écoute chez l’émetteur.
7. Modifier le profil puis masquer présence, photo, statuts et reçus. Vérifier le
   résultat depuis l’autre compte, pas seulement depuis l’écran de réglages.
8. Pendant un envoi de fichier, vérifier qu’un nouveau message et un appel entrant
   sont toujours reçus ; essayer les boutons de réponse de notification.

Le protocole reste chiffré en transit par TLS, sans chiffrement de bout en bout.
