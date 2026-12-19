"""Optional, private trainer supplement for a single verified historical QCM.

The file is supplied in memory by the trainer. The application stores no text,
external URL, candidate data, path or credentials here. Never use a document's
own checksum as proof of approval. A new approved edition needs a new review.
"""
from copy import deepcopy
from hashlib import sha256
import hmac
import json
import re
import unicodedata


MAX_BYTES = 96 * 1024
_FORMAT = "qa-cdpo-qcm80-notes-v1"
# Canonical SHA-256 of the entire reviewed supplement, including all 80 bindings.
_APPROVED = "f719aec6b268f8ebc1777134a4ae8c28053740d8377e1f3be3391ce276c0f416"
_INVALID = "Complément non reconnu, incomplet ou modifié. Utilise le fichier d’origine validé."
_MISMATCH = ("Le complément ne correspond pas exactement aux 80 questions de cette copie. "
             "Aucune explication n’a été remplacée.")
_BINDING = ("number", "context", "question", "options", "correct", "domain", "subdomain")
_UNSAFE = re.compile(r"[<>@\\]|//|(?:https?|ftp|javascript|data|mailto|file)\s*:|"
                     r"\bwww\.|\b[\w-]+\.[a-z]{2,}\b", re.I)


def _digest(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()


def _unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError(_INVALID)
    return out


def _plain(value, limit):
    return (type(value) is str and 0 < len(value) <= limit and value.strip()
            and not _UNSAFE.search(value)
            and not any(unicodedata.category(c).startswith("C") for c in value))


def _verified(notes):
    if (type(notes) is not dict or set(notes) != {"format", "items"}
            or notes["format"] != _FORMAT or type(notes["items"]) is not list
            or len(notes["items"]) != 80):
        raise ValueError(_INVALID)
    for n, item in enumerate(notes["items"], 1):
        if (type(item) is not dict or set(item) != {"number", "fingerprint", "reference", "explanation"}
                or type(item["number"]) is not int or item["number"] != n
                or type(item["fingerprint"]) is not str
                or not re.fullmatch(r"[a-f0-9]{64}", item["fingerprint"])
                or not _plain(item["reference"], 256) or not _plain(item["explanation"], 1600)):
            raise ValueError(_INVALID)
    if not hmac.compare_digest(_digest(notes), _APPROVED):
        raise ValueError(_INVALID)
    return notes


def parse_notes(data: bytes):
    """Reject malformed, oversized, duplicate-key or unapproved files without echoing content."""
    if type(data) is not bytes or not 0 < len(data) <= MAX_BYTES:
        raise ValueError(_INVALID)
    try:
        return _verified(json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique))
    except (ValueError, RecursionError, OverflowError):
        raise ValueError(_INVALID) from None


def _matches(q, item):
    if type(q) is not dict or type(q.get("number")) is not int or q["number"] != item["number"]:
        return False
    if not all(type(q.get(k)) is str for k in ("context", "question", "correct", "domain", "subdomain")):
        return False
    options = q.get("options")
    if type(options) is not list or len(options) != 3 or not all(type(o) is str for o in options):
        return False
    # booklet_source has already stripped any legacy abstention and mapped the
    # stored key to the visible A/B/C. Never reorder, normalise or fuzzy-match.
    return hmac.compare_digest(_digest({k: q[k] for k in _BINDING}), item["fingerprint"])


def enrich(copie_source, notes):
    """Return a separate copy. Never replace a grade, key, answer, prompt or category."""
    # A caller may have changed the parsed object or skipped parse_notes.
    checked = _verified(deepcopy(notes))
    questions = copie_source.get("questions") if type(copie_source) is dict else None
    if (type(questions) is not list or len(questions) != 80
            or not all(_matches(q, item) for q, item in zip(questions, checked["items"]))):
        raise ValueError(_MISMATCH)
    result = deepcopy(copie_source)
    for question, item in zip(result["questions"], checked["items"]):
        question.update(reference=item["reference"], explanation=item["explanation"])
    return result
