# Analyse de dépenses assistée par IA

À partir d'un export CSV, ce script produit un rapport PDF : tableaux de dépenses, commentaires et pistes d'économies.

**Principe : le code calcule, l'IA commente, l'humain valide.**

## Fonctionnalités

- Classement par l'IA des dépenses sans catégorie, listées en annexe pour vérification
- Détail de chaque dépense, vue mensuelle et répartition en pourcentages
- Commentaires détaillés et pistes d'économies
- Lecture des séparateurs `,` ou `;` et des montants à virgule

## Installation (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "ta_clé_ici"
```

Une clé API Claude avec du crédit est nécessaire.

## Utilisation

```powershell
.venv\Scripts\python reporting_perso.py depenses_fictives.csv "Cabinet de conseil en IA à Maurice"
```

Le rapport est enregistré dans `rapport.pdf`, à côté du script.

## Format du CSV

| Colonne | Contenu |
|---|---|
| `date` | `2026-01-05` ou `05/01/2026` |
| `libelle` | Libellé bancaire |
| `categorie` | Facultative (la colonne doit exister) |
| `montant_eur` | Négatif pour une dépense, positif pour un revenu |

## Données et confidentialité

`depenses_fictives.csv` contient des montants **entièrement inventés**. Les libellés et montants analysés sont envoyés à l'API : n'utilise pas de données réelles sans autorisation.

## Limites

- Les catégories et commentaires générés par l'IA peuvent contenir des erreurs.
- Les tarifs et alternatives proposés ne sont pas vérifiés en ligne.
- Une seule devise (euros).

Projet personnel d'apprentissage, réalisé avec l'aide d'une IA.
