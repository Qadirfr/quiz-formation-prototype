"""Questions et correction de l'essai interactif CDPO."""
import json
from pathlib import Path

from utils import question_ui
from utils.mark_structured import matching_options
from utils.question_display import learner_display, normalized_display

TITLE = "CDPO Pre-assessment · Essai interactif"
PILOT_GROUP = "test-cdpo"
WIDGET = Path(__file__).with_name("cdpo_widget")
PUBLIC_FIELDS = ("mode", "prompt", "options", "rows", "image", "alt", "zones", "presentation_image")


# Ordre de présentation des cas validés dans l'essai de positionnement.
CASE_NUMBERS = (1, 8, 18, 3, 10, 14, 4, 12, 16, 2, 7, 15, 5, 11, 17, 6, 9, 13, 19, 20)
CASE_IDS = tuple(f"CDPO-PRE-M-{n:02}" for n in CASE_NUMBERS)


def is_prepared_pilot(quiz):
    rows = quiz.get("questions") or []
    return (len(rows) == len(CASE_IDS)
            and {q.get("case_id") for q in rows if isinstance(q, dict)} == set(CASE_IDS))


def from_prepared_quiz(quiz):
    """Relit les questions du quiz préparé en conservant la mise en page de l'essai."""
    import re

    if not is_prepared_pilot(quiz):
        return None
    by_id = {q["case_id"]: q for q in quiz["questions"]}
    questions = []
    for case_id in CASE_IDS:
        q = by_id[case_id]
        item = {
            "id": case_id, "domain": q["domain"], "topic": q["subdomain"],
            "prompt": q["question"], "source": q.get("source_excerpt", ""),
            **{k: q[k] for k in ("explanation", "learning_objective", "cognitive_level", "competency")},
        }
        if q.get("presentation_image"):
            item["presentation_image"] = q["presentation_image"]
        display = normalized_display(q.get("display"))
        if display:
            item["display"] = display
        typ = q["type"]
        if typ == "single_choice":
            options = [v for v in q["options"] if v.rstrip(".") != "Je ne sais pas encore"]
            item.update(mode="single", options=options, key=[ord(q["correct_answer"])-ord("A")])
        elif typ == "branching_scenario":
            nodes = q["scenario_nodes"]
            choices = nodes[0]["choices"]
            options = [c["label"] for c in choices]
            if q["scenario_start"] == "Choix":
                item.update(mode="multiple", options=options,
                            key=[i for i, c in enumerate(choices) if c["score"] > 0])
            else:
                winners = [next(c["label"] for c in node["choices"] if c["score"] > 0) for node in nodes]
                item.update(mode="sort", options=options, rows=[node["prompt"] for node in nodes],
                            key=[options.index(v) for v in winners])
        elif typ == "matching":
            pairs = q["pairs"]
            targets = [pair["right"] for pair in pairs]
            options = sorted(matching_options(q))
            item.update(mode="match", options=options, rows=[pair["left"] for pair in pairs],
                        key=[options.index(v) for v in targets])
        elif typ == "image_hotspots":
            spots = q["hotspots"]
            item.update(mode="image", image=f"images/{case_id}.png", alt=q["media"]["alt_text"],
                        options=[spot["label"] for spot in spots], zones=[spot["y_pct"] for spot in spots],
                        key=[i for i, spot in enumerate(spots) if spot["is_target"]])
        elif typ == "ordering":
            labels = [v["label"] for v in q["items"]]
            item.update(mode="order", options=[v["text"] for v in q["items"]],
                        key=[labels.index(v) for v in q["correct_order"]])
        elif typ == "fill_blank":
            # Le modèle importé conserve les phrases avec le marqueur [...].
            text = q["question"]
            answers = q["correct_answers"]
            separator = r"(?<=\.)\s+(?=[A-ZÀ-Ü])"
            first_blank = text.find("[...]")
            cuts = [m for m in re.finditer(separator, text) if m.end() <= first_blank]
            start = cuts[-1].end() if cuts else 0
            intro = text[:start].rstrip()
            fields = re.split(separator, text[start:])
            if len(fields) == len(answers) and all(f.count("[...]") == 1 for f in fields):
                rows = [f.replace("[...]", "…") for f in fields]
                prompt = intro
            else:
                # Plusieurs blancs peuvent partager une phrase ou un paragraphe.
                numbers = iter(range(1, text.count("[...]") + 1))
                prompt = re.sub(r"\[\.\.\.\]", lambda _: f"[{next(numbers)}]", text)
                rows = [f"Réponse [{i}]" for i in range(1, len(answers) + 1)]
            options = q["word_bank"]
            item.update(mode="fill", prompt=prompt or "Complète les phrases.", options=options,
                        rows=rows, key=[options.index(v) for v in answers])
        else:
            raise ValueError(f"Format inconnu pour le cas {case_id}.")
        questions.append(item)
    return questions


class PilotUnavailable(ValueError):
    pass


def prepared_source():
    from utils.session_db import find_sessions_with_pilot_cases
    from utils.question_bank import get_active_cdpo_pilot_cases
    from utils.database import find_cdpo_pilot_quizzes
    from utils.db_runtime import get_setting

    for quiz in find_cdpo_pilot_quizzes():
        if is_prepared_pilot(quiz):
            return quiz
    bank = {"questions": get_active_cdpo_pilot_cases(CASE_IDS)}
    if is_prepared_pilot(bank):
        return bank
    for session_items in find_sessions_with_pilot_cases():
        if isinstance(session_items, list):
            quiz = {"questions": session_items}
            if is_prepared_pilot(quiz):
                return quiz
    # Une installation sans ce quiz peut recevoir la sélection privée au déploiement.
    private_export = get_setting("CDPO_PILOT_EXPORT")
    if private_export:
        import base64
        import gzip

        raw = gzip.decompress(base64.b64decode(private_export))
        quiz = json.loads(raw)
        if is_prepared_pilot(quiz):
            return quiz
    raise PilotUnavailable("Le pré-assessment de 20 questions n’est pas encore disponible dans cet espace.")


def questions(started_at=None, *, source=None):
    from utils.database import quiz_at_attempt_start

    quiz = source if source is not None else prepared_source()
    return from_prepared_quiz(quiz_at_attempt_start(quiz, started_at))


def public_questions(items=None):
    public = []
    for q in (questions() if items is None else items):
        item = {**{k: q[k] for k in PUBLIC_FIELDS if k in q}, "needed": len(q["key"])}
        display = learner_display(q.get("display"), [q["prompt"], *q.get("rows", [])])
        if display:
            item["display"] = display
        public.append(item)
    return public


def render_question_preview(draft, *, quiz):
    """Affiche la question avec les mêmes commandes que dans le pré-assessment."""
    import streamlit.components.v1 as components

    preview = {**quiz, "questions": [
        draft if q.get("case_id") == draft["case_id"] else q
        for q in quiz["questions"]
    ]}
    items = from_prepared_quiz(preview)
    index = CASE_IDS.index(draft["case_id"])
    widget = components.declare_component("cdpo_question_preview", path=str(WIDGET))
    widget(qa19=question_ui.pilot(len(items)), preview=True, questions=public_questions([items[index]]), number=index + 1,
           key=f"cdpo_preview_{draft['case_id']}", default=None)


def _labels(question, values):
    choices = [question["options"][i] for i in values]
    if "rows" in question:
        return [f"{row} → {choice}" for row, choice in zip(question["rows"], choices)]
    if question["mode"] == "order":
        return [f"{i}. {choice}" for i, choice in enumerate(choices, start=1)]
    return choices


def grade(answers, items=None):
    if items is None:
        items = questions()
    if not isinstance(answers, list) or len(answers) != len(items):
        raise ValueError("Il faut répondre aux 20 questions avant de terminer.")
    results = []
    for i, (q, answer) in enumerate(zip(items, answers), start=1):
        error = f"Reprends la question {i} et vérifie ta sélection."
        if not isinstance(answer, dict) or type(answer.get("unknown")) is not bool:
            raise ValueError(error)
        values = answer.get("values")
        key = q["key"]
        unknown = answer["unknown"]
        if not isinstance(values, list) or len(values) != (0 if unknown else len(key)):
            raise ValueError(error)
        if any(type(v) is not int or v < 0 or v >= len(q["options"]) for v in values):
            raise ValueError(error)
        if q["mode"] in ("multiple", "image", "order") and len(set(values)) != len(values):
            raise ValueError(error)
        correct = not unknown and (set(values) == set(key) if q["mode"] in ("multiple", "image") else values == key)
        snapshot = {
            "type": q["mode"], "case_id": q["id"], "cdpo_pilot": True,
            "question": q["prompt"], "domain": q["domain"], "subdomain": q["topic"],
            "concept_evaluated": q["topic"], "competency": q["competency"],
            "learning_objective": q["learning_objective"], "cognitive_level": q["cognitive_level"],
            "explanation": q["explanation"], "source_excerpt": q["source"],
            "image_alt": q.get("alt", ""),
        }
        if q.get("presentation_image"):
            snapshot["presentation_image"] = q["presentation_image"]
        if q.get("display"):
            display = normalized_display(q["display"])
            snapshot["display"] = display
            if display.get("context"):
                # The shared results screen uses the native case-context representation.
                snapshot["context"] = {"title": "Lire le contexte", "text": display["context"],
                                       "collapsible": True, "expanded": False}
        results.append(dict(
            question_index=i, question=snapshot, is_correct=correct, score=int(correct),
            user_answer=["Je ne sais pas encore"] if unknown else _labels(q, values),
            correct_answer=_labels(q, key),
        ))
    return results
