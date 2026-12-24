# Spécification visuelle 0.1.0

Cette spécification précède les écrans finaux. Les captures fournies guident la
hiérarchie et les gestes : chrome de navigateur en haut, suggestions attachées à
la saisie, panneau de profils ancré à l’avatar et nouvel onglet respirant.
CongoSearch reprend ces comportements sans reprendre le logo Google ou ses
éléments de marque.

## Tokens

| Élément | Clair | Sombre |
| --- | --- | --- |
| Fond fenêtre | `#F7F8FA` | `#111315` |
| Surface primaire | `#FFFFFF` | `#1A1D20` |
| Surface secondaire | `#EFF1F3` | `#24282C` |
| Texte principal | `#151719` | `#F4F5F6` |
| Texte secondaire | `#687078` | `#A8B0B7` |
| Accent CongoNet | `#008C78` | `#26B99E` |
| Danger | `#B42318` | `#FF766C` |
| Bordure | `#E2E5E8` | `#30353A` |

Typographie système : SF Pro sur Apple, Roboto sur Android, Segoe UI sur Windows.
Échelle mobile 12/14/16/20/28/36 sp; desktop 12/14/16/20/28/40 px. Grille de
4 px, marges mobiles 20 px, rayon champ 24 px, surfaces 16 px, menus 18 px.

## États et motion

Durées 120–220 ms, courbes natives, réduction du mouvement respectée. Focus
clavier visible, survol desktop discret, zones tactiles mobiles ≥44 dp. Les
chargements utilisent une progression légère et le favicon; aucune animation ne
bloque la saisie ou le retour.

## Écrans

1. **Accueil / bienvenue** : icône loupe noire sur blanc, titre « Explorez CongoNet. »,
   un bouton principal « Commencer ».
2. **Choix du fond** : six vignettes locales accessibles, prévisualisation en
   temps réel, sélection bordée et libellée, « Continuer ».
3. **Compte** : deux choix de même niveau (« Se connecter avec un compte congolais », « Continuer
   sans compte »), option ignorer toujours accessible.
4. **Nouvel onglet** : marque centrée au-dessus d’un champ large; raccourcis en
   grille compacte; services CongoNet en dessous; fond choisi sans effet sur la
   lisibilité.
5. **Navigateur mobile** : barre URL ergonomique, actions retour/suivant/recharger,
   compteur d’onglets et menu en barre basse/haute selon densité; zone web occupe
   le reste.
6. **Onglets mobile** : grille de vignettes, fermeture sur chaque carte, bouton
   nouvel onglet fixé en bas.
7. **Navigateur desktop** : bande d’onglets horizontale puis ligne navigation/
   adresse; contrôles précédent, suivant, actualiser, sécurité, téléchargements,
   profil et menu. Le contenu prend toute la largeur utile.
8. **Comptes** : panneau ancré à l’avatar, compte actif en tête, liste nom/adresse,
   ajouter, mode invité et gérer le compte; le consentement est une étape distincte.
9. **Téléchargements / historique** : lignes compactes groupées par date, icônes
   de type cohérentes, état textuel toujours présent, actions contextuelles.
10. **Paramètres** : navigation par sections sur desktop, liste groupée sur mobile;
    commandes alignées, valeur actuelle visible.
11. **CongoNet indisponible** : illustration réseau abstraite locale, titre
    explicite, « Réessayer » et « Diagnostic réseau », détail technique replié.
12. **Autocomplétion** : liste sous le champ, icône par source (historique,
    favori, domaine, recherche), domaine secondaire et sélection clavier.

## Responsive et accessibilité

En desktop, largeur de la page nouvel onglet max 720 px, centrée horizontalement;
contenu de site sans marges artificielles. Sur fenêtre étroite, onglets en
défilement horizontal et contrôles regroupés. Mode clair/sombre/système; contraste
WCAG AA visé et labels accessibles pour toutes les icônes.

