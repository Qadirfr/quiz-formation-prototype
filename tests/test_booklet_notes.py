"""Synthetic-only tests. No private paper, supplement, access code or reference data."""
from copy import deepcopy
import hashlib
import json

import pytest

from utils import booklet_notes as notes


def _bytes(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _hash(obj):
    return hashlib.sha256(_bytes(obj)).hexdigest()


def _fixture():
    copy = {"score": 40, "max_score": 80, "questions": []}
    document = {"format": "qa-cdpo-qcm80-notes-v1", "items": []}
    for n in range(1, 81):
        bound = dict(number=n, question=f"Cas fictif {n} ?", context="Énoncé de démonstration",
                     options=["Bleu", "Rouge", "Vert"], correct="B", domain="D1", subdomain="Thème")
        document["items"].append(dict(number=n, fingerprint=_hash(bound),
                                      reference=f"Repère {n}", explanation=f"Explication {n}"))
        copy["questions"].append(dict(bound, points=n % 2, answer="B" if n % 2 else "A",
                                      reference="Repère initial", explanation="Texte initial"))
    return copy, document


@pytest.fixture
def sample(monkeypatch):
    copy, document = _fixture()
    monkeypatch.setattr(notes, "_APPROVED", _hash(document))
    return copy, document


def test_only_reference_and_explanation_are_changed(sample):
    copy, document = sample
    before = deepcopy(copy)
    # Whitespace and a UTF-8 BOM do not change document content.
    raw = json.dumps(document, indent=2, ensure_ascii=False).encode("utf-8-sig")
    parsed = notes.parse_notes(raw)
    result = notes.enrich(copy, parsed)
    expected = deepcopy(copy)
    for n, q in enumerate(expected["questions"], 1):
        q.update(reference=f"Repère {n}", explanation=f"Explication {n}")
    assert result == expected and document == parsed and copy == before
    result["questions"][0]["options"].clear()
    assert copy == before


def test_default_production_digest_rejects_unapproved_but_consistent_file():
    copy, fake = _fixture()
    with pytest.raises(ValueError):
        notes.parse_notes(_bytes(fake))
    with pytest.raises(ValueError):
        notes.enrich(copy, fake)


@pytest.mark.parametrize("name,value", [
    ("number", 81), ("number", True), ("question", "Cas modifié"), ("context", ""),
    ("options", ["Bleu", "Vert", "Rouge"]), ("options", ["Bleu", "Rouge", "Vert", "Noir"]),
    ("correct", "C"), ("domain", "D2"), ("subdomain", "Thème "),
])
def test_one_mismatched_binding_rejects_everything_before_any_change(sample, name, value):
    copy, document = sample
    copy["questions"][-1][name] = value
    before = deepcopy(copy)
    with pytest.raises(ValueError, match="80 questions"):
        notes.enrich(copy, document)
    assert copy == before


@pytest.mark.parametrize("field", ["reference", "explanation", "fingerprint"])
def test_checksum_also_checked_at_use_even_after_parse(sample, field):
    copy, document = sample
    parsed = notes.parse_notes(_bytes(document))
    parsed["items"][40][field] = "a" * 64
    with pytest.raises(ValueError):
        notes.enrich(copy, parsed)
    with pytest.raises(ValueError):
        notes.parse_notes(_bytes(parsed))


@pytest.mark.parametrize("mutation", [
    lambda items: items.pop(),
    lambda items: items.append(items[0]),
    lambda items: items.reverse(),
    lambda items: items[0].update(number=True),
    lambda items: items[0].update(fingerprint="Z" * 64),
    lambda items: items[0].update(extra="donnée"),
    lambda items: items[0].update(reference=12),
    lambda items: items[0].update(reference=""),
    lambda items: items[0].update(reference="a" * 257),
    lambda items: items[0].update(explanation=" " * 23),
    lambda items: items[0].update(explanation="x" * 1601),
    lambda items: items[0].update(reference="<b>titre</b>"),
    lambda items: items[0].update(reference="https://example.invalid"),
    lambda items: items[0].update(reference="www.example.invalid"),
    lambda items: items[0].update(explanation="ligne\u202etest"),
    lambda items: items[0].update(explanation="javascript:message"),
])
def test_strict_schema_independently_of_digest(sample, monkeypatch, mutation):
    copy, document = sample
    mutation(document["items"])
    monkeypatch.setattr(notes, "_APPROVED", _hash(document))
    with pytest.raises(ValueError):
        notes.parse_notes(_bytes(document))
    with pytest.raises(ValueError):
        notes.enrich(copy, document)


def test_duplicate_properties_rejected_even_when_final_value_is_correct(sample):
    _, document = sample
    data = b'{"format":"substitution",' + _bytes(document)[1:]
    assert json.loads(data) == document
    with pytest.raises(ValueError):
        notes.parse_notes(data)


@pytest.mark.parametrize("data", [None, "", b"", b"[", b"[]", b"\xff", b"[" * 1500,
                                  b" " * (notes.MAX_BYTES + 1)])
def test_bad_files_fail_closed_without_echo(data):
    with pytest.raises(ValueError, match="Complément non reconnu"):
        notes.parse_notes(data)
