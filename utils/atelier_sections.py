"""Read the structured Atelier correction from a question snapshot, never the live bank."""
import re

_HEADING = re.compile(r"^[ \t]*\*\*([^*\n]+)\*\*[ \t]*$", re.MULTILINE)
_EXPECTED = re.compile(r"(?:réponses? attendues?|classement attendu|ordre attendu|associations? attendues?)\b")
_PRACTICE = "Pour progresser"


def _kind(title):
    label = title.casefold()
    if _EXPECTED.match(label):
        return "keyed"
    if label == _PRACTICE.casefold():
        return "practice"
    if any(word in label for word in ("écarter", "éviter", "erronée")):
        return "pitfall"
    return "detail"


def parse_sections(explanation):
    """Parse complete **Heading** lines, keeping the authored order, paragraphs and inline formatting.

    A stray bold line or a partial edit must not swallow any of the legacy explanation.
    In those cases return [] so the caller can show the original text verbatim.
    """
    if not isinstance(explanation, str):
        return []
    text = explanation.replace("\r\n", "\n").replace("\r", "\n").strip()
    headings = list(_HEADING.finditer(text))
    if len(headings) < 2 or headings[0].start():
        return []
    sections = []
    for i, heading in enumerate(headings):
        title = heading.group(1).strip()
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        body = text[heading.end():end].strip()
        if not title or not body:
            return []
        sections.append({"title": title, "body": body, "kind": _kind(title)})
    return sections if sections[0]["kind"] == "keyed" else []


def correction_sections(question):
    """Add the separate practice advice once, only for a structured correction."""
    if not isinstance(question, dict):
        return []
    sections = parse_sections(question.get("explanation"))
    advice = question.get("remediation")
    if not sections or not isinstance(advice, str) or not advice.strip():
        return sections
    advice = advice.strip()
    practice = next((part for part in sections if part["kind"] == "practice"), None)
    if practice is None:
        sections.append({"title": _PRACTICE, "body": advice, "kind": "practice"})
    elif practice["body"] != advice:
        practice["body"] += "\n\n" + advice
    return sections
