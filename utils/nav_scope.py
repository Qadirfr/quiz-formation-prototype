"""Formation navigation. Scope is derived from authorised activities, never from a label."""
from __future__ import annotations
import json
import os
import streamlit as st
from utils import db_runtime as db, enrolment

CDPO = "CDPO"
ISO = "ISO27001_LA"
NAMES = {CDPO: "CDPO", ISO: "ISO 27001 Lead Auditor"}

def version_label(code=None):
    """Keep the CDPO label independent of the ISO server and local builds."""
    if code not in (None, ISO):
        return "V24.19 RC1"
    mode = db.get_database_mode()
    if mode == "postgres":
        return "V24.19 RC3"
    local = os.environ.get("QA_LOCAL_ISO_RELEASE")
    if mode == "sqlite" and local in ("V24.19 RC2", "V24.19 RC3"):
        return local
    return "V24.19 RC1"


def enabled():
    return (db.get_setting("QA_NAV_V2418", "1" if db.get_database_mode() == "postgres" else "0") or "").strip() == "1"

def available():
    from utils import index_store
    return [s for s in NAMES if s in index_store.scopes()]

def active():
    if not enabled() or st.session_state.get("_nav_legacy"):
        return None
    scope = st.session_state.get("_nav_scope")
    return scope if scope in NAMES and scope in available() else None

def _guard():
    if (db._record_schema.get() != "formation_bilans" or
        st.session_state.get("role") != "trainer" or not st.session_state.get("trainer_proof")):
        raise PermissionError("Accès formateur requis.")

def classify(activities, modules):
    """Mixed, unknown and unassigned catalogues belong in the complete workspace."""
    relevant = set()
    for item in activities:
        if not isinstance(item, str):
            return None
        if item == 'pre' or item.startswith('written:cdpo-'):
            code=CDPO
        elif item.startswith('written:iso27001-la-'):
            code=ISO
        elif item.startswith('index:'):
            code=item[6:]
        elif item.startswith('quiz:'):
            code=modules.get(item)
        elif item=='bank' or item.startswith('session:'):
            continue
        else:
            return None
        if code not in NAMES:
            return None
        relevant.add(code)
    return next(iter(relevant)) if len(relevant)==1 else None

def catalogue():
    from utils import database
    return {'quiz:'+str(m['id']): (m.get('module') or '').strip().upper()
            for m in database.list_saved_quizzes(limit=10000)}

def mapping():
    _guard()
    mods=catalogue()
    out={}
    for g in enrolment.cohorts():
        try:
            acts=json.loads(g['activities'])
            code=classify(acts,mods) if isinstance(acts,list) else None
        except (ValueError,TypeError):
            code=None
        out[g['name']]=code
    return out

def groups(scope):
    if scope not in NAMES:
        return []
    return sorted([n for n,s in mapping().items() if s==scope],
                  key=lambda n:('démonstration' not in n.casefold(),n.casefold()))

def choose(scope, names):
    st.session_state['_nav_filters_'+scope]=list(dict.fromkeys(names))

def selection():
    scope=active()
    if not scope:
        return []
    allowed=groups(scope)
    selected=st.session_state.get('_nav_filters_'+scope)
    if selected is None:
        return allowed[:1]
    return [n for n in selected if n in allowed]

def selected_groups():
    return selection() if active() else [row['name'] for row in enrolment.cohorts()]

def scope_labels(labels):
    scope=active()
    if not scope:
        return labels
    mods=catalogue()
    return {k:v for k,v in labels.items() if k=='bank' or k.startswith('session:') or classify([k],mods)==scope}
