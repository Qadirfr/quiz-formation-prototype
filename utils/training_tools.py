"""Access to optional, versioned training resources. No change to learner records."""
from pathlib import Path
import re
import unicodedata

from utils.db_runtime import get_setting


def enabled():
    return (get_setting("QA_TRAINING_V245", "1") or "").strip() == "1"


def scope_code(value):
    name = str(value or "").strip().upper()
    return name if re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{1,39}", name) else ""


def practice_scope(quiz):
    """Allow explicit practice sets only. Never infer permission from title alone."""
    if not isinstance(quiz, dict):
        return ""
    scope = scope_code(quiz.get("training_scope"))
    kind, title = [unicodedata.normalize("NFKD", str(quiz.get(field) or "").lower())
                   .encode("ascii","ignore").decode() for field in ("question_set_type", "quiz_title")]
    if re.search(r"exam|assessment|pretest|pre.test|positionnement|evaluation|epreuve", title):
        return ""
    if kind.strip() not in ("entrainement", "atelier", "exercice", "revision", "pratique", "quiz quotidien"):
        return ""
    rows = quiz.get("questions")
    if not scope or not isinstance(rows, list) or not rows or len(rows) == 80:
        return ""
    if not all(isinstance(q, dict) and scope_code(q.get("training_scope") or scope) == scope for q in rows):
        return ""
    return scope


def resource(scope, name):
    """Only call with constant file names. Files are outside all static assets."""
    if name not in ("P20_Participant.html", "P20_Formateur.html", "P20_V2_Participant.html",
                    "P20_V2_Correcteur.html", "Animation.html", "Variantes.html"):
        return None
    root = Path(get_setting("QA_RESOURCES_DIR", "") or "")
    code = scope_code(scope)
    if not code:
        return None
    if not root.is_absolute():
        return _private_resource(code, name) if not get_setting("QA_RESOURCES_DIR") else None
    try:
        path = root / code / name
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            return None
        if not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 4_000_000:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _private_resource(scope, name):
    """Server-only alternative to local files. The role and course come from the session."""
    import streamlit as st
    from utils import db_runtime as db, index_store, nav_scope
    if db.get_database_mode() != "postgres" or scope not in index_store.visible_scopes():
        return None
    state = st.session_state
    if state.get("role") == "trainer" and state.get("trainer_proof") and db._record_schema.get() == "formation_bilans":
        audience = "trainer"
    elif (state.get("role") == "learner" and state.get("enrol_revision")
          and db._record_schema.get() == "formation_stagiaires" and not state.get("trainer_proof")
          and name in ("P20_Participant.html", "P20_V2_Participant.html")):
        # The caller has already checked the exact quiz assignment and active assessment state.
        audience = "learner"
    else:
        return None
    if nav_scope.active() and nav_scope.active() != scope:
        return None
    try:
        with db.get_postgres_connection(catalog=True) as conn:
            row = conn.execute(
                "SELECT payload FROM formation_index.supports "
                "WHERE scope=%s AND filename=%s AND audience=%s AND octet_length(payload)<=4000000",
                (scope, name, audience),
            ).fetchone()
        return bytes(row["payload"]) if row else None
    except Exception:
        # Missing optional handouts must not interrupt a quiz.
        return None


def _p20(quiz):
    rows = quiz.get("questions", [])
    return (len(rows) == 20 and {r.get("case_id") for r in rows if isinstance(r.get("case_id"), str)}
            == {f"QA-CDPO-P20-{i:02}" for i in range(1,21)})


def _p20_workbook(quiz):
    """Sélection stricte du support autonome pour les éditions classiques connues."""
    if not _p20(quiz):
        return None
    version = quiz.get("version")
    if not isinstance(version, str):
        return None
    filename = {"CDPO-P20-1.0": "P20_Participant.html",
                "CDPO-P20-2.1-RC1": "P20_V2_Participant.html"}.get(version)
    if not filename:
        return None
    paper = resource("CDPO", filename)
    if not paper or ("const V='" + version + "'").encode() not in paper:
        return None
    return filename, paper


def _trainer_resource(scope, filename):
    data = resource(scope, filename)
    if scope == "CDPO" and filename in ("P20_Formateur.html", "P20_V2_Correcteur.html"):
        version = {"P20_Formateur.html": "CDPO-P20-1.0",
                   "P20_V2_Correcteur.html": "CDPO-P20-2.1-RC1"}[filename]
        if not data or ("x.version==='" + version + "'").encode() not in data:
            return None
    return data


def learner(quiz):
    import streamlit as st
    from utils import training_memo, training_feedback
    scope = practice_scope(quiz)
    if not (enabled() and scope and st.session_state.get("enrol_revision")
            and st.session_state.get("role") == "learner"):
        return
    training_memo.render(scope)
    if scope == "CDPO" and _p20(quiz):
        workbook = _p20_workbook(quiz)
        if workbook:
            filename, paper = workbook
            with st.expander("Atelier de décision · choisir son parcours"):
                st.write("**Dans Quiz Formation** · Démarre le quiz pour les 20 décisions avec correction et suivi.")
                st.write("**Avec justifications** · Si ton formateur a choisi ce parcours, ouvre le fichier "
                         "téléchargé dans ton navigateur. Il inclut la confiance, cinq justifications, "
                         "deux écrits facultatifs et ton avis. Remets le JSON au formateur par le canal convenu.")
                st.caption("Un seul parcours à faire. La copie hors ligne reste séparée de tes notes en ligne.")
                st.download_button("Télécharger l’atelier complet", paper, filename, "text/html",
                                   key="qa_private_p20", on_click="ignore")
    if scope == "ISO27001_LA" and len(quiz.get("questions",[])) == 20:
        paper = resource(scope, "P20_Participant.html")
        if paper:
            with st.expander("P20+ · cahier complémentaire hors ligne"):
                st.write("Ce cahier contient aussi quatre dossiers avec douze travaux écrits. "
                         "Si tu réalises les 20 décisions dans Quiz Formation, ne les refais pas dans le cahier.")
                st.caption("Les travaux du cahier restent hors ligne. Les cas pratiques qui te sont affectés se trouvent dans « Examen écrit ».")
                st.download_button("Télécharger le cahier ISO", paper, "ISO27001_LA_Cahier.html",
                                   "text/html", key="qa_iso_p20", on_click="ignore")
    training_feedback.render_learner(scope)


def trainer():
    import streamlit as st
    from utils import nav_scope, training_feedback
    if not (enabled() and st.session_state.get("role") == "trainer" and st.session_state.get("trainer_proof")):
        return
    from utils import index_store
    scopes = index_store.scopes()
    active = nav_scope.active()
    if active:
        scopes = [active] if active in scopes else []
    if not scopes:
        return
    scope = scopes[0] if len(scopes)==1 else st.selectbox(
        "Formation à analyser", scopes, key="qa_scope_report", format_func=lambda s: nav_scope.NAMES.get(s, s))
    files = [("Animation.html", "Déroulé et débrief"), ("P20_Formateur.html", "Retour de session et correcteur P20 V1"),
             ("P20_V2_Correcteur.html", "Correcteur P20 V2.1 RC1 · copies hors ligne"),
             ("Variantes.html", "Revoir les répétitions et préparer des variantes")]
    if scope == "ISO27001_LA":
        files = [("P20_Formateur.html", "Correcteur du cahier ISO hors ligne · P20+ et quatre dossiers")]
    available = [(name, title, data) for name, title in files if (data := _trainer_resource(scope,name))]
    if available:
        with st.expander("Préparer la séance · " + nav_scope.NAMES.get(scope, scope)):
            st.caption("Réservé au formateur. Ouvrir les fichiers téléchargés dans un navigateur. "
                       "Choisir le correcteur de la même version que la copie hors ligne. Les résultats du P20+ en ligne se consultent dans Résultats.")
            for name,title,data in available:
                st.download_button(title, data, name, "text/html", key=f"qa_f_{scope}_{name}", on_click="ignore")
    training_feedback.render_trainer(scope)


def selected_practice(account, selected, drafts):
    """Called only from the authorized prepared-quiz menu with resumption enabled."""
    from utils import database, written_exam, written_timing
    if (not enabled() or not account or drafts or not selected or selected.get("question_count")==80
            or f"quiz:{selected['id']}" not in account["activities"] or account.get("continuation_only")):
        return
    try:
        quiz = database.load_quiz(selected["id"])
        if not practice_scope(quiz):
            return
        if any(s.startswith("written:") for s in account["activities"]):
            with written_exam._db() as run:
                if written_timing.active_slugs(run, account["login"]):
                    return
    except Exception:
        return
    learner(quiz)
