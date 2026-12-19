"""Visualisation commune des résultats autorisés : quiz, ateliers et écrits.

Conserver les graphiques et libellés de la synthèse QCM. Chaque rendu possède sa
propre figure, jamais de graphique global partagé entre deux consultations.
"""
import math
from typing import Any, Dict, List

from matplotlib.figure import Figure
import streamlit as st


def compute_domain_summary(details: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    summary: Dict[str, Dict[str, Any]] = {}

    for answer in details:
        if answer.get("question_type") == "self_assessment":
            continue
        domain = answer.get("domain") or "Non classé"
        item = summary.setdefault(
            domain,
            {
                "score": 0.0,
                "max_score": 0.0,
                "manual_count": 0,
                "total_questions": 0,
                "incorrect_questions": [],
                "remediations": set(),
                "objectives": set(),
                "concepts": set(),
            },
        )

        item["total_questions"] += 1

        if answer.get("is_correct") is None:
            item["manual_count"] += 1
        else:
            item["score"] += float(answer.get("score") or 0)
            item["max_score"] += float(answer.get("max_points", 1))
            if not answer.get("is_correct"):
                item["incorrect_questions"].append(answer)

        remediation = (answer.get("remediation") or "").strip()
        if remediation and (answer.get("is_correct") is False):
            item["remediations"].add(remediation)

        objective = (answer.get("learning_objective") or "").strip()
        if objective:
            item["objectives"].add(objective)

        concept = (answer.get("concept_evaluated") or "").strip()
        if concept and (answer.get("is_correct") is False):
            item["concepts"].add(concept)

    for item in summary.values():
        if item["max_score"]:
            item["percentage"] = round((item["score"] / item["max_score"]) * 100, 1)
        else:
            item["percentage"] = 0.0
        item["remediations"] = sorted(item["remediations"])
        item["objectives"] = sorted(item["objectives"])
        item["concepts"] = sorted(item["concepts"])

    # Identical ordering across the quiz, the written paper and their selection.
    return dict(sorted(summary.items(), key=lambda pair: str(pair[0]).casefold()))


def compute_cognitive_summary(details: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    summary: Dict[str, Dict[str, Any]] = {}

    for answer in details:
        if answer.get("question_type") in ("self_assessment", "written"):
            continue
        level = answer.get("cognitive_level") or "Non renseigné"
        item = summary.setdefault(level, {"score": 0.0, "max_score": 0.0, "manual_count": 0, "total_questions": 0})
        item["total_questions"] += 1

        if answer.get("is_correct") is None:
            item["manual_count"] += 1
        else:
            item["score"] += float(answer.get("score") or 0)
            item["max_score"] += float(answer.get("max_points", 1))

    for item in summary.values():
        if item["max_score"]:
            item["percentage"] = round((item["score"] / item["max_score"]) * 100, 1)
        else:
            item["percentage"] = 0.0

    return summary


def _chart_labels_values(summary: Dict[str, Dict[str, Any]]) -> tuple[List[str], List[float]]:
    labels = []
    values = []
    for label, data in summary.items():
        if data.get("max_score", 0) > 0:
            labels.append(label)
            values.append(float(data.get("percentage", 0)))
    return labels, values


def render_pie_chart(domain_summary: Dict[str, Dict[str, Any]]) -> None:
    labels, _ = _chart_labels_values(domain_summary)
    if not labels:
        st.info("Camembert indisponible : aucun domaine noté.")
        return

    # Le camembert représente la part relative des points obtenus par domaine.
    point_labels = []
    point_values = []
    for label, data in domain_summary.items():
        if data.get("score", 0) > 0:
            point_labels.append(label)
            point_values.append(float(data.get("score", 0)))

    if not point_values:
        st.info("Aucun point obtenu à répartir.")
        return

    fig = Figure(figsize=(4.8, 4.8))
    ax = fig.subplots()
    # The same domain keeps its colour across modalities, even with zero points.
    palette = {"Domaine 1": "#2676a5", "Domaine 2": "#edac52", "Domaine 3": "#1c826a"}
    colors = [palette.get(name, f"C{i % 10}") for i, name in enumerate(point_labels)]
    _, _, texts = ax.pie(
        point_values, labels=point_labels, colors=colors,
        autopct=lambda pct: f"{pct:.1f}".replace(".", ",").removesuffix(",0") + " %",
        startangle=90, wedgeprops={"linewidth": 1.1, "edgecolor": "white"},
    )
    for txt, color in zip(texts, colors):
        txt.set_color("#132f40" if color == "#edac52" else "white")
        txt.set_weight("bold")
    ax.axis("equal")
    st.pyplot(fig)


def render_radar_chart(domain_summary: Dict[str, Dict[str, Any]]) -> None:
    labels, values = _chart_labels_values(domain_summary)
    if len(labels) < 2:
        st.info("Radar indisponible : il faut au moins 2 domaines renseignés.")
        return

    angles = [n / float(len(labels)) * 2 * math.pi for n in range(len(labels))]
    values_closed = values + values[:1]
    angles_closed = angles + angles[:1]

    fig = Figure(figsize=(5.8, 5.8))
    ax = fig.add_subplot(111, polar=True)
    ax.plot(angles_closed, values_closed, linewidth=2)
    ax.fill(angles_closed, values_closed, alpha=0.15)
    ax.set_xticks(angles)
    ax.set_xticklabels(labels)
    for label, angle in zip(ax.get_xticklabels(), angles):
        x = math.cos(angle)
        label.set_ha("left" if x > .22 else "right" if x < -.22 else "center")
    ax.grid(color="#ccd9df", linewidth=0.8)
    ax.spines["polar"].set_color("#9bafb9")
    ax.set_ylim(0, 100)
    ax.set_yticks([20, 40, 60, 80, 100])
    ax.set_yticklabels(["20", "40", "60", "80", "100"])
    st.pyplot(fig)


def render_cognitive_bar_chart(cognitive_summary: Dict[str, Dict[str, Any]]) -> None:
    labels, values = _chart_labels_values(cognitive_summary)
    if not labels:
        st.info("Graphique cognitif indisponible : aucun niveau cognitif corrigé automatiquement.")
        return

    fig = Figure(figsize=(7, 3.8))
    ax = fig.subplots()
    ax.bar(labels, values)
    ax.set_ylim(0, 100)
    ax.set_ylabel("Réussite (%)")
    ax.set_xlabel("Compétence cognitive")
    ax.set_title("Résultat par compétence cognitive")
    for index, value in enumerate(values):
        ax.text(index, min(value + 2, 100), f"{value:.0f}%", ha="center")
    for tick in ax.get_xticklabels():
        tick.set_rotation(20)
        tick.set_ha("right")
    st.pyplot(fig)


def render_domain_table(domain_summary: Dict[str, Dict[str, Any]]) -> None:
    rows = []
    for domain, data in sorted(domain_summary.items(), key=lambda kv: kv[1].get("percentage", 0)):
        rows.append(
            {
                "Domaine": domain,
                "Réussite": f"{data.get('percentage', 0)}%" if data.get("max_score") else "Non évalué",
                "Score": (f"{round(data.get('score', 0), 2)} / {round(data.get('max_score', 0), 2)}"
                          if data.get("max_score") else "—"),
                "Questions": data.get("total_questions", 0),
                "À corriger": data.get("manual_count", 0),
            }
        )

    if rows:
        st.dataframe(rows, width="stretch", hide_index=True)
    else:
        st.info("Aucun domaine exploitable.")


def render_result_visuals(domain_summary, cognitive_summary, rows, *, export_table=False):
    """Même ordre dans la synthèse globale et dans chaque restitution des deux rôles."""
    from utils.subdomain_chart import render_subdomains

    st.markdown("### Visualisation des résultats")
    labels, values = _chart_labels_values(domain_summary)
    if len(labels) > 1:
        chart_col1, chart_col2 = st.columns(2)
        with chart_col1:
            st.markdown("#### Répartition des points obtenus")
            render_pie_chart(domain_summary)
        with chart_col2:
            st.markdown("#### Radar par domaine")
            render_radar_chart(domain_summary)
    elif labels:
        # Un secteur à 100 % serait trompeur, quelle que soit la note de l'atelier.
        st.markdown("#### Réussite du domaine")
        st.text(f"{labels[0]} · {values[0]:g} %")
        st.progress(min(max(values[0] / 100, 0), 1))
    else:
        st.info("Aucun domaine noté pour cette sélection.")

    render_subdomains(rows, export_table=export_table)
    st.markdown("### Résultat par domaine")
    render_domain_table(domain_summary)
    # An essay question's format is not evidence of a cognitive competency.
    if cognitive_summary and any(
        item.get("question_type") not in ("written", "self_assessment") for item in rows
    ):
        st.markdown("#### Compétences cognitives")
        render_cognitive_bar_chart(cognitive_summary)
