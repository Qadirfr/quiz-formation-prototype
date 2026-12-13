"""Editable learner-facing labels in structured CDPO questions."""

from utils.mark_structured import matching_options


def _records(question, key, *text_fields):
    rows = question.get(key)
    if not isinstance(rows, list) or not all(
        isinstance(row, dict) and all(isinstance(row.get(field), str) for field in text_fields)
        for row in rows
    ):
        return []
    return rows


def _first_positions(values):
    positions = {}
    for i, value in enumerate(values):
        positions.setdefault(value, i)
    return positions


def _numbers(positions):
    return ", ".join(str(i + 1) for i in positions)


def pilot_item_fields(question):
    """Return a stable key, title, source text and marking hint per input."""
    kind = question.get("type")
    fields = []
    if kind == "matching":
        pairs = _records(question, "pairs", "left", "right")
        for i, pair in enumerate(pairs):
            fields.append((f"left_{i}", f"Élément à associer {i + 1}", pair["left"], ""))
        targets = [p["right"] for p in pairs]
        for i, value in enumerate(matching_options(question) if pairs else []):
            lines = _numbers(j for j, target in enumerate(targets) if target == value)
            hint = f"Réponse attendue pour le ou les éléments {lines}." if lines else "Proposition supplémentaire."
            fields.append((f"right_{i}", f"Réponse à associer {i + 1}", value, hint))
    elif kind == "fill_blank":
        words = question.get("word_bank")
        answers = question.get("correct_answers")
        if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
            return []
        if not isinstance(answers, list) or not all(a in words for a in answers):
            return []
        for number, (value, i) in enumerate(_first_positions(words).items(), 1):
            blanks = _numbers(j for j, answer in enumerate(answers) if answer == value)
            hint = f"Réponse attendue aux emplacements {blanks}." if blanks else "Proposition supplémentaire."
            fields.append((f"word_{i}", f"Proposition à insérer {number}", value, hint))
    elif kind == "ordering":
        items = _records(question, "items", "label", "text")
        order = question.get("correct_order") or []
        for i, item in enumerate(items):
            hint = "Proposition supplémentaire."
            if item["label"] in order:
                hint = f"Cet élément occupe le rang {order.index(item['label']) + 1} dans le corrigé."
            fields.append((f"item_{i}", f"Élément à classer {i + 1}", item["text"], hint))
    elif kind == "image_hotspots":
        for i, spot in enumerate(_records(question, "hotspots", "label")):
            hint = "Cette zone est attendue." if spot.get("is_target") else "Zone proposée."
            fields.append((f"spot_{i}", f"Libellé de la zone {i + 1}", spot["label"], hint))
    return fields


def with_pilot_item_fields(question, edits):
    """Change displayed text while retaining the original answer identities."""
    fields = pilot_item_fields(question)
    values = {key: value for key, _, value, _ in fields}
    if not isinstance(edits, dict) or edits.keys() - values.keys():
        raise ValueError("Un champ ne correspond plus à la question. Recharge-la avant de continuer.")
    if all(value == values[key] for key, value in edits.items()):
        return question
    for key, value in edits.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Renseigne tous les libellés de la question.")
        values[key] = value.strip()
    seen = set()
    for key, text in values.items():
        group, _ = key.split("_")
        identity = (group, " ".join(text.casefold().split()))
        if identity in seen:
            raise ValueError("Utilise un libellé distinct pour chaque proposition du même groupe.")
        seen.add(identity)

    kind = question.get("type")
    if kind == "matching":
        pairs = question["pairs"]
        renamed = {label: values[f"right_{i}"] for i, label in enumerate(matching_options(question))}
        result = {**question, "pairs": [
            {**p, "left": values[f"left_{i}"], "right": renamed[p["right"]]}
            for i, p in enumerate(pairs)
        ]}
        if "matching_options" in question:
            result["matching_options"] = list(renamed.values())
        return result
    if kind == "fill_blank":
        words = question["word_bank"]
        renamed = {word: values[f"word_{i}"] for word, i in _first_positions(words).items()}
        return {**question, "word_bank": [renamed[word] for word in words],
                "correct_answers": [renamed[answer] for answer in question["correct_answers"]]}
    if kind == "ordering":
        return {**question, "items": [
            {**item, "text": values[f"item_{i}"]} for i, item in enumerate(question["items"])
        ]}
    return {**question, "hotspots": [
        {**spot, "label": values[f"spot_{i}"]} for i, spot in enumerate(question["hotspots"])
    ]}
