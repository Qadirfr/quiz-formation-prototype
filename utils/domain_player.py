"""Validated presentation for CDPO practice decks, independent of catalog IDs.

Only display data travel to the browser. At submission the server rebuilds its
own decks, validates the choices, and returns the native answers used by the
existing evaluator and saved reports.
"""

from __future__ import annotations

import base64
import hashlib
from io import BytesIO
import json
import math
import re
from pathlib import Path

from utils import question_ui
from utils.cdpo_preassessment import is_prepared_pilot
from utils.interactive_activities import can_render_matching, can_render_ordering, shuffled_indexes
from utils.interactive_lot2 import can_render_word_bank, parse_word_bank
from utils.interactive_scenarios import MAX_STEPS, replay_path, validate_scenario
from utils.visual_hotspots import image_url, load_visual_image, valid_image_reference, validate_visual_question


WIDGET = Path(__file__).with_name("domain_player_widget")
UNKNOWN = "Je ne sais pas encore"
MODES = {
    "single_choice": "single", "true_false": "true_false", "matching": "match",
    "ordering": "order", "fill_blank": "fill", "image_hotspots": "image",
    "branching_scenario": "scenario",
}
BLANK = re.compile(r"\[\s*(?:\.{3}|…+)\s*\]")


def reader(quiz):
    """Select by content only. Access to the actual catalog entry is checked separately.

    Keep old CDPO training sets in the end-of-quiz player. A declared workshop
    must pass validation in its entirety; never degrade it to a generic scenario.
    """
    if not isinstance(quiz, dict):
        return None
    questions = quiz.get("questions")
    if not isinstance(questions, list) or not questions:
        return None
    rows = [q for q in questions if isinstance(q, dict)]
    explicit = any(q.get("training_mode") not in (None, "") for q in rows)
    scope = str(quiz.get("training_scope") or "").strip().upper()
    title = str(quiz.get("quiz_title") or "")
    from utils import decision_mode
    decision = decision_mode.has_decisions(quiz) or quiz.get("decision_workshop") is True
    if decision:
        try:
            decision_mode.check_workshop(quiz)
        except (ValueError, TypeError):
            return "invalid"
        # Only an explicit training workshop can opt in outside the legacy CDPO catalogue.
        if not explicit:
            return "invalid"
    elif scope == "ISO27001_LA" and quiz.get("iso_daily_v") == 1:
        # Activer le lecteur existant et son aperçu intégral sur les quatre séries ISO.
        day = quiz.get("course_day")
        eligible = (day in (1, 2, 3, 4) and len(rows) == len(questions) == 40
                    and not explicit and quiz.get("question_set_type") == "Quiz quotidien"
                    and all(q.get("case_id") == f"ISO27001-LA-J{day}-Q{i:02}"
                            and q.get("training_scope") == scope and q.get("iso_daily_v") == 1
                            and q.get("type") == "single_choice" and can_show_question(q)
                            for i, q in enumerate(rows, 1)))
        return "classic" if eligible else "invalid"
    elif scope and scope != "CDPO":
        return None
    if not decision and not scope and not (re.search(r"\bCDPO\b", title, re.I) or (
            rows and all(str(q.get("training_scope") or "").upper() == "CDPO" for q in rows))):
        return None
    if not explicit:
        # Legacy exercises are eligible only in the two supported training domains.
        domain = re.compile(r"\bdomaine\s*0?[12]\b", re.I)
        if not (domain.search(title) or (rows and all(
                domain.search(str(q.get("domain") or "")) for q in rows))):
            return None
    kind = str(quiz.get("question_set_type") or "")
    if re.search(r"pré[- ]?assessment|pre[- ]?assessment|examen|exam\b", kind + " " + title, re.I):
        return None
    invalid = "invalid" if explicit else None
    ids = [q.get("case_id") for q in rows]
    if len(rows) != len(questions) or not all(isinstance(k, str) and k.strip() for k in ids):
        return invalid
    if is_prepared_pilot(quiz):
        return None
    if len(set(ids)) != len(ids):
        return invalid
    if explicit and not all(q.get("training_mode") for q in rows):
        return "invalid"
    if not all(can_show_question(q) for q in rows):
        return invalid
    return "atelier" if explicit else "classic"


def supports(quiz, quiz_id=None):
    """Compatibility for callers of the old API; quiz_id is not a rendering rule."""
    return reader(quiz) in ("classic", "atelier")


def _flat_graph(q, mode):
    """Only flatten graphs whose labels, routing and grades survive the conversion."""
    nodes = q["scenario_nodes"]
    first = nodes[0]
    choices = first["choices"]
    if q["scenario_start"] != first["id"] or len({c["label"] for c in choices}) != len(choices):
        return False
    if mode == "multiple":
        if len(nodes) != len(choices) + 1:
            return False
        # Every first decision must lead to the same set minus that decision,
        # with identical wording and points whichever option was picked first.
        original = {c["id"]: (c["label"], float(c["score"])) for c in choices}
        if sum(float(c["score"]) == 1 for c in choices) != 2:
            return False
        by_id = {node["id"]: node for node in nodes[1:]}
        for choice in choices:
            follow = by_id.get(choice["next"])
            if not follow or any(c["next"] != "END" for c in follow["choices"]):
                return False
            actual = {c["id"]: (c["label"], float(c["score"])) for c in follow["choices"]}
            if actual != {key: pair for key, pair in original.items() if key != choice["id"]}:
                return False
        return True
    # Sorting is a linear graph; category identifiers are common to every row.
    categories = [(c["id"], c["label"]) for c in choices]
    for i, node in enumerate(nodes):
        target = nodes[i + 1]["id"] if i + 1 < len(nodes) else "END"
        row = node["choices"]
        if ([(c["id"], c["label"]) for c in row] != categories
                or any(c["next"] != target for c in row)
                or sum(float(c["score"]) == 1 for c in row) != 1):
            return False
    return True


def _atelier_graph(q):
    if validate_scenario(q):
        return False
    mode = q.get("training_mode") or "scenario"
    nodes = q["scenario_nodes"]
    if mode not in ("scenario", "multiple", "sort"):
        return False
    if q["scenario_start"] not in {n["id"] for n in nodes}:
        return False
    for node in nodes:
        if not isinstance(node["prompt"], str) or node["id"] != node["id"].strip():
            return False
        for choice in node["choices"]:
            if not all(isinstance(choice[k], str) and choice[k].strip() for k in ("id", "label", "next")):
                return False
            if choice["next"] != choice["next"].strip():
                return False
            if mode != "scenario" and float(choice["score"]) not in (0, 1):
                return False
    if mode == "scenario":
        # A genuine fork changes the next situation. A second pick from
        # the same list minus the first pick is not a scenario.
        return (any(len({c["next"] for c in n["choices"]}) > 1 for n in nodes)
                and not _flat_graph(q, "multiple"))
    return _flat_graph(q, mode)


def can_show_question(q):
    """Leave imports with free text, attached documents or legacy shapes in the native reader."""
    try:
        return isinstance(q, dict) and _valid_question(q)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError):
        return False


def workshop_mode(q):
    """Also used for historical answer snapshots, without looking up today's quiz."""
    if isinstance(q, dict) and q.get("training_mode") and can_show_question(q):
        return q["training_mode"]
    return None


def _valid_question(q):
    mode = MODES.get(q.get("type"))
    if not mode or not isinstance(q.get("question"), str) or not q["question"].strip():
        return False
    context = q.get("context") or q.get("case_context") or q.get("case_study")
    if isinstance(context, dict) and context.get("media"):
        return False
    if mode != "image" and (q.get("media") or q.get("image_url")):
        return False
    declared = q.get("training_mode")
    if "decision" in q:
        if declared != "single" or mode != "single":
            return False
        from utils.decision_mode import validate_config
        validate_config(q["decision"])
    if mode == "scenario":
        return _atelier_graph(q)
    if declared and declared != mode:
        return False
    if mode in ("single", "true_false"):
        options = q.get("options")
        if not (isinstance(options, list) and 2 <= len(options) <= 26
                and all(isinstance(o, str) and o.strip() for o in options)
                and len({o.strip().casefold() for o in options}) == len(options)):
            return False
        correct = str(q.get("correct_answer") or "").strip()
        return (isinstance(q.get("feedbacks") or {}, dict)
                and any(label == correct.upper() or text == correct for label, text in _choices(q)))
    if mode == "match":
        pairs = q.get("pairs")
        return isinstance(pairs, list) and all(
            isinstance(v, dict) and isinstance(v["left"], str) and isinstance(v["right"], str)
            for v in pairs) and can_render_matching(pairs)
    if mode == "order":
        items = q.get("ordering_items") or q.get("items")
        key = q.get("correct_order")
        return (isinstance(items, list) and all(isinstance(v, dict) and isinstance(v.get("text"), str)
                and v["text"].strip() for v in items) and can_render_ordering(items)
                and isinstance(key, list) and len(key) == len(items)
                and {item["label"].upper() for item in items} == set(key))
    if mode == "fill":
        return can_render_word_bank(q, len(BLANK.findall(q["question"])))
    if mode == "image":
        url = image_url(q)
        return (isinstance(q.get("media") or {}, dict) and not url.startswith("https://")
                and (not url.startswith("assets/") or Path(url).is_file()) and not validate_visual_question(q))
    return False


def _unknown_option(value):
    return str(value).strip().rstrip(".").casefold() == UNKNOWN.casefold()


def visible_choice_positions(q):
    """Map the player's letters to stored positions, including legacy abstentions."""
    return [i for i, label in enumerate(q["options"]) if not _unknown_option(label)]


def _choices(q):
    return [(chr(65 + i), str(q["options"][i])) for i in visible_choice_positions(q)]


def _shuffled(values, case_id):
    return [values[i] for i in shuffled_indexes(len(values), case_id)]


def _order(q):
    entries = q.get("ordering_items") or q["items"]
    items = [(str(item.get("label") or chr(65 + i)).upper(), str(item["text"]))
             for i, item in enumerate(entries)]
    return _shuffled(items, q["case_id"])


def _split_prompt(q):
    prompt = str(q["question"]).strip()
    if q["type"] == "fill_blank":
        numbers = iter(range(1, len(BLANK.findall(prompt)) + 1))
        prompt = BLANK.sub(lambda _: f"[{next(numbers)}]", prompt)
    context = q.get("context") or q.get("case_context") or q.get("case_study")
    if isinstance(context, str) and context.strip():
        return prompt, {"text": context.strip(), "title": "Lire le contexte", "collapsed": True}
    if isinstance(context, dict):
        text = context.get("text") or context.get("content") or context.get("description")
        if text:
            return prompt, {"text": str(text), "title": str(context.get("title") or context.get("label") or "Lire le contexte"),
                            "collapsed": bool(context.get("collapsible", True) and not context.get("expanded"))}
    parts = re.split(r"\n[ \t]*\n+", prompt)
    if (q.get("training_mode") and len(parts) == 1
            and "\n" in prompt and prompt.endswith("?")):
        # Edits may keep only a single line break before the final question.
        parts = prompt.rsplit("\n", 1)
    if len(parts) > 1:
        return parts[-1], {"text": "\n\n".join(parts[:-1]), "title": "Contexte du cas", "collapsed": False}
    return prompt, None


def _image_source(q):
    url = image_url(q)
    if not valid_image_reference(url):
        raise ValueError("Illustration manquante ou format non autorisé.")
    if url.startswith(("https://", "data:image/")):
        return url
    # Application assets and demo images have no browser URL inside the iframe.
    bitmap = load_visual_image(url)
    output = BytesIO()
    bitmap.save(output, format="PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _public_question(q):
    case_id = q["case_id"]
    atelier = bool(q.get("training_mode"))
    mode = workshop_mode(q) if atelier else MODES[q["type"]]
    if not mode:
        raise ValueError("La modalité ne correspond pas à la structure de cette question.")
    prompt, context = _split_prompt(q)
    # The widget already gives these instructions beside the controls.
    if mode == "multiple":
        prompt = prompt.removesuffix("Sélectionne deux propositions distinctes.").rstrip()
    elif mode == "sort":
        prompt = prompt.removesuffix("Une catégorie peut servir plusieurs fois.").rstrip()
    item = {"id": case_id, "mode": mode, "prompt": prompt}
    if atelier:
        item["difficulty"] = str(q.get("difficulty") or "")
    if "decision" in q:
        from utils.decision_mode import public_config
        item["decision"] = public_config(q["decision"])
    if context:
        item["context"] = context
    image = q.get("presentation_image")
    if isinstance(image, dict) and valid_image_reference(str(image.get("data_url") or "")):
        item["illustration"] = {"url": image["data_url"], "alt": str(image.get("alt") or ""),
                                "caption": str(image.get("caption") or "")}
    if mode in ("single", "true_false"):
        item["options"] = [text for _, text in _choices(q)]
    elif mode in ("multiple", "sort"):
        nodes = q["scenario_nodes"]
        item["options"] = [c["label"] for c in nodes[0]["choices"]]
        if mode == "multiple":
            item["needed"] = sum(float(c["score"]) == 1 for c in nodes[0]["choices"])
        else:
            item["rows"] = [node["prompt"] for node in nodes]
    elif mode == "match":
        pairs = q["pairs"]
        # Sort before shuffling so the public order cannot encode the pair mapping.
        options = _shuffled(sorted(pair["right"] for pair in pairs), case_id)
        if atelier and options == [pair["right"] for pair in pairs]:
            options = options[1:] + options[:1]
        item.update(rows=[pair["left"] for pair in pairs], options=options)
    elif mode == "order":
        item["options"] = [text for _, text in _order(q)]
    elif mode == "fill":
        item.update(slots=len(BLANK.findall(q["question"])),
                    options=_shuffled(parse_word_bank(q.get("word_bank")), case_id))
    elif mode == "image":
        media = q.get("media") or {}
        zones = q["hotspots"]
        item.update(image=_image_source(q), alt=str(media.get("alt_text") or ""),
                    caption=str(media.get("caption") or ""), needed=sum(bool(z["is_target"]) for z in zones),
                    zones=[{"label": z["label"], "x": z["x_pct"], "y": z["y_pct"]} for z in zones])
        if atelier:
            # Use only the accessible descriptions, never the hotspot feedback.
            parts = item["alt"].split(" ; ")
            prefixes = [f"{z['id']}. {z['label']} : " for z in zones]
            if len(parts) == len(zones) and all(t.startswith(p) for t, p in zip(parts, prefixes)):
                for zone, text, prefix in zip(item["zones"], parts, prefixes):
                    zone["description"] = text.removeprefix(prefix)
    elif mode == "scenario":
        fields = ("id", "label", "next") if atelier else ("id", "label", "next", "consequence")
        item["start"] = q["scenario_start"]
        item["nodes"] = [
            {"id": node["id"], "prompt": node["prompt"],
             "choices": [{k: c[k] for k in fields} for c in node["choices"]]}
            for node in q["scenario_nodes"]
        ]
    return item


def public_questions(questions):
    return [_public_question(q) for q in questions]


def question_version(visible):
    raw = json.dumps(visible, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _indexes(values, size, count, *, distinct=True):
    if (len(values) != count or any(type(v) is not int or v < 0 or v >= size for v in values)
            or distinct and len(set(values)) != count):
        raise ValueError("Vérifie les choix avant de remettre ta copie.")


def _point(point):
    if not isinstance(point, dict):
        raise ValueError("Le repère sur l’image est invalide.")
    for key in ("x", "y"):
        value = point.get(key)
        if type(value) not in (int, float) or not 0 <= value <= 100 or not math.isfinite(value):
            raise ValueError("Le repère sur l’image est hors limites.")
    return {"x": point["x"], "y": point["y"]}


def _scenario_path(question, choices, *, partial=False):
    if not 0 < len(choices) <= MAX_STEPS:
        raise ValueError("Termine le parcours du scénario avant la remise.")
    nodes = {node["id"]: node for node in question["nodes"]}
    current = question["start"]
    path = []
    for choice_id in choices:
        node = nodes.get(current)
        choice = next((c for c in node["choices"] if c["id"] == choice_id), None) if node else None
        if not choice:
            raise ValueError("Une décision du scénario est invalide.")
        path.append({"node_id": current, "choice_id": choice_id})
        current = choice["next"]
    if not partial and current != "END":
        raise ValueError("Termine le parcours du scénario avant la remise.")
    return {"path": path, "completed": current == "END"}


def _decode(q, shown, answer):
    if not isinstance(answer, dict) or type(answer.get("unknown")) is not bool or not isinstance(answer.get("values"), list):
        raise ValueError("Le format de la réponse est invalide.")
    mode, values = shown["mode"], answer["values"]
    if answer["unknown"]:
        if values:
            raise ValueError("Une réponse et « Je ne sais pas encore » ne peuvent pas être cochées ensemble.")
        if mode in ("single", "true_false"):
            for i, value in enumerate(q["options"]):
                if _unknown_option(value):
                    return chr(65 + i)
        return UNKNOWN
    if mode == "image":
        if len(values) != shown["needed"]:
            raise ValueError("Place le nombre de repères demandé.")
        return {"points": [_point(point) for point in values]}
    if mode == "scenario":
        return _scenario_path(shown, values)

    options = shown["options"]
    if mode in ("single", "true_false"):
        _indexes(values, len(options), 1)
        return _choices(q)[values[0]][0]
    if mode in ("multiple", "sort"):
        count = shown["needed"] if mode == "multiple" else len(shown["rows"])
        _indexes(values, len(options), count, distinct=mode == "multiple")
        # Reconstruct a real path from the server's copy, never trust submitted IDs.
        nodes = q["scenario_nodes"]
        ids = [nodes[0]["choices"][v]["id"] for v in values]
        return _scenario_path({"start": q["scenario_start"], "nodes": nodes}, ids)
    if mode == "match":
        _indexes(values, len(options), len(shown["rows"]))
        return {row: options[v] for row, v in zip(shown["rows"], values)}
    if mode == "order":
        _indexes(values, len(options), len(options))
        labels = [label for label, _ in _order(q)]
        return [labels[v] for v in values]
    _indexes(values, len(options), shown["slots"])
    return {str(i): options[v] for i, v in enumerate(values, 1)}


def decode_submission(questions, attempt_id, payload):
    if (not isinstance(payload, dict) or type(payload.get("submission")) is not int or payload["submission"] != 1
            or type(payload.get("attempt_id")) is not type(attempt_id) or payload["attempt_id"] != attempt_id):
        raise ValueError("Cette remise ne correspond pas à la tentative en cours.")
    shown = public_questions(questions)
    if payload.get("version") != question_version(shown):
        raise ValueError("Les questions ont changé. Vérifie la version affichée avant de remettre ta copie.")
    answers = payload.get("answers")
    if not isinstance(answers, list) or len(answers) != len(questions):
        raise ValueError("Réponds à toutes les questions avant de terminer.")
    return {i: _decode(q, view, a) for i, (q, view, a) in enumerate(zip(questions, shown, answers), 1)}


def _atelier_feedback(question, answer, result):
    """Keep the native grade but not internal node names or navigation instructions."""
    path = replay_path(question, answer.get("path") if isinstance(answer, dict) else None)
    if not path["complete"]:
        return result
    labels = {"multiple": "Choix", "sort": "Carte", "scenario": "Décision"}
    label = labels[question["training_mode"]]
    choices = [step["choice"] for step in path["history"]]
    correct = sum(float(c["score"]) == 1 for c in choices)
    details = [
        f"{label} {i} : {choice.get('rationale') or choice['consequence']}"
        for i, choice in enumerate(choices, 1)
    ]
    if question.get("explanation"):
        details.append(question["explanation"])
    if question.get("remediation"):
        details.append(question["remediation"])
    return {**result, "selected_feedback": f"Réponses correctes : {correct} sur {len(choices)}.",
            "correct_feedback": "\n\n".join(details)}


def evaluate(question, answer, evaluate_answer):
    if "decision" in question:
        from utils.decision_mode import scored_choice
        answer = scored_choice(question, answer)
    if answer != UNKNOWN:
        result = evaluate_answer(question, answer)
        if question["type"] == "branching_scenario" and workshop_mode(question):
            return _atelier_feedback(question, answer, result)
        return result
    # Explicit abstention is a scored answer even on an interactive exercise.
    result = evaluate_answer(question, None)
    if question["type"] == "image_hotspots":
        result["correct_answer"] = [z["label"] for z in question["hotspots"] if z["is_target"]]
    if question["type"] in ("image_hotspots", "branching_scenario"):
        result["correct_feedback"] = question.get("explanation", "")
    return {**result, "score": 0.0, "is_correct": False, "selected_feedback": UNKNOWN + "."}


def _component():
    import streamlit.components.v1 as components

    return components.declare_component("domain_question_player", path=str(WIDGET))


def _draft_answer(view, raw):
    """Allow an unfinished gesture, never grades, arbitrary objects or invalid options."""
    if raw is None:
        return None
    if (not isinstance(raw, dict) or set(raw) != {"unknown", "values"}
            or type(raw["unknown"]) is not bool or not isinstance(raw["values"], list)):
        raise ValueError("Réponse non reconnue.")
    values, mode = raw["values"], view["mode"]
    if not values:
        return raw if raw["unknown"] else None
    if raw["unknown"]:
        raise ValueError("Une abstention doit être vide.")
    if mode == "scenario":
        _scenario_path(view, values, partial=True)
    elif mode == "image":
        if len(values) > view["needed"]:
            raise ValueError("Trop de repères.")
        return {"unknown": False, "values": [_point(point) for point in values]}
    else:
        size = len(view["options"])
        limit = {"multiple": view.get("needed"), "sort": len(view.get("rows", [])),
                 "match": len(view.get("rows", [])), "order": size, "fill": view.get("slots")}.get(mode, 1)
        if len(values) > limit:
            raise ValueError("Trop de choix.")
        selected = values
        if mode in ("fill", "match", "sort"):
            selected = [v for v in values if v is not None]
        _indexes(selected, size, len(selected), distinct=mode != "sort")
        if not selected:
            return None
    return raw


def _save_draft(event, shown, version, progress, learner_key):
    """One bounded batch per widget event. No submitted answer key is trusted."""
    from utils import resume_ui
    from utils.quiz_progress import Conflict

    if (type(event.get("attempt_id")) is not int or event["attempt_id"] != progress["attempt_id"]
            or event.get("version") != version or event.get("action") not in ("save", "leave")):
        raise ValueError("Tentative incorrecte.")
    if type(event.get("revision")) is not int or event["revision"] != progress["revision"]:
        raise Conflict()
    position, changes = event.get("position"), event.get("changes")
    if (type(position) is not int or not 0 <= position < len(shown)
            or not isinstance(changes, dict) or len(changes) > len(shown)):
        raise ValueError("Progression incorrecte.")
    allowed = {str(i): view for i, view in enumerate(shown)}
    if not changes.keys() <= allowed.keys():
        raise ValueError("Question inconnue.")
    clean = {key: _draft_answer(allowed[key], value) for key, value in changes.items()}
    if clean or position != progress["position"]:
        resume_ui.checkpoint(progress, learner_key, clean, position)
    if event["action"] == "leave":
        resume_ui.leave()


def _resume_args(event, shown, version, progress, learner_key, reply):
    """Handle a pending save before rendering: the same rerun acknowledges it."""
    from utils.quiz_progress import Conflict

    if isinstance(event, dict) and event.get("action") in ("save", "leave"):
        request = event.get("request")
        if isinstance(request, str) and 0 < len(request) <= 100 and request != reply.get("request"):
            reply.clear()
            try:
                _save_draft(event, shown, version, progress, learner_key)
            except Conflict:
                reply.update(conflict=True, error="Cette tentative a changé ailleurs. Reviens au menu pour reprendre la dernière sauvegarde.")
            except Exception:
                reply["error"] = "Sauvegarde non confirmée. Garde cet onglet ouvert."
            reply["request"] = request
    # Never include the private snapshot or any evaluation in the message.
    return {**reply, "revision": progress["revision"], "position": progress["position"],
            "entries": progress["entries"]}


def render(quiz, attempt_id, *, learner_key=None, progress=None):
    """Yield the complete native response map only when the learner submits."""
    import streamlit as st

    questions = quiz["questions"]
    shown = public_questions(questions)
    version = question_version(shown)
    scope = hashlib.sha256(f"{attempt_id}/{learner_key or ''}".encode()).hexdigest()[:20]
    if progress is not None:
        from secrets import token_hex
        # A newly resumed session must not replay the previous widget's last event.
        scope = progress.setdefault("_classic_scope", token_hex(12))
    widget_key = f"domain_player_{scope}"
    extra = {}
    if progress is not None:
        if not learner_key or progress["attempt_id"] != attempt_id:
            st.error("Cette tentative ne correspond pas à la session en cours.")
            return None
        # The receipt stays on the server for harmless reruns (e.g. frame resize).
        reply = progress.setdefault("_classic_receipt", {})
        extra["resume"] = _resume_args(st.session_state.get(widget_key), shown, version,
                                      progress, learner_key, reply)
        event = st.session_state.get(widget_key)
        if (reply.get("conflict") and isinstance(event, dict) and event.get("action") == "reopen"
                and event.get("attempt_id") == attempt_id and event.get("version") == version):
            from utils.resume_ui import leave
            leave()
            return None
    payload = _component()(qa19=question_ui.identity(quiz), questions=shown, attempt_id=attempt_id, scope=scope, version=version,
                           title=quiz.get("quiz_title", "CDPO"), preview=False,
                           key=widget_key, default=None, **extra)
    if payload is None:
        return None
    if progress is not None and isinstance(payload, dict):
        if payload.get("action") in ("save", "leave"):
            return None
        if type(payload.get("revision")) is not int or payload["revision"] != progress["revision"]:
            st.error("La copie a changé. Vérifie la dernière sauvegarde avant de terminer.")
            return None
    try:
        return decode_submission(questions, attempt_id, payload)
    except ValueError as exc:
        st.error(str(exc))
        return None


def render_preview(draft, *, quiz, index):
    shown = public_questions([draft])
    version = question_version(shown)
    _component()(qa19=question_ui.identity(quiz), questions=shown, preview=True, number=index + 1, title=quiz.get("quiz_title", "CDPO"),
                 attempt_id=0, version=version, scope="preview", key=f"domain_preview_{version}", default=None)


def render_trainer_preview(quiz):
    """Run a full rehearsal in the trainer's browser and return only its close action."""
    shown = public_questions(quiz["questions"])
    version = question_version(shown)
    result = _component()(qa19=question_ui.identity(quiz), questions=shown, preview=True, full_preview=True, title=quiz.get("quiz_title", "CDPO"),
                          attempt_id=0, version=version, scope="trainer-full", key=f"domain_full_preview_{version}",
                          default=None)
    return result == {"close_preview": True, "version": version}
