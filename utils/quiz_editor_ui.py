"""Trainer editing of the presentation of a saved question."""

import base64
from io import BytesIO
import re
from time import monotonic

import streamlit as st
from PIL import Image, ImageOps

from utils import cdpo_preassessment as cdpo
from utils import database, domain_player, qcm80
from utils.choice_feedback import render_choice_feedback
from utils.choice_labels import choice_labels
from utils.decision_editor import eligible as decision_eligible, render_decision
from utils.generic_display_context import render_generic_context, with_generic_context
from utils.mark_choices import choice_mark
from utils.mark_generic_ui import render_generic_mark
from utils.mark_structured import structured_mark
from utils.pilot_response_fields import response_fields
from utils.quiz_answer_edit import update_responses
from utils.question_additions_ui import addition_controls
from utils.question_display import normalized_display, render_display_controls
from utils.visual_hotspots import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS


_BLANK = re.compile(r"\[\s*(?:\.\.\.|…+)\s*\]")
_STATE = "question_presentation_editor"
_PREVIEW = "domain_saved_preview"


def _uploaded_illustration(upload):
    if not 0 < upload.size <= MAX_IMAGE_BYTES:
        raise ValueError("Choisis un fichier image de 2 Mo maximum.")
    try:
        with Image.open(BytesIO(upload.getvalue()), formats=("PNG", "JPEG", "WEBP")) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ValueError("L’image dépasse 6 millions de pixels. Réduis sa taille avant l’ajout.")
            if getattr(source, "is_animated", False):
                raise ValueError("Choisis une image fixe pour illustrer la question.")
            image = ImageOps.exif_transpose(source)
            image.thumbnail((1600, 1200), Image.Resampling.LANCZOS)
            mode = "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
            image = image.convert(mode)
            image.info.clear()
            encoded = BytesIO()
            image.save(encoded, format="WEBP", quality=90)
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Image illisible. Utilise un fichier PNG, JPEG ou WebP.") from exc
    data = base64.b64encode(encoded.getvalue()).decode("ascii")
    return "data:image/webp;base64," + data


def _draft(original, prompt, explanation, upload, remove, caption, alt, is_pilot):
    if not prompt.strip():
        raise ValueError("Renseigne l’énoncé avant de continuer.")
    original_text = original.get("question") or ""
    if len(_BLANK.findall(original_text)) != len(_BLANK.findall(prompt)):
        raise ValueError("Conserve le nombre de trous […] de la question pour que chaque réponse ait sa place.")

    if is_pilot and original.get("type") == "fill_blank":
        if prompt.count("[...]") != len(original["correct_answers"]):
            raise ValueError("Garde un marqueur [...] pour chaque réponse du pré-assessment.")

    updated = {**original, "question": prompt}
    if explanation or "explanation" in original:
        updated["explanation"] = explanation
    if remove:
        if upload:
            raise ValueError("Décoche « Retirer l’illustration » pour utiliser le nouveau fichier.")
        updated.pop("presentation_image", None)
    else:
        existing = original.get("presentation_image") or {}
        data = _uploaded_illustration(upload) if upload else existing.get("data_url")
        if data:
            updated["presentation_image"] = {"data_url": data, "caption": caption, "alt": alt}
        elif caption.strip() or alt.strip():
            raise ValueError("Ajoute une illustration pour utiliser sa légende ou son texte alternatif.")
    return updated


def _structured_key_controls(question, form_key):
    mark = structured_mark(question)
    if not mark:
        return None
    st.markdown("**Corrigé attendu**")
    options = mark["options"]
    key = mark["key"]
    if mark["mode"] == "image":
        selected = [
            i for i, label in enumerate(options)
            if st.checkbox(f"Zone correcte · {label}", value=i in key, key=f"{form_key}_zone_{i}")
        ]
    else:
        selected = []
        for i, (row, index) in enumerate(zip(mark["rows"], key)):
            selected.append(st.selectbox(
                f"{i + 1}. {row}", range(len(options)), index=index,
                format_func=options.__getitem__, key=f"{form_key}_mark_{i}"
            ))
    return selected if selected != key else None


def _trainer_preview(quiz_id, evaluator, render_generic=None):
    """Cache only the button metadata; reopen from the saved copy on each test."""
    flag = "domain_full_preview_quiz"
    active = st.session_state.get(flag) == quiz_id
    info = st.session_state.get(_PREVIEW)
    # Streamlit reruns every trainer tab on each interaction. Do not fetch a
    # large saved quiz on every keystroke just to decide whether to show a button.
    if (not info or info["quiz_id"] != quiz_id or (active and "quiz" not in info)
            or (not active and monotonic() - info["at"] > 30)):
        saved = database.load_quiz(quiz_id) or {}
        mode = domain_player.reader(saved)
        if qcm80.enabled() and qcm80.candidate(saved):
            mode = "qcm80" if qcm80.compatible(saved) else "invalid"
        elif (mode is None and render_generic and saved.get("questions")
              and not cdpo.is_prepared_pilot(saved)
              and all(isinstance(q, dict) for q in saved["questions"])):
            mode = "native"
        info = dict(quiz_id=quiz_id, mode=mode,
                    count=len(saved.get("questions") or []), at=monotonic())
        if active:
            info["quiz"] = saved
        st.session_state[_PREVIEW] = info
    if not active:
        info.pop("quiz", None)
        info.pop("rehearsal", None)
        st.session_state.pop("_qcm80_preview", None)
    if info["mode"] == "invalid":
        st.warning("L’aperçu interactif est indisponible. Vérifie les modalités et la structure des questions.")
        return
    if info["mode"] == "qcm80":
        try:
            st.caption(f"Examen chronométré · {qcm80.minutes()} min · Correction après remise")
        except ValueError as exc:
            st.error(str(exc))
            return
        if not active and st.session_state.get(f"edit_quiz_{quiz_id}"):
            st.caption("Ferme l’éditeur après avoir enregistré tes modifications pour tester les 80 questions.")
            return
    if info["mode"] == "native" and not active and st.session_state.get(f"edit_quiz_{quiz_id}"):
        st.caption("Ferme l’éditeur pour parcourir le quiz enregistré. L’aperçu de la question reste accessible.")
        return
    if info["mode"] not in ("atelier", "classic", "qcm80", "native"):
        return
    if info["mode"] == "atelier":
        st.caption("Atelier interactif · Correction après chaque cas")
        if not active and st.session_state.get(f"edit_quiz_{quiz_id}"):
            st.caption("Enregistre tes modifications avant de changer de question ou de fermer l’éditeur "
                       "pour tester l’atelier complet.")
            return
    if not active:
        label = f"Tester les {info['count']} questions" if info["count"] > 1 else "Tester la question"
        st.button(label, key="domain_full_preview_open",
                  on_click=st.session_state.update, args=({flag: quiz_id},))
        return
    st.button("Revenir à l’éditeur", key="domain_full_preview_close",
              on_click=st.session_state.update, args=({flag: None},))
    st.caption("Aperçu formateur du quiz enregistré. Aucune tentative ne sera créée.")
    if info["mode"] == "native":
        from utils import resume_generic
        st.caption("Tes choix d’essai sont effacés à la fermeture de cet aperçu.")
        resume_generic.preview_saved(info["quiz"], info.setdefault("rehearsal", {}), render_generic)
        return True
    if info["mode"] == "atelier":
        from utils import atelier_ui
        closed = atelier_ui.render(info["quiz"], evaluator)
    elif info["mode"] == "qcm80":
        from utils import qcm80_ui
        closed = qcm80_ui.preview(info["quiz"], full=True)
    else:
        closed = domain_player.render_trainer_preview(info["quiz"])
    if closed:
        st.session_state[flag] = None
        if info["mode"] == "atelier" and isinstance(closed, dict) and "edit_index" in closed:
            # Start on precisely the copy seen by the trainer. The database
            # compares this snapshot with the locked row before any update.
            st.session_state[_STATE] = dict(quiz_id=quiz_id, quiz=info["quiz"], revision=0)
            st.session_state[f"edit_quiz_{quiz_id}"] = True
            st.session_state[f"edit_question_{quiz_id}"] = closed["edit_index"]
        st.rerun()
    return info["mode"] in ("atelier", "qcm80")


def _workshop_confirmation(page, index, presentation, draft, form_key, show_preview):
    """Only an explicit trainer action on the unchanged preview can save."""
    from utils.atelier_sections import parse_sections

    if page["preview"] != (index, draft):
        page.pop("preview")
        st.warning("Le brouillon a changé. Affiche de nouveau l’aperçu avant d’enregistrer.")
        return False
    if not page.get("hide_preview") and show_preview():
        page["hide_preview"] = True
        st.rerun()
    reviewed = True
    original = page["quiz"]["questions"][index]
    explanation = original.get("explanation") or ""
    # update_responses has changed the response data, but the trainer has
    # not revised the detailed correction which can repeat choices verbatim.
    if (draft != presentation and explanation.strip() == (draft.get("explanation") or "").strip()
            and parse_sections(explanation)):
        st.warning("Les réponses ont changé, mais pas le corrigé détaillé. Vérifie les libellés, "
                   "les bonnes réponses et les justifications avant d’enregistrer.")
        reviewed = st.checkbox("J’ai vérifié la cohérence du corrigé avec les réponses.",
                               key=f"{form_key}_review_{page['review_number']}")
    st.caption("Seul ce quiz sera modifié, pour les prochaines tentatives. La banque reste inchangée.")
    save = st.button("Valider et enregistrer", type="primary", key=form_key + "_save",
                     disabled=not reviewed)
    return save and reviewed


def render_editor(quiz_id, render_generic, *, evaluator=None):
    """Loaded only when a trainer opens the editor for the selected history entry."""
    if _trainer_preview(quiz_id, evaluator, render_generic):
        return
    if not st.toggle("Modifier une question", key=f"edit_quiz_{quiz_id}"):
        st.session_state.pop(_STATE, None)
        return
    page = st.session_state.get(_STATE)
    if not page or page["quiz_id"] != quiz_id:
        quiz = database.load_quiz(quiz_id)
        if not quiz or not quiz.get("questions"):
            st.info("Ce quiz ne contient aucune question à modifier.")
            return
        page = {"quiz_id": quiz_id, "quiz": quiz, "revision": 0}
        st.session_state[_STATE] = page

    quiz = page["quiz"]
    questions = quiz["questions"]
    indexes = [i for i, question in enumerate(questions) if isinstance(question, dict)]
    if not indexes:
        st.info("Ce quiz ne contient aucune question à modifier.")
        return
    is_pilot = cdpo.is_prepared_pilot(quiz)
    if is_pilot:
        indexes.sort(key=lambda i: cdpo.CASE_IDS.index(questions[i]["case_id"]))
    labels = {
        index: f"Question {position} · {' '.join(str(questions[index].get('question', '')).split())[:110]}"
        for position, index in enumerate(indexes, start=1)
    }
    index = st.selectbox("Question à modifier", indexes, format_func=labels.get,
                         key=f"edit_question_{quiz_id}")
    question = questions[index]
    form_key = f"question_form_{quiz_id}_{index}_{page['revision']}"
    if page.pop("saved", False):
        st.success("Modification enregistrée pour les prochaines tentatives.")

    timed = qcm80.enabled() and qcm80.candidate(quiz)
    mode = "classic" if timed else domain_player.reader(quiz)
    workshop = mode == "atelier"
    decision_editable = decision_eligible(quiz, question, mode, is_pilot)
    if workshop and page.get("preview", (index,))[0] != index:
        page.pop("preview")
    flat = (not is_pilot and question.get("training_mode") in ("multiple", "sort"))
    if flat and mode == "invalid":
        st.error("La structure de l’atelier ne permet pas de modifier ce corrigé en toute sécurité.")
        return
    flat = flat and workshop
    # Outside st.form, the checkbox count and renamed categories update live.
    with st.container(border=True) if workshop else st.form(form_key):
        prompt = st.text_area("Énoncé", value=question.get("question") or "",
                              height=160, key=form_key + "_prompt")
        display = render_display_controls(question, form_key + "_display") if is_pilot else None
        context_edits = None if is_pilot else render_generic_context(question, form_key)
        labels = choice_labels(question, is_pilot=is_pilot)
        edited_labels = []
        response_edits = {}
        answer_indices = None
        feedback_edits = None
        if flat:
            from utils.atelier_editor import render_flat_controls
            response_edits, answer_indices = render_flat_controls(question, form_key)
        elif labels:
            st.markdown("**Choix de réponse**")
            # Keep original storage positions and feedback keys. The reader
            # presents abstention separately from the lettered propositions.
            positions = (domain_player.visible_choice_positions(question)
                         if mode in ("atelier", "classic") else list(range(len(labels))))
            edited_labels = list(labels)
            for visible, position in enumerate(positions):
                edited_labels[position] = st.text_area(
                    f"Choix {chr(65 + visible)}", value=labels[position], height=80,
                    key=f"{form_key}_choice_{position}",
                )
            correct = choice_mark(question, pilot=is_pilot)
            selected = st.radio(
                "Bonne réponse", range(len(positions)),
                index=positions.index(correct[0]) if correct and correct[0] in positions else None,
                format_func=lambda i: f"{chr(65 + i)} · {labels[positions[i]]}",
                key=form_key + "_single_mark",
            )
            if selected is not None and [positions[selected]] != correct:
                answer_indices = [positions[selected]]
            if is_pilot:
                st.caption("Le bouton « Je ne sais pas encore » est commun aux questions du pré-assessment.")
            else:
                feedback_edits = render_choice_feedback(question, form_key, positions=positions)
        elif is_pilot:
            fields = response_fields(question)
            multiple_key = choice_mark(question, pilot=True)
            selected = []
            if fields:
                st.markdown("**Éléments de réponse**")
            if multiple_key is not None:
                st.caption("Coche toutes les bonnes réponses. Si leur nombre change, vérifie aussi l’énoncé et l’explication.")
            for position, (field, title, value, _) in enumerate(fields):
                text = st.text_area(title, value=value, height=80, key=f"{form_key}_field_{field}")
                if multiple_key is not None and st.checkbox(
                    f"Le choix {chr(65 + position)} est correct", value=position in multiple_key,
                    key=f"{form_key}_correct_{position}",
                ):
                    selected.append(position)
                if text != value:
                    response_edits[field] = text
            if multiple_key is not None:
                if selected != multiple_key:
                    answer_indices = selected
            else:
                answer_indices = _structured_key_controls(question, form_key)
        else:
            answer_indices = render_generic_mark(question, form_key)
        additions = [] if flat or timed else addition_controls(question, form_key, pilot=is_pilot)
        if decision_editable:
            decision = render_decision(question, form_key)
        explanation = st.text_area("Explication du corrigé", value=question.get("explanation") or "",
                                   height=260 if workshop else None,
                                   key=form_key + "_explanation")
        if workshop:
            remediation = st.text_area("Pour progresser", value=question.get("remediation") or "",
                                       key=form_key + "_remediation")
        image = question.get("presentation_image") or {}
        if timed and not image:
            upload, remove, caption, alt = None, False, "", ""
        else:
            with st.expander("Illustration d’accompagnement", expanded=bool(image)):
                if question.get("type") == "image_hotspots":
                    st.caption("L’illustration accompagne la consigne. Les zones de réponse se trouvent sur l’image de l’exercice.")
                upload = st.file_uploader("Ajouter ou remplacer l’illustration (2 Mo maximum)",
                                          type=["png", "jpg", "jpeg", "webp"], key=form_key + "_upload")
                caption = st.text_input("Légende", value=image.get("caption", ""), key=form_key + "_caption")
                alt = st.text_input("Texte alternatif", value=image.get("alt", ""), key=form_key + "_alt")
                remove = bool(image) and st.checkbox("Retirer l’illustration", key=form_key + "_remove")
        if workshop:
            preview = st.button("Aperçu stagiaire", key=form_key + "_preview")
            save = False
        else:
            preview_col, save_col = st.columns(2)
            with preview_col:
                preview = st.form_submit_button("Aperçu stagiaire")
            with save_col:
                save = st.form_submit_button("Enregistrer pour les prochaines tentatives", type="primary")

    def show_preview():
        from utils.quiz_presentation import render_question_preview

        st.markdown("#### Aperçu stagiaire")
        return render_question_preview(page["preview"][1], quiz=quiz, render_generic=render_generic,
                                       index=indexes.index(index) + 1, quiz_id=quiz_id, evaluator=evaluator)

    if preview or save or (workshop and page.get("preview")):
        try:
            presentation = _draft(question, prompt, explanation, upload, remove, caption, alt, is_pilot)
            if decision_editable:
                if decision is None:
                    presentation.pop("decision", None)
                else:
                    from utils.decision_mode import validate_config
                    validate_config(decision)
                    presentation["decision"] = decision
            if workshop and remediation != (question.get("remediation") or ""):
                presentation["remediation"] = remediation
            if display is not None:
                layout = normalized_display(display, strict=True)
                if layout != normalized_display(question.get("display")):
                    if layout:
                        presentation["display"] = layout
                    else:
                        presentation.pop("display", None)
            if context_edits is not None:
                presentation = with_generic_context(presentation, context_edits)
            changes = dict(labels=edited_labels if labels else None, response_edits=response_edits,
                           answer_indices=answer_indices, feedback_edits=feedback_edits, additions=additions)
            draft = update_responses(presentation, pilot=is_pilot, atelier=workshop, **changes)
            if decision_editable and draft.get("decision") != question.get("decision"):
                from utils.decision_editor import verify_deck
                verify_deck(quiz, index, draft)
            if timed:
                proposed = list(questions)
                proposed[index] = draft
                if not qcm80.compatible({**quiz, "questions": proposed}):
                    raise ValueError("Conserve le même nombre de choix visibles sur les 80 questions "
                                     "(trois ou quatre), une seule bonne réponse et aucune image. "
                                     "Aucune modification enregistrée.")
            if preview:
                page["preview"] = index, draft
                if workshop:
                    page["review_number"] = page.get("review_number", 0) + 1
                    page.pop("hide_preview", None)
            if workshop:
                save = _workshop_confirmation(page, index, presentation, draft, form_key, show_preview)
            if save and draft == question:
                st.info("La version enregistrée contient déjà ces modifications.")
            elif save and database.save_question_presentation(
                quiz_id, index, question, presentation, context_edits=context_edits, **changes
            ):
                page["revision"] += 1
                questions[index] = draft
                page["saved"] = True
                st.session_state.pop(_PREVIEW, None)
                page.pop("conflict", None)
                page.pop("preview", None)
                st.rerun()
            elif save:
                page["conflict"] = index
        except ValueError as exc:
            st.error(str(exc))
            page.pop("preview", None)

    if page.get("conflict") == index:
        st.warning("Cette question a été mise à jour ou retirée pendant la modification. "
                   "Copie tes modifications avant de recharger la dernière version.")
        if st.button("Recharger la version enregistrée", key=form_key + "_reload"):
            fresh = database.load_quiz(quiz_id)
            if fresh and fresh.get("questions"):
                page["quiz"] = fresh
                page["revision"] += 1
                page.pop("conflict", None)
                page.pop("preview", None)
            else:
                st.session_state.pop(_STATE, None)
            st.rerun()

    if not workshop and page.get("preview") and page["preview"][0] == index:
        if show_preview():
            page.pop("preview", None)
            st.rerun()
