Ce script analyse un modèle UPPAAL (.xml) et détecte les loops potentiellement zéno.

---------------------------------------------------
INSTALLATION
---------------------------------------------------

1) installer Python 3.10+ (normalement tu l’as)

2) installer les libs nécessaires :
pip install networkx lxml

---------------------------------------------------
UTILISATION
---------------------------------------------------

python zeno_checker.py MON_MODELE.xml