"""One reversible whitelist for the dashboard and the trainer's path PDFs.
Input is the already-authorized progress projection, never raw exam/SQL data.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re


def _key(*parts):
    return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:24]


def activity(a):
    # Unit for an exam is stable across renames. Keep pre-tests and day variants
    # selectable even when multiple assessments occupy the same dashboard slot.
    return _key(a["stage"], a["unit"], a["title"] if a["stage"] < 2 else "")


def _label(a):
    label = re.sub(r"^CDPO\b[\s·|/–—:-]*", "", a["title"], flags=re.I)
    label = re.sub(r"\s*[·—–-]\s*(?:Atelier de )?(?:80 questions|40 cas)$", "", label, flags=re.I)
    return label or a["title"]


def choices(data):
    found = {}
    for p in data["people"]:
        for a in p["attempts"]:
            code = activity(a)
            if code not in found or found[code]["date"] <= a["date"]:
                found[code] = a
    counts, occurrences = Counter(_label(a) for a in found.values()), Counter()
    options = {}
    for key, a in sorted(found.items(), key=lambda item: (
            item[1]["stage"], _label(item[1]).casefold(), item[0])):
        label = _label(a)
        occurrences[label] += 1
        options[key] = label + (f" · variante {occurrences[label]}" if counts[label] > 1 else "")
    return options


def subset(data, selected):
    keep = set(selected)
    return dict(data, people=[dict(p, attempts=[a for a in p["attempts"] if activity(a) in keep])
                              for p in data["people"]])


def published(attempts):
    return [a for a in attempts if a["state"] == "published"]


def by_unit(attempts):
    units = defaultdict(list)
    for a in sorted(published(attempts), key=lambda r: r["date"]):
        units[a["unit"]].append(a)
    return units


def path(attempts, indices=None):
    """First pre-test, latest session per workshop and series; never double count a retry."""
    indices = indices or {}
    return sorted([items[indices.get(unit, 0 if unit == "initial" else -1)]
                   for unit, items in by_unit(attempts).items()], key=lambda a: a["date"])


def select(data, *, owner, page):
    """Streamlit remembers exclusions, not credentials, answers or even grades.
    Security is always evaluated before this selector. A newly authorized exam
    is in scope by default; locking it removes its rows, regardless of UI state.
    """
    import streamlit as st
    options = choices(data)
    if not options:
        return data
    identity = _key(data["role"], data["cohort"], owner)
    memory = "cdpo_scope_" + identity
    current = set(st.session_state.get(memory, []))
    visible = [key for key in options if key not in current]
    ui = "cdpo_scope_widget_" + _key(page, identity, list(options.items()))
    # Keep one non-widget value for moving between the dashboard and the PDF page.
    def update():
        remaining = set(st.session_state.get(memory, [])) - set(options)
        st.session_state[memory] = sorted(remaining | (set(options) - set(st.session_state[ui])))

    def toggle(mode):
        st.session_state[ui] = [] if mode == "none" else list(options)
        if mode == "reset":
            st.session_state[memory] = []
        else:
            update()

    from inspect import signature
    options_ui = {"key":ui+"expand"} if "key" in signature(st.expander).parameters else {}
    count = len(visible)
    text = "Parcours complet" if count == len(options) else "Sélection personnalisée"
    with st.expander(f"Évaluations incluses · {text} · {count} / {len(options)}",
                     expanded=not count, **options_ui):
        st.caption("Sélectionne les activités à inclure. Les retraits ne suppriment aucune note."
                   + (" Ce choix est partagé avec le livret de parcours." if data["role"] == "trainer" else ""))
        with st.container(horizontal=True):
            for mode, name in (("all", "Tout sélectionner"), ("none", "Tout désélectionner"),
                               ("reset", "Réinitialiser")):
                st.button(name, key=ui + mode, on_click=toggle, args=(mode,))
        # Options are opaque hashes scoped to an authorised projection.
        if ui not in st.session_state:
            st.session_state[ui] = visible
        st.pills("Activités", options=list(options), format_func=options.__getitem__,
                 selection_mode="multi", key=ui, on_change=update, label_visibility="collapsed")
        st.caption("Repères : premier positionnement, dernier résultat de chaque atelier, dernier QCM "
                   "et dernier écrit publié. Pour isoler une série, ne conserve qu’elle.")
    if not count:
        st.info("Sélectionne au moins une évaluation ou choisis « Réinitialiser ».")
        return None
    return subset(data, visible)
