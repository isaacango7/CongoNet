#!/usr/bin/env python3
"""Génère les icônes de l'interface de CongoSearch (res/drawable/ic_*.xml).

Jeu d'icônes propre au projet : traits de 1,8 dp à bouts ronds sur une grille de 24 dp.
Les fichiers produits sont versionnés ; relancer ce script seulement pour ajouter ou retoucher une icône :

    python3 mobile/congosearch/outils/icones.py
"""
import math
import os

DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "src", "main", "res", "drawable")


def cercle(cx, cy, r):
    return f"M{cx - r},{cy} A{r},{r} 0 1 0 {cx + r},{cy} A{r},{r} 0 1 0 {cx - r},{cy} Z"


def etoile(cx, cy, rayon, creux=0.382):
    points = []
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        r = rayon if i % 2 == 0 else rayon * creux
        points.append(f"{cx + r * math.cos(angle):.2f},{cy + r * math.sin(angle):.2f}")
    return "M" + " L".join(points) + " Z"


POINT = "v0.01"  # un point : trait de longueur nulle à bouts ronds

# nom → liste de tracés ; un tracé préfixé par « = » est rempli au lieu d'être tracé.
ICONES = {
    "back": ["M14.5,5.5 L8,12 L14.5,18.5"],
    "forward": ["M9.5,5.5 L16,12 L9.5,18.5"],
    "arrow_left": ["M19.5,12 H5", "M11,6 L5,12 L11,18"],
    "reload": ["M19,12 A7,7 0 1 1 16.95,7.05", "M17.2,3.4 V7.3 H13.3"],
    "close": ["M6.5,6.5 L17.5,17.5", "M17.5,6.5 L6.5,17.5"],
    "lock": ["M6.5,11 H17.5 A1.5,1.5 0 0 1 19,12.5 V18.5 A1.5,1.5 0 0 1 17.5,20 H6.5 A1.5,1.5 0 0 1 5,18.5 V12.5 A1.5,1.5 0 0 1 6.5,11 Z",
             "M8.5,11 V8 A3.5,3.5 0 0 1 15.5,8 V11"],
    "warning": ["M12,4.5 L20.5,19 H3.5 Z", "M12,10 V14", "M12,16.6 " + POINT],
    "info": [cercle(12, 12, 8.5), "M12,11.2 V16.4", "M12,7.9 " + POINT],
    "alert": [cercle(12, 12, 8.5), "M12,7.6 V12.8", "M12,16.1 " + POINT],
    "menu": ["M12,5.5 " + POINT, "M12,12 " + POINT, "M12,18.5 " + POINT],
    "plus": ["M12,5 V19", "M5,12 H19"],
    "star": [etoile(12, 12.6, 8.6)],
    "star_full": ["=" + etoile(12, 12.6, 9.2)],
    "history": [cercle(12, 12, 8.5), "M12,7.5 V12 L15.2,14"],
    "download": ["M12,4 V15", "M7.5,10.5 L12,15 L16.5,10.5", "M5,19.5 H19"],
    "search": [cercle(10.5, 10.5, 6.5), "M15.3,15.3 L20,20"],
    "share": ["M12,3.5 V14.5", "M8,7.5 L12,3.5 L16,7.5", "M6,11.5 V18 A1.5,1.5 0 0 0 7.5,19.5 H16.5 A1.5,1.5 0 0 0 18,18 V11.5"],
    "home": ["M4,11 L12,4 L20,11", "M6,9.5 V19.5 H18 V9.5"],
    "settings": ["M4,7 H12.5", "M17.5,7 H20", "M4,17 H6.5", "M11.5,17 H20", cercle(15, 7, 2.3), cercle(9, 17, 2.3)],
    "private": ["M3.5,9 C6,7.4 9.2,7.6 12,9.2 C14.8,7.6 18,7.4 20.5,9 C20.5,13.6 18.6,16.2 16,16.2 C14,16.2 13.2,14.2 12,14.2 C10.8,14.2 10,16.2 8,16.2 C5.4,16.2 3.5,13.6 3.5,9 Z",
                "M7.3,11.6 H9.6", "M14.4,11.6 H16.7"],
    "desktop": ["M4,5.5 H20 V16 H4 Z", "M9,19.5 H15", "M12,16 V19.5"],
    "shield": ["M12,3.5 L19,6 V11.5 C19,15.5 16,19 12,20.5 C8,19 5,15.5 5,11.5 V6 Z", "M9,11.8 L11.2,14 L15,10"],
    "trash": ["M5,7 H19", "M9.5,7 V4.5 H14.5 V7", "M7,7 L7.8,19.5 H16.2 L17,7", "M10.5,10.5 V16", "M13.5,10.5 V16"],
    "check": ["M5,12.5 L10,17.5 L19,7"],
    "globe": [cercle(12, 12, 8.5), "M3.5,12 H20.5", "M12,3.5 C8.8,6.5 8.8,17.5 12,20.5 C15.2,17.5 15.2,6.5 12,3.5"],
    "camera": ["M4,8 H7.5 L9,5.5 H15 L16.5,8 H20 V18.5 H4 Z", cercle(12, 13.2, 3.2)],
    "mic": ["M12,4 A2.5,2.5 0 0 0 9.5,6.5 V11.5 A2.5,2.5 0 0 0 14.5,11.5 V6.5 A2.5,2.5 0 0 0 12,4 Z", "M6.5,11.5 A5.5,5.5 0 0 0 17.5,11.5", "M12,17 V20"],
    "location": ["M12,21 C8,16.5 5.5,13.5 5.5,10 A6.5,6.5 0 0 1 18.5,10 C18.5,13.5 16,16.5 12,21 Z", cercle(12, 10, 2.2)],
    "copy": ["M9,9 H19 V20 H9 Z", "M5,15 V4 H15"],
    "image": ["M4,5 H20 V19 H4 Z", "M4,15.5 L9,11 L13,14.5 L16,12 L20,15.5", "M15.5,8.5 " + POINT],
    "text_size": ["M4,18 L8.5,6 L13,18", "M5.6,14 H11.4", "M15,18 L17.75,11 L20.5,18", "M16,15.5 H19.5"],
    "theme": ["M19,14.5 A7.5,7.5 0 1 1 9.5,5 A6,6 0 0 0 19,14.5 Z"],
    "edit": ["M5,19 L5.8,15.2 L15.5,5.5 L18.5,8.5 L8.8,18.2 Z", "M13.5,7.5 L16.5,10.5"],
    "open_new": ["M13,5 H19 V11", "M19,5 L11,13", "M17,14 V19 H5 V7 H10"],
    "print": ["M7,9 V4.5 H17 V9", "M7,16.5 H5 V9 H19 V16.5 H17", "M7,13.5 H17 V19.5 H7 Z"],
    "add_home": ["M7,3.5 H17 V20.5 H7 Z", "M12,9 V15", "M9,12 H15"],
    "chat": ["M6,5 H18 A2,2 0 0 1 20,7 V14 A2,2 0 0 1 18,16 H10 L6,19.5 V16 A2,2 0 0 1 4,14 V7 A2,2 0 0 1 6,5 Z"],
    "play": ["M5,6 H19 A1.5,1.5 0 0 1 20.5,7.5 V16.5 A1.5,1.5 0 0 1 19,18 H5 A1.5,1.5 0 0 1 3.5,16.5 V7.5 A1.5,1.5 0 0 1 5,6 Z", "M10,9.3 V14.7 L15,12 Z"],
    "person": [cercle(12, 8, 3.5), "M5,20 C5,16.5 8,14.5 12,14.5 C16,14.5 19,16.5 19,20"],
    "console": ["M4,5.5 H20 V18.5 H4 Z", "M7.5,10 L10.5,12.5 L7.5,15", "M12.5,15 H16"],
    "fill_in": ["M17,7 L7,17", "M7,10 V17 H14"],
    "up": ["M6,14.5 L12,8.5 L18,14.5"],
    "down": ["M6,9.5 L12,15.5 L18,9.5"],
    "file": ["M7,3.5 H14 L18,7.5 V20.5 H7 Z", "M14,3.5 V7.5 H18"],
    "cookie": [cercle(12, 12, 8.5), "M9,9 " + POINT, "M14.5,10.5 " + POINT, "M10,14.5 " + POINT, "M15,15 " + POINT],
    "code": ["M9,7 L4,12 L9,17", "M15,7 L20,12 L15,17"],
    "bookmark": ["M7,4 H17 V20 L12,16 L7,20 Z"],
    "network": [cercle(12, 12, 2.2), "M6.3,6.3 A8,8 0 0 0 6.3,17.7", "M17.7,6.3 A8,8 0 0 1 17.7,17.7"],
}

MODELE = """<?xml version="1.0" encoding="utf-8"?>
<!-- Généré par mobile/congosearch/outils/icones.py : ne pas modifier à la main. -->
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="24dp"
    android:height="24dp"
    android:viewportWidth="24"
    android:viewportHeight="24">
{traces}</vector>
"""

TRAIT = """    <path
        android:pathData="{d}"
        android:strokeColor="#FF000000"
        android:strokeWidth="{epaisseur}"
        android:strokeLineCap="round"
        android:strokeLineJoin="round" />
"""

PLEIN = """    <path
        android:pathData="{d}"
        android:fillColor="#FF000000" />
"""


def main():
    os.makedirs(DOSSIER, exist_ok=True)
    for nom, traces in sorted(ICONES.items()):
        corps = ""
        for trace in traces:
            if trace.startswith("="):
                corps += PLEIN.format(d=trace[1:])
            else:
                # Les points (menu, repères) sont un peu plus gros que les traits.
                epaisseur = "2.6" if trace.endswith(POINT) else "1.8"
                corps += TRAIT.format(d=trace, epaisseur=epaisseur)
        with open(os.path.join(DOSSIER, f"ic_{nom}.xml"), "w", encoding="utf-8") as sortie:
            sortie.write(MODELE.format(traces=corps))
    print(f"{len(ICONES)} icônes écrites dans {os.path.normpath(DOSSIER)}")


if __name__ == "__main__":
    main()
