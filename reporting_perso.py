
import json
import re
import sys
from pathlib import Path

import anthropic
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

DOSSIER = Path(__file__).parent
# Catégories proposées par défaut ; celles présentes dans le CSV sont ajoutées
CATEGORIES = ["Salaires", "Loyer", "Logiciels", "Marketing", "Déplacements", "Télécom",
              "Fournitures", "Assurances", "Impôts et taxes", "Frais bancaires", "Autre"]


def lire_csv(chemin):
    df = pd.read_csv(chemin, sep=None, engine="python", encoding="utf-8-sig", dtype=str)
    df.columns = df.columns.str.strip().str.lower()
    manquantes = {"date", "libelle", "categorie", "montant_eur"} - set(df.columns)
    if manquantes:
        sys.exit(f"Colonnes manquantes : {', '.join(sorted(manquantes))}")
    montants = df["montant_eur"].str.replace(r"\s", "", regex=True).str.replace(",", ".")
    df["montant_eur"] = pd.to_numeric(montants, errors="coerce")
    iso = df["date"].str.match(r"\d{4}-", na=False)
    dates = pd.to_datetime(df["date"].where(iso), format="ISO8601", errors="coerce")
    autres = pd.to_datetime(df["date"].where(~iso), format="%d/%m/%Y", errors="coerce")
    df["date"] = dates.fillna(autres).dt.strftime("%Y-%m-%d")
    if df[["date", "libelle", "montant_eur"]].isna().any().any():
        sys.exit("Certaines lignes ont une date, un libellé ou un montant illisible.")
    df["categorie"] = df["categorie"].str.strip().replace("", float("nan"))
    return df


def totaux_par_categorie(df):
    depenses = df[df["montant_eur"] < 0]
    total = (-depenses.groupby("categorie")["montant_eur"].sum()).sort_values(ascending=False)
    somme = total.sum()
    tableau = pd.DataFrame({"total_eur": total.round(2), "part_%": (total / somme * 100).round(1)})
    tableau.loc["TOTAL"] = [round(somme, 2), 100.0]
    return tableau


def demander(consigne, contenu, modele):
    reponse = anthropic.Anthropic().messages.create(
        model=modele,
        max_tokens=8000,
        system=consigne,
        messages=[{"role": "user", "content": contenu}],
    )
    texte = "".join(bloc.text for bloc in reponse.content if bloc.type == "text")
    if reponse.stop_reason == "max_tokens":
        texte += "\n[Réponse coupée : augmente max_tokens]"
    return texte


def completer_categories(df):
    vides = df["categorie"].isna()
    df["classe_par_ia"] = vides
    categories = sorted(set(CATEGORIES) | set(df["categorie"].dropna()))
    libelles = sorted(df.loc[vides, "libelle"].unique())
    if not libelles:
        return df
    texte = demander(
        f"Classe chaque libellé bancaire dans une catégorie parmi : {', '.join(categories)}. "
        'Réponds uniquement en JSON : {"libellé": "catégorie"}.',
        "\n".join(libelles),
        "claude-haiku-5-5",
    )
    try:
        choix = json.loads(texte[texte.index("{"):texte.rindex("}") + 1])
    except ValueError:
        print("Réponse de l'IA illisible : lignes classées dans 'Autre'.")
        choix = {}
    df.loc[vides, "categorie"] = df.loc[vides, "libelle"].map(
        lambda nom: choix.get(nom) if choix.get(nom) in categories else "Autre"
    )
    return df


def tableaux(df):
    depenses = df[df["montant_eur"] < 0].copy()
    depenses["montant"] = -depenses["montant_eur"]
    mois = depenses["date"].str[:7]

    detail = depenses.pivot_table(index=["categorie", "libelle"], columns=mois,
                                  values="montant", aggfunc="sum", fill_value=0)
    detail["Total"] = detail.sum(axis=1)

    par_mois = depenses.pivot_table(index="categorie", columns=mois,
                                    values="montant", aggfunc="sum", fill_value=0)
    par_mois.loc["TOTAL DÉPENSES"] = par_mois.sum()
    mois_tous = df["date"].str[:7]
    revenus = df[df["montant_eur"] > 0].groupby(mois_tous)["montant_eur"].sum()
    resultat = df.groupby(mois_tous)["montant_eur"].sum()
    for nom, serie in (("Revenus", revenus), ("Résultat", resultat)):
        for m in par_mois.columns.union(serie.index):
            par_mois.loc[nom, m] = serie.get(m, 0)
    par_mois = par_mois.fillna(0)

    return [
        ("1. Détail de toutes les dépenses (EUR)", "detail", detail),
        ("2. Vue par mois (EUR)", "mois", par_mois),
        ("3. Répartition en pourcentages", "pourcentages", totaux_par_categorie(df)),
    ]


def paragraphes(texte, styles):
    blocs = []
    for ligne in texte.splitlines():
        ligne = escape(ligne.strip().lstrip("#").strip())
        if ligne:
            ligne = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", ligne)
            blocs.append(Paragraph(ligne, styles["BodyText"]))
    return blocs


def tableau_pdf(donnees, largeur, styles):
    petit = styles["BodyText"].clone("petit", fontSize=7.5, leading=9)
    donnees = donnees.reset_index()
    lignes = [[str(c) for c in donnees.columns]]
    for ligne in donnees.itertuples(index=False):
        lignes.append([f"{v:,.1f}".replace(",", " ") if isinstance(v, float)
                       else f"{v:,}".replace(",", " ") if isinstance(v, int)
                       else str(v) for v in ligne])
    nb_texte = sum(donnees[c].dtype.kind not in "if" for c in donnees.columns)
    nb_nombres = len(donnees.columns) - nb_texte
    if nb_nombres:
        large_texte = largeur * (0.55 if nb_texte == 2 else 0.3)
        largeurs = [large_texte / nb_texte] * nb_texte
        largeurs += [(largeur - large_texte) / nb_nombres] * nb_nombres
    else:
        largeurs = [largeur / nb_texte] * nb_texte
    cellules = [[Paragraph(escape(v), petit) for v in ligne] for ligne in lignes]
    t = Table(cellules, colWidths=largeurs, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde6f0")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return t


def creer_pdf(chemin, contexte, classees, sections, commentaires):
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(chemin), pagesize=A4, leftMargin=36, rightMargin=36)
    contenu = [Paragraph("Analyse des dépenses", styles["Title"]),
               Paragraph(escape(contexte), styles["BodyText"])]
    for titre, cle, donnees in sections:
        contenu += [CondPageBreak(120), Paragraph(titre, styles["Heading2"]),
                    tableau_pdf(donnees, doc.width, styles), Spacer(1, 8)]
        contenu += paragraphes(commentaires.get(cle, ""), styles)
    contenu.append(Paragraph("4. Pistes d'économies", styles["Heading2"]))
    contenu += paragraphes(commentaires.get("economies", ""), styles)
    if not classees.empty:
        contenu.append(Paragraph("Annexe : catégories devinées par l'IA", styles["Heading2"]))
        contenu.append(tableau_pdf(classees.set_index("libelle"), doc.width, styles))
    contenu += [Spacer(1, 12), Paragraph(
        "<i>Commentaires générés par IA : à vérifier avant toute décision.</i>",
        styles["BodyText"])]
    doc.build(contenu)


def main():
    chemin = Path(sys.argv[1]) if len(sys.argv) > 1 else DOSSIER / "depenses_fictives.csv"
    contexte = sys.argv[2] if len(sys.argv) > 2 else "Activité et pays non précisés"
    df = completer_categories(lire_csv(chemin))
    classees = df.loc[df["classe_par_ia"], ["libelle", "categorie"]].drop_duplicates()
    sections = tableaux(df)

    print("Rédaction des commentaires...")
    texte = demander(
        "Tu es un consultant financier. "
        f"Entreprise : {contexte}. "
        "Rédige en français, de façon détaillée, quatre parties entre ces balises : "
        "<detail></detail> : les dépenses les plus lourdes, celles qui changent, les doublons possibles. "
        "<mois></mois> : l'évolution d'un mois sur l'autre et les questions à se poser. "
        "<pourcentages></pourcentages> : le poids de chaque catégorie et ce qu'on peut vraiment réduire. "
        "<economies></economies> : jusqu'à 6 actions classées par utilité, chacune avec la dépense, "
        "le montant actuel, l'alternative, ce qu'on perd et ce qu'il faut vérifier. "
        "Écris des paragraphes simples, sans tableau. N'invente aucun chiffre, tarif ni cause.",
        "\n\n".join(f"{titre}\n{donnees.to_string()}" for titre, _, donnees in sections),
        "claude-sonnet-5-6",
    )
    commentaires = {}
    for cle in ("detail", "mois", "pourcentages", "economies"):
        trouve = re.search(rf"<{cle}>(.*?)</{cle}>", texte, re.S)
        if trouve:
            commentaires[cle] = trouve.group(1)
    if len(commentaires) < 4:
        commentaires = {"economies": re.sub(r"</?(detail|mois|pourcentages|economies)>", "", texte)}

    sortie = DOSSIER / "rapport.pdf"
    creer_pdf(sortie, contexte, classees, sections, commentaires)
    print(f"Rapport créé : {sortie}")


if __name__ == "__main__":
    main()