"""Plain text sent to the atelier only after one answer has been locked.

The native evaluator remains the sole source of scores. Rebuild the explanation
from the same question snapshot, using the letters and rows the learner saw.
"""
import re
from string import ascii_uppercase

from utils import domain_player
from utils.interactive_scenarios import replay_path
from utils.visual_hotspots import hit_zone


def _options(q):
    if q["training_mode"] == "multiple":
        rows = [(float(c["score"]) == 1, c.get("rationale") or c["label"])
                for c in q["scenario_nodes"][0]["choices"]]
    else:
        # A native option such as "Je ne sais pas encore" has its own button
        # and must not shift the displayed letters in the correction.
        correct = str(q["correct_answer"]).strip()
        messages = q.get("feedbacks") or {}
        rows = [(label == correct.upper() or text == correct, messages.get(label) or text)
                for label, text in domain_player._choices(q)]
    letters = [letter for letter, (good, _) in zip(ascii_uppercase, rows) if good]
    title = "Réponses attendues" if len(letters) > 1 else "Réponse attendue"
    lines = [title + " · " + " et ".join(letters)]
    for letter, (good, message) in zip(ascii_uppercase, rows):
        prefix = ""
        if q["training_mode"] == "multiple":
            prefix = "À retenir. " if good else "À écarter. "
        lines.append(f"{letter} · {prefix}{message}")
    return lines, len(letters)


def _step_lines(q, answer):
    """Explain the actual branch, or a full model path for an abstention."""
    path = answer.get("path") if isinstance(answer, dict) else None
    history = replay_path(q, path)["history"] if path else []
    nodes = {n["id"]: n for n in q["scenario_nodes"]}
    current = q["scenario_start"]
    sorting = q["training_mode"] == "sort"
    lines = []
    count = 0
    for count in range(1, len(nodes) + 1):
        node = nodes[current]
        choice = history[count - 1]["choice"] if history else None
        best = max(node["choices"], key=lambda c: float(c["score"]))
        good = choice and float(choice["score"]) == 1
        mark = "" if not choice else "✓ " if good else "✗ "
        context = node["prompt"] + " → " if sorting or not history else ""
        rationale = best.get("rationale") or best["consequence"]
        lines.append(f"{mark}{count}. {context}{best['label']} · {rationale}")
        if not sorting and choice and not good and choice.get("rationale"):
            lines.append("Pourquoi revoir ce choix ? " + choice["rationale"])
        current = (choice or best)["next"]
        if current == "END":
            break
    return lines, count


def _rows(q, shown, answer, expected):
    mode = shown["mode"]
    if mode == "order":
        texts = dict(domain_player._order(q))
        return [(f"{i + 1}. {texts[label]}", answer[i] == label if isinstance(answer, list) else False)
                for i, label in enumerate(expected)]
    given = answer if isinstance(answer, dict) else {}
    if mode == "match":
        return [(f"{left} → {expected[left]}", given.get(left) == expected[left]) for left in shown["rows"]]

    # Complete each sentence in place. If an edit puts multiple gaps in the
    # same sentence, show the numbered terms rather than drop a correction.
    sentences = re.split(r"(?<=\.)\s+", shown["prompt"])
    rows = []
    for i, term in enumerate(expected, 1):
        gap = f"[{i}]"
        if len(sentences) == len(expected) and gap in sentences[i - 1]:
            line = sentences[i - 1].replace(gap, term)
        else:
            line = f"{gap} {term}"
        rows.append((line, given.get(str(i)) == term))
    return rows


def _image(q, answer):
    zones = q["hotspots"]
    lines = [f"Zone attendue · {z['id']} · {z['label']}" for z in zones if z["is_target"]]
    points = answer.get("points", []) if isinstance(answer, dict) else []
    for point in points:
        zone = hit_zone(point, zones)
        if not zone:
            lines.append("Le repère se trouve en dehors des zones proposées.")
        elif zone.get("feedback"):
            lines.append(f"{zone['id']} · {zone['feedback']}")
    return lines


def supports_guide(question):
    """Only enable authored feedback for CDPO D1/D2 workshop questions."""
    return bool(question.get("training_mode") and
                re.fullmatch(r"CDPO-D[12]-AT-[0-9]+", str(question.get("case_id", ""))))


def teaching_sections(question):
    """Recognize the authored workshop correction in the existing explanation field."""
    if not supports_guide(question):
        return []
    blocks = str(question.get("explanation") or "").strip().split("\n\n")
    sections = []
    for block in blocks:
        heading, _, body = block.partition("\n")
        if not (heading.startswith("**") and heading.endswith("**") and body.strip()):
            return []
        sections.append({"title": heading[2:-2], "body": body})
    required = {"Raisonnement", "Domaine d’évaluation", "Références et portée",
                "À retenir pour l’examen", "Point de vigilance du DPO"}
    if not required.issubset({section["title"] for section in sections}):
        return []
    return sections


def _given(q, answer, skipped):
    """Summarize only the validated submission, using the visible choice labels."""
    if skipped:
        return [domain_player.UNKNOWN]
    mode = q["training_mode"]
    if mode in ("multiple", "sort", "scenario"):
        steps = replay_path(q, answer.get("path"))["history"]
        if mode == "sort":
            return [f"{step['node']['prompt']} → {step['choice']['label']}" for step in steps]
        return [step["choice"]["label"] for step in steps]
    if mode in ("single", "true_false"):
        return [dict(domain_player._choices(q)).get(answer, domain_player.UNKNOWN)]
    if mode == "image":
        return [(hit_zone(point, q["hotspots"]) or {}).get("label", "Hors zone")
                for point in answer["points"]]
    if mode == "order":
        texts = dict(domain_player._order(q))
        return [f"{i}. {texts[key]}" for i, key in enumerate(answer, 1)]
    if mode == "match":
        return [f"{pair['left']} → {answer.get(pair['left'], '')}" for pair in q["pairs"]]
    return [f"[{i}] {answer.get(str(i), '')}" for i in range(1, len(q["correct_answers"]) + 1)]


def feedback(question, shown, answer, evaluation):
    """Return one correction; never expose another case or a scoring graph."""
    mode = shown["mode"]
    score = float(evaluation["score"])
    ok = bool(evaluation["is_correct"])
    skipped = answer == domain_player.UNKNOWN or (
        mode in ("single", "true_false") and answer not in {label for label, _ in domain_player._choices(question)}
    )
    if mode in ("single", "multiple", "true_false"):
        lines, total = _options(question)
    elif mode in ("scenario", "sort"):
        lines, total = _step_lines(question, answer)
    elif mode == "image":
        lines, total = _image(question, answer), shown["needed"]
    else:
        rows = _rows(question, shown, answer, evaluation["correct_answer"])
        lines = [line if skipped else ("✓ " if good else "✗ ") + line for line, good in rows]
        total = len(rows)
    if skipped:
        heading = "À découvrir"
    elif ok:
        heading = "Bonne réponse"
    elif score > 0 and total > 1:
        heading = f"Partiellement correct · {round(score * total)} / {total}"
    else:
        heading = "À revoir"
    mark = {
        "ok": ok, "score": score, "heading": heading, "lines": lines,
        "explanation": str(question.get("explanation") or ""),
        "remediation": str(question.get("remediation") or ""),
        "objective": str(question.get("learning_objective") or ""),
    }

    if supports_guide(question):
        sections = teaching_sections(question)
        if sections:
            mark["sections"] = sections
            mark["given"] = _given(question, answer, skipped)
        else:
            mark["context_label"] = " · ".join(str(question[k]) for k in
                ("domain", "subdomain", "competency") if question.get(k))
    return mark
