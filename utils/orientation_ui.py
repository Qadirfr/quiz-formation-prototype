"""Private CDPO pathway review, human approval and delivery. No outbound requests."""
from __future__ import annotations

from collections import Counter
import streamlit as st
from utils import (booklets_ui, db_runtime, enrolment, progression_ui as dash,
                   progress_quiz, progress_written, orientation_stats as calc,
                   orientation_exchange as exchange, orientation_store as store)

_QCM = "Débrief QCM"
_GROUP = "Bilan collectif · 4 jours"
_ONE = "Orientation individuelle"
_HISTORY = "Messages publiés"


def _sim():
    return (db_runtime.get_database_mode()=="sqlite" and
            db_runtime.get_setting("QA_ORIENTATION_SIMULATION","0")=="1")


def _trainer():
    booklets_ui._guard()
    if (st.session_state.get("role")!="trainer" or
            db_runtime.get_setting("QA_ORIENTATION_V2417","1")!="1"):
        raise PermissionError("Accès formateur requis.")


def _title(kind):
    return "Bilan du groupe" if kind=="collectif" else "Mon orientation"


def _pct(number):
    return f"{number:.2f}".rstrip("0").rstrip(".").replace(".",",")+" %"


def _score(row):
    return f"{row['points']:g} / {row['maximum']:g}".replace(".",",")


def _downloads(kind, body, key, revision):
    from utils import orientation_pdf
    code="Bilan_collectif" if kind=="collectif" else "Orientation"
    name=f"CDPO_{code}_R{revision:02d}"
    text=("Simulation · Données fictives\n\n" if _sim() else "")+body
    with st.container(horizontal=True):
        try:
            pdf=orientation_pdf.render(kind,body,simulation=_sim())
        except Exception:
            st.warning("Le PDF est indisponible. Le message reste téléchargeable en texte.")
        else:
            st.download_button("Télécharger le PDF",pdf,name+".pdf","application/pdf",
                               key=key+"_pdf",on_click="ignore")
        st.download_button("Télécharger le texte",text.encode("utf-8-sig"),name+".txt","text/plain",
                           key=key+"_txt",on_click="ignore")


def learner(account):
    dash._dashboard_shell()
    st.header("Mes conseils")
    st.caption("CDPO · Retrouve les messages publiés par ton formateur. Tes résultats restent dans le tableau de bord.")
    st.button("Actualiser mes conseils",key="ori_in_reload")
    try:
        messages=store.inbox(account)
    except (ValueError,RuntimeError,PermissionError):
        st.warning("Accès aux messages indisponible. Vérifie ton invitation et la période de consultation.")
        return
    if not messages:
        st.info("Aucun message publié pour ton compte pour le moment.")
        return
    if _sim():
        st.caption("Simulation · Ces conseils concernent un parcours fictif.")
    for m in sorted(messages,key=lambda row:row["kind"]=="collectif"):
        with st.container(border=True):
            st.subheader(_title(m["kind"]))
            st.caption(f"Publié le {m['created']} · Version R{m['revision']:02d}")
            st.text(m["body"])
            _downloads(m["kind"],m["body"],"ori_in_"+m["kind"],m["revision"])


def _names(members):
    counts=Counter(m["name"] for m in members)
    return {m["login"]: (m["name"] if counts[m["name"]]==1 else f"{m['name']} · compte {i}")
            for i,m in enumerate(members,1)}


def _history(cohort,members):
    rows=store.history(cohort)
    if not rows:
        st.info("Aucune publication pour cette promotion.")
        return
    names=_names(members)
    st.caption("Retirer un message le masque à la prochaine actualisation. Les copies déjà téléchargées restent disponibles.")
    for item in rows:
        live=item["active_count"]
        badge="Retiré" if item["withdrawn"] else ("Remplacé" if not item["active"] else f"Visible · {live}/{item['recipient_count']}")
        who="Bilan collectif" if item["kind"]=="collectif" else names.get(next(iter(item["recipients"]),None),"Ancienne inscription")
        key="ori_h_"+item["id"]
        with st.expander(f"{who} · R{item['revision']:02d} · {item['created']} · {badge}"):
            st.text("Destinataires à la publication · "+(", ".join(names.get(n,"Ancienne inscription") for n in item["recipients"]) or "Anciennes inscriptions"))
            if live and live!=item["recipient_count"]:
                st.text("Visible pour · "+", ".join(names.get(n,"Ancienne inscription") for n in item["active_recipients"]))
            st.text(item["body"])
            _downloads(item["kind"],item["body"],key,item["revision"])
            if item["active"]:
                agreed=st.checkbox("Je confirme le retrait de cette publication",key=key+"_ok")
                if st.button("Retirer des espaces stagiaires",key=key+"_go",disabled=not agreed) and agreed:
                    store.withdraw(cohort,item["id"])
                    st.session_state["ori_notice"]="Publication retirée. Les notes et les livrets restent inchangés."
                    st.rerun()


def _summary(stats):
    rows=stats["activites"]
    coll=stats["mode"]=="collectif"
    days={x["code"] for x in rows if x["code"] in ("J1","J2","J3","J4")}
    left,mid,right=st.columns(3)
    left.metric("Parcours retenus",stats["effectif"])
    mid.metric("Jours renseignés",f"{len(days)} / 4")
    right.metric("Évaluations",len(rows))
    missing=[x for x in ("J1","J2","J3","J4") if x not in days]
    if missing:
        st.info("Sans résultat exploitable · "+", ".join(missing)+". Aucune note zéro ajoutée.")
    records=[]
    for a in rows:
        r={"Étape":a["libelle"],"Points":_score(a),"Taux":_pct(a["pct"])}
        if coll:
            r["Effectif"]=a["n"]
        else:
            r["Essais dans l’ordre"]=" → ".join(_score(e) for e in a["essais"]) if len(a["essais"])>1 else "—"
        records.append(r)
    st.dataframe(records,hide_index=True,width="stretch",height="content")
    if stats["ecarts"]:
        for pair in stats["ecarts"]:
            caption=f"{pair['depart']} → {pair['arrivee']} · {_pct(pair['initial_pct'])} → {_pct(pair['qcm_pct'])}"
            delta=f"{pair['ecart_points']:+.2f}".replace(".",",")
            st.caption(caption+f" · {delta} points"+(f" · {pair['n']} personnes aux deux étapes" if coll else ""))
    st.caption("Premier positionnement, dernier résultat par activité. Chaque série reste distincte. "
               "Les sujets et les effectifs peuvent varier. Un écart de score ne suffit pas à prouver un progrès.")
    with st.expander("Examiner les domaines et les thèmes"):
        for field,title in [("domaines","Domaines"),("themes","Thèmes")]:
            details=[]
            for a in rows:
                for t in a[field]:
                    r={"Étape":a["libelle"],"Domaine":t["domaine"]}
                    if field=="themes":
                        r["Thème"]=t["theme"]
                    r.update(Points=_score(t),Taux=_pct(t["pct"]),Questions=t["questions"])
                    if coll:
                        r["Effectif"]=t["n"]
                    details.append(r)
            if details:
                st.markdown("**"+title+"**")
                st.dataframe(details,hide_index=True,width="stretch")
        st.caption("Les ventilations incomplètes ou non rapprochées ne sont pas reconstituées. Seuls les thèmes du référentiel sont exportés.")


def _exchange(stats,work):
    n=len(work["versions"])+1
    ref=work["ref"]
    key=f"ori_{ref}_{n}_"
    kind=stats["mode"]
    data=exchange.package(stats,ref,n,_sim())
    st.subheader("Préparer le message" if n==1 else "Demander une nouvelle révision")
    if n==1:
        st.caption("Deux possibilités. Utilise ton agent avec les deux exports ou crée directement une première proposition modifiable à partir des chiffres.")
        if st.button("Préparer un brouillon local",key=key+"local",type="primary"):
            from utils import orientation_text
            note,body=orientation_text.draft(stats,collective=kind=="collectif")
            exchange.append(work,note,body,"Brouillon local")
            st.rerun()
    else:
        st.caption("Si l’agent a déjà rédigé la version affichée, reste dans la même conversation. "
                   "Après une correction manuelle, joins les deux nouveaux exports à une nouvelle conversation et indique les modifications souhaitées.")
    st.markdown("**Échange avec ton agent spécialisé**")
    st.caption("Une sélection par conversation. L’application n’envoie rien. Les scores et thèmes d’un parcours individuel restent confidentiels, même sans nom.")
    with st.expander("Vérifier le JSON avant de le partager"):
        st.json(data,expanded=False)
    suffix=f"{kind}_{ref}_R{n:02d}"
    with st.container(horizontal=True):
        st.download_button("1 · Parcours JSON",exchange.encode(data),f"CDPO_Parcours_{suffix}.json",
                           "application/json",on_click="ignore",key=key+"json")
        st.download_button("2 · Consigne TXT",exchange.instructions(data).encode(),f"CDPO_Consigne_{suffix}.txt",
                           "text/plain",on_click="ignore",key=key+"txt")
    st.caption("Message à copier dans la conversation")
    if n==1:
        request="Challenge les résultats du parcours. Rédige ma note privée et le message "+kind+" prêt à transmettre."
    else:
        request="Précise l’exercice prioritaire et sa preuve de réussite. Conserve les autres passages. Renvoie les deux blocs complets."
    st.code(f"{request} Première ligne exacte\n{exchange.header(ref,n)}",language=None)
    with st.form(key+"import"):
        returned=st.text_area(f"Retour complet de l’agent · R{n:02d}",key=key+"raw",height=145,max_chars=19000,
            placeholder=f"{exchange.header(ref,n)}\n[FORMATEUR]\n…\n[MESSAGE {kind.upper()}]\n…\n[FIN]")
        if st.form_submit_button("Enregistrer le retour de l’agent"):
            try:
                note,body=exchange.parse(returned,ref,n,kind)
                exchange.append(work,note,body,"Agent spécialisé")
            except ValueError as exc:
                st.warning(str(exc))
            else:
                st.rerun()


def _review(cohort,targets,stats,work,who):
    n=len(work["versions"])
    kind=stats["mode"]
    ref=work["ref"]
    key=f"orient_{ref}_{n}_"
    record=work["versions"][-1]
    st.subheader(f"Relire la version R{n:02d}")
    st.caption(f"{record['source']} · Référence {ref} · Aucune donnée n’est envoyée par courriel.")
    with st.expander("Note privée du formateur · jamais publiée",expanded=not work["approved"]):
        st.text(record["note"])
    if n>1:
        with st.expander("Comparer les versions précédentes"):
            for i,r in reversed(list(enumerate(work["versions"][:-1],1))):
                st.markdown(f"**R{i:02d} · {r['source']}**")
                st.caption("Note privée")
                st.text(r["note"])
                st.caption("Message proposé")
                st.text(r["body"])
                st.divider()
    if work.get("editing")==n:
        with st.form(key+"edit"):
            st.caption("Seul le texte destiné aux stagiaires est modifiable ici. Enregistrer crée une nouvelle révision à valider.")
            revised=st.text_area("Modifier le message",value=record["body"],height=400,max_chars=9000)
            left,right=st.columns(2)
            if left.form_submit_button("Enregistrer les modifications",type="primary"):
                try:
                    if exchange.clean(revised,public=True)==record["body"]:
                        raise ValueError("Le message est inchangé.")
                    exchange.append(work,record["note"],revised,"Modification du formateur")
                except ValueError as exc:
                    st.warning(str(exc))
                else:
                    work.pop("editing",None)
                    st.rerun()
            if right.form_submit_button("Annuler la modification"):
                work.pop("editing",None)
                st.rerun()
        return
    with st.container(border=True):
        st.markdown("**Aperçu côté stagiaire**")
        st.text(("Destinataires · " if kind=="collectif" else "Destinataire · ")+who)
        st.divider()
        st.text(record["body"])
    if st.button("Modifier le message",key=key+"edit_open"):
        work["editing"]=n
        st.rerun()
    if work["approved"]!=n:
        st.caption("Vérifie les chiffres, la pertinence des conseils, l’absence de données identifiantes et la séparation avec la note privée.")
        checked=st.checkbox("J’ai relu le message et vérifié les destinataires",key=key+"review")
        if st.button("Valider le message",disabled=not checked,key=key+"approve",type="primary") and checked:
            exchange.approve(work,n,record["body"])
            st.rerun()
    if work["approved"]==n:
        _downloads(kind,record["body"],key,n)
        if work["sent"]:
            publication=next((x for x in store.history(cohort) if x["id"]==work["sent"]),None)
            if publication and publication["withdrawn"]:
                st.info("Cette version a été retirée. Pour la publier à nouveau, prépare une nouvelle révision.")
            elif not publication or not publication["active"]:
                st.info("Cette version n’est plus visible. Consulte « Messages publiés » pour vérifier son historique.")
            else:
                st.success(f"Version publiée dans « Mes conseils » pour {publication['active_count']} sur {publication['recipient_count']} destinataire(s). Consulte « Messages publiés » pour la retirer.")
        else:
            st.info("Version validée. Elle reste privée jusqu’à la publication. Le nouveau message remplacera le précédent du même type pour les destinataires choisis.")
            st.text("Publication dans « Mes conseils » · "+who)
            confirm=st.checkbox("Je confirme la publication dans les espaces sélectionnés",key=key+"confirm")
            if st.button("Publier dans Mes conseils",disabled=not confirm,key=key+"publish",type="primary") and confirm:
                _trainer()
                body=exchange.ready(work,n)
                work["sent"]=store.publish(cohort,kind,targets,body,ref,n)
                st.rerun()
    with st.expander("Réviser avec l’agent · nouvelle version"):
        _exchange(stats,work)
        st.caption("Une nouvelle version n’est pas publiée automatiquement. Le dernier message publié demeure consultable jusqu’à remplacement ou retrait.")


def _panel(page):
    _trainer()
    if _sim():
        st.caption("Simulation locale · Les messages publiés ne sont visibles que par les comptes fictifs de cette recette.")
    if message:=st.session_state.pop("ori_notice",None):
        st.success(message)
    from utils import nav_scope
    groups = nav_scope.selected_groups() if nav_scope.active() else [g["name"] for g in enrolment.cohorts()]
    if not groups:
        st.info("Aucune promotion enregistrée.")
        return
    default=next((i for i,c in enumerate(groups) if _sim() and "Démonstration" in c),0)
    cohort=groups[0] if nav_scope.active() and len(groups)==1 else st.selectbox("Promotion du parcours",groups,index=default,key="ori_cohort")
    members=enrolment.accounts(cohort)
    if page==_HISTORY:
        _history(cohort,members)
        return
    names=_names(members)
    excluded=set(dash._default_exclusions(members))
    active=[m for i,m in enumerate(members) if i not in excluded and m["active"]]
    if not active:
        st.info("Aucun compte actif hors profils de test.")
        return
    coll=page==_GROUP
    identity=dash._key(cohort,active)
    codes,locked=dash._unlocks(cohort)
    if locked:
        st.info("Pour inclure les écrits déjà corrigés et publiés, déverrouille-les dans « Écrits » à gauche avant de préparer le bilan.")
    quizzes=progress_quiz.quiz_records(cohort,logins=[a["login"] for a in active])
    written=progress_written.trainer_records(cohort,codes,logins=[a["login"] for a in active]) if codes else []
    people=calc.project(active,quizzes,written)
    usable=[i for i,p in enumerate(people) if p["attempts"]]
    if not usable:
        st.info("Aucun résultat CDPO terminé ou publié. Pour tester les quatre jours, choisis la promotion de démonstration.")
        return
    if coll:
        with st.expander("Vérifier ou limiter les destinataires"):
            st.caption("Seuls les comptes actifs avec un résultat CDPO sont proposés. Les comptes de test configurés sont exclus.")
            selected=st.multiselect("Destinataires du bilan collectif",usable,default=usable,
                       format_func=lambda i:names[active[i]["login"]],key="ori_include_"+dash._key(identity,usable))
        if len(selected)<3:
            st.info("Sélectionne au moins trois stagiaires distincts pour le bilan collectif.")
            return
        selected=sorted(selected)
        st.caption("Chaque statistique du bilan collectif requiert au moins trois participants distincts. Les résultats trop peu nombreux restent masqués.")
    else:
        selected=[st.selectbox("Destinataire de l’orientation",usable,
                    format_func=lambda i:names[active[i]["login"]],key="ori_who_"+identity)]
        st.caption("Une personne par analyse et par conversation. Le nom reste dans l’application.")
    stats=calc.build([people[i] for i in selected],collective=coll)
    targets=[active[i]["login"] for i in selected]
    destination=", ".join(names[n] for n in targets)
    if stats["effectif"]!=len(targets):
        raise ValueError("Le périmètre a changé. Vérifie les destinataires.")
    _summary(stats)
    # Keep one private draft per exact authorised snapshot. Never reuse a
    # reference across learners or after an exam, filter or access change.
    signature=dash._key("orientation",cohort,[active[i] for i in selected],
                        stats,sorted(codes),locked, _sim())
    drafts=st.session_state.setdefault("ori_workspaces",{})
    if signature not in drafts:
        drafts[signature]=exchange.start()
    work=drafts[signature]
    st.caption("Les brouillons et les notes privées restent dans cette session. Une autre sélection ou de nouveaux résultats ouvrent un dossier distinct.")
    if work["versions"]:
        _review(cohort,targets,stats,work,destination)
    else:
        _exchange(stats,work)


def menu():
    _trainer()
    page=st.radio("Type de bilan",[_QCM,_GROUP,_ONE,_HISTORY],horizontal=True,key="ori_menu")
    if page==_QCM:
        return False
    try:
        _panel(page)
    except (ValueError,PermissionError,RuntimeError) as exc:
        # Only safe, authored business errors are surfaced to the trainer.
        if str(exc).startswith(("Aucune activité","Accès aux messages","Choisis un seul","Cette version est déjà",
                                "Les messages sont","Une invitation","Vérifie les destinataires","Cette référence est déjà",
                                "Cette publication est","Le message a changé","Valide la dernière","Le périmètre a changé")):
            st.warning(str(exc))
        else:
            st.error("Bilan indisponible. Vérifie la sélection, les accès et les résultats enregistrés.")
    except Exception:
        st.error("Impossible de terminer cette étape. Consulte « Messages publiés » avant de réessayer.")
    return True
