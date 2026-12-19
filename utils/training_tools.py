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
    if name not in ("P20_Participant.html", "P20_Formateur.html", "Animation.html", "Variantes.html"):
        return None
    root = Path(get_setting("QA_RESOURCES_DIR", "") or "")
    code = scope_code(scope)
    if not code or not root.is_absolute():
        return None
    try:
        path = root / code / name
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            return None
        if not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 4_000_000:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _p20(quiz):
    rows = quiz.get("questions", [])
    return (len(rows) == 20 and {r.get("case_id") for r in rows if isinstance(r.get("case_id"), str)}
            == {f"QA-CDPO-P20-{i:02}" for i in range(1,21)})


def learner(quiz):
    import streamlit as st
    from utils import training_memo, training_feedback
    scope = practice_scope(quiz)
    if not (enabled() and scope and st.session_state.get("enrol_revision")
            and st.session_state.get("role") == "learner"):
        return
    training_memo.render(scope)
    if scope == "CDPO" and _p20(quiz):
        paper = resource(scope, "P20_Participant.html")
        if paper:
            with st.expander("Atelier de décision · choisir son parcours"):
                st.write("**Dans Quiz Formation** · Démarre le quiz pour les 20 décisions avec correction et suivi.")
                st.write("**Avec justifications** · Si ton formateur a choisi ce parcours, ouvre le fichier "
                         "téléchargé dans ton navigateur. Il inclut la confiance, cinq justifications, "
                         "deux écrits facultatifs et ton avis. Remets le JSON au formateur par le canal convenu.")
                st.caption("Un seul parcours à faire. La copie hors ligne reste séparée de tes notes en ligne.")
                st.download_button("Télécharger l’atelier complet", paper, "P20_Participant.html", "text/html",
                                   key="qa_private_p20", on_click="ignore")
    training_feedback.render_learner(scope)


def trainer():
    import streamlit as st
    from utils import training_feedback
    if not (enabled() and st.session_state.get("role") == "trainer" and st.session_state.get("trainer_proof")):
        return
    scopes = [scope_code(x) for x in (get_setting("QA_TRAINING_SCOPES", "CDPO") or "").split(",")]
    scopes = list(dict.fromkeys(x for x in scopes if x))
    if not scopes:
        return
    scope = scopes[0] if len(scopes)==1 else st.selectbox("Formation à analyser",scopes,key="qa_scope_report")
    files = [("Animation.html", "Déroulé et débrief"), ("P20_Formateur.html", "Retour de session et correcteur P20"),
             ("Variantes.html", "Revoir les répétitions et préparer des variantes")]
    available = [(name, title, data) for name, title in files if (data := resource(scope,name))]
    if available:
        with st.expander("Préparer la séance · " + scope):
            st.caption("Réservé au formateur. Ouvrir les fichiers téléchargés dans un navigateur. "
                       "Le correcteur reçoit les copies JSON de l’atelier complet.")
            for name,title,data in available:
                st.download_button(title, data, name, "text/html", key="qa_f_"+name, on_click="ignore")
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
