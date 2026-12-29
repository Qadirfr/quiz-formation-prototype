"""Navigation V24.18. Each screen keeps its original authentication boundary."""
from __future__ import annotations

import html
import json
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from utils import nav_scope as scope, nav_scores

_ROOT = Path(__file__).parent
_MENU = json.loads((_ROOT / "nav_menu.json").read_text(encoding="utf-8"))
_STYLE = (_ROOT / "nav_style.css").read_text(encoding="utf-8")
_dashboard = components.declare_component("qa_dashboard_v2418", path=str(_ROOT / "nav_widget"))


def _goto(page):
    state = st.session_state
    state["_nav_page_" + state["role"]] = page
    state.pop("_nav_add", None)
    if page != "index":
        state.pop("_qa_index_visible", None)


def _pick(code):
    if code in scope.available():
        st.session_state["_nav_scope"] = code
        if st.session_state.get("_nav_page_trainer") in ("home", "detail"):
            _goto("dash")


def _legacy(flag):
    st.session_state["_nav_legacy"] = flag
    st.session_state.pop("_qa_index_visible", None)
    if not flag:
        _goto("dash")


def classic():
    if st.session_state.get("role") == "trainer" and st.session_state.get("_nav_legacy"):
        st.sidebar.button("Revenir à la nouvelle navigation", width="stretch",
                          on_click=_legacy, args=(False,), key="n18return")
        return True
    return False


def _title(text, code=None):
    badge = '<span class="badge">'+scope.NAMES[code]+'</span>' if code else ''
    st.html('<div class="n18title" role="heading" aria-level="1">'+html.escape(text)+badge+'</div>')


def _sidebar(code, authorized, logout, features, account=None):
    from utils import nav_access
    state = st.session_state
    staff = account is None
    role = "trainer" if staff else "learner"
    menu = [[section, *[x for x in items if features.get(x[0], True)]]
            for section, *items in _MENU[role]]
    routes = {k:title for _, *items in menu for k,title,_ in items}
    if features["dash"] and code == scope.CDPO:
        routes["detail"] = "Analyse détaillée"
    if staff:
        routes.update(settings="Paramétrage", sessions="Sessions", creator="Création", history="Historique")
    if staff and state.get("open_result"):
        _goto("results")
    page = state.get("_nav_page_" + role)
    if page not in routes:
        page = "dash" if staff and features["dash"] else ("home" if staff else "path")
        _goto(page)
    active = {"detail":"dash","creator":"activities","sessions":"activities","history":"activities"}.get(page,page)
    selector = 'section[data-testid=stSidebar] .st-key-nav18 '
    btn = ' div.stButton>button[data-testid]'
    css = _STYLE + selector + '.st-key-qa18_' + active + btn + '{background:#ffdf92!important;color:#163f34!important}'
    css += selector + '.st-key-qa18_courses .st-key-qa18_' + code + btn + '{background:white!important;color:#075740!important}'
    css += selector + '.st-key-qa18_courses .st-key-qa18_' + code + btn + '::after{content:"✓";margin-left:auto;font-weight:800}'
    st.html('<style>'+css+'</style>')
    with st.sidebar, st.container(key="nav18"):
        st.html('<div class="n18brand">'+_MENU["brand"]+'</div><div class="n18label first">Formation active</div>')
        with st.container(key="qa18_courses"):
            for name in authorized:
                key = "qa18_"+name
                if staff:
                    st.button(scope.NAMES[name], key=key, width="stretch", on_click=_pick, args=(name,))
                elif st.button(scope.NAMES[name], key=key, width="stretch") and name != code:
                    nav_access.switch(account, name)
            if not staff and len(authorized)<len(scope.available()):
                if st.button("Ajouter une formation", key="qa18_add", width="stretch"):
                    state["_nav_add"]=True
        for label,*items in menu:
            if items:
                st.html('<div class="n18label">'+label+'</div>')
            for name,title,icon in items:
                st.button(title, key="qa18_"+name, width="stretch", on_click=_goto, args=(name,))
        st.html('<div class="n18line"></div>')
        if staff:
            st.button("Paramétrage",key="qa18_settings",width="stretch",on_click=_goto,args=("settings",))
        if st.button("Se déconnecter",key="qa18_logout",width="stretch"):
            logout()
    label = "Formateur" if staff else "Stagiaire"
    st.html('<div class="n18bar">Quiz Formation<span class="version">'+scope.version_label(code)+'</span>'
            '<span class="activecourse">'+scope.NAMES[code]+'</span>'
            '<span class="role">'+label+'</span></div>')
    return page, routes


def _filter_domains(code):
    names=nav_scores.DOMAINS[code]
    memory="_nav_filters_domains_"+code
    chosen=st.multiselect("Domaines",list(range(len(names))),
                          default=st.session_state.get(memory,[]),
                          format_func=lambda i:f"D{i+1} · {names[i]}",
                          placeholder="Tous les domaines",key="n18domains_"+code)
    st.session_state[memory]=chosen
    return chosen


def _filters(code,page):
    available = scope.groups(code)
    default = scope.selection()
    domains = []
    with st.container(key="n18filters"):
        left,right = st.columns([1.25,1]) if page=="dash" else (st,None)
        multi = page in ("dash","results")
        with left.container():
            key="n18_group_"+code+("_many" if multi else "_one")
            pending=st.session_state.pop("_nav_select_focus",None)
            if pending and pending[0]==code and pending[1] in available:
                st.session_state[key]=[pending[1]] if multi else pending[1]
            if multi:
                groups=st.multiselect("Sessions",available,default=default,placeholder="Choisis une ou plusieurs sessions",key=key)
            else:
                choice=st.selectbox("Session",available,index=available.index(default[0]) if len(default)==1 else None,
                                    key=key,placeholder="Choisis une session")
                groups=[choice] if choice else []
            if groups or multi:
                scope.choose(code,groups)
        if right:
            with right:
                domains=_filter_domains(code)
    return groups,domains


def _summary(code,groups,domains,routes,account=None,learner=None,path=False):
    try:
        model=nav_scores.build(code,groups,account=account,learner=learner)
    except PermissionError:
        st.warning("Cette sélection a changé. Vérifie la session ou reconnecte-toi.")
        return
    # The browser only needs displayed points. Never serialize roster keys.
    safe=[{k:p[k] for k in ("name","cohort","totals","stages","paired")} for p in model["people"]]
    if code == scope.ISO:
        for row, person in zip(safe, model["people"]):
            row["paired_b"] = person["paired_b"]
            row["paired_ab"] = person["paired_ab"]
    payload=dict(people=safe,domains=model["domains"],staff=account is None,
                 count=len(groups),filter=domains,iso=code==scope.ISO,
                 path=path,course="Certified Data Protection Officer" if code==scope.CDPO else scope.NAMES[code],
                 routes=list(routes))
    key="qa18_summary_"+code+("_group" if not account else "_path" if path else "_personal")
    value=_dashboard(payload=payload, key=key, default=None)
    if isinstance(value,dict) and isinstance(value.get("seq"),int) and value.get("page") in routes:
        if st.session_state.get("_nav_click_"+key)!=value["seq"]:
            st.session_state["_nav_click_"+key]=value["seq"]
            _goto(value["page"])
            st.rerun()


def _home():
    _title("Accueil")
    st.html('<div class="n18hero"><span>Espace formateur</span><strong>Mes formations</strong>'
            'Choisis une formation pour retrouver ses sessions, ses activités et le suivi des stagiaires.</div>')
    columns=st.columns(len(scope.available()))
    for col,name in zip(columns,scope.available()):
        with col,st.container(border=True):
            groups=scope.groups(name)
            n=sum(len(nav_scores.roster(name,g)) for g in groups)
            st.subheader(scope.NAMES[name])
            st.caption(f"{len(groups)} session(s) · {n} inscription(s) active(s) · {len(nav_scores.DOMAINS[name])} domaines")
            for g in groups:
                st.text(g)
            st.button("Ouvrir "+scope.NAMES[name],key="n18open_"+name,on_click=_pick,args=(name,),width="stretch")
    st.caption("L’espace complet donne aussi accès aux groupes mixtes, aux copies sans invitation et aux outils communs.")
    st.button("Ouvrir l’espace complet",key="n18classic",on_click=_legacy,args=(True,))


def _catalogue(code,groups):
    from utils import enrol_ui,enrolment
    labels=enrol_ui.activity_labels()
    selected=set(groups)
    activities=set()
    for cohort in enrolment.cohorts():
        if cohort["name"] in selected:
            activities.update(json.loads(cohort["activities"]))
    a,b,c=st.columns(3)
    for col,page,label in ((a,"creator","Créer ou importer"),(b,"history","Historique des quiz"),(c,"sessions","Sessions dirigées")):
        col.button(label,key="n18c_"+page,on_click=_goto,args=(page,),width="stretch")
    st.subheader("Activités affectées à la session")
    st.caption("La disponibilité pour les stagiaires dépend aussi du calendrier. Les outils de création et l’historique sont communs aux formations.")
    for prefix,title in (("quiz:","Quiz et ateliers"),("written:","Épreuves écrites"),("","Autres activités")):
        rows=[v for k,v in labels.items() if k in activities and
              (k.startswith(prefix) if prefix else not k.startswith(("quiz:","written:","index:")))]
        if rows:
            with st.container(border=True):
                st.markdown("**"+title+"**")
                for name in sorted(rows):
                    st.text(name)
    st.button("Modifier le calendrier et les activités",key="n18schedule",on_click=_goto,args=("plan",))


def trainer(logout,*,progress,books,index,review):
    options=scope.available()
    if not options:
        st.warning("Aucune formation configurée.")
        if st.button("Se déconnecter"):
            logout()
        return
    if st.session_state.get("_nav_scope") not in options:
        _pick(options[0])
    code=scope.active()
    page,routes=_sidebar(code,options,logout,dict(dash=progress,books=books,index=index,review=review))
    if page=="home":
        return _home()
    if page in ("settings","creator","bank","history","sessions"):
        _title(routes[page])
        st.caption("Outils communs aux formations. Vérifie la formation de destination avant tout enregistrement.")
        st.button("Ouvrir l’espace complet",key="n18classic",on_click=_legacy,args=(True,))
        return page
    if page=="index":
        return page
    if page in ("dash","activities","plan","detail"):
        _title(routes[page],code)
    groups,domains=_filters(code,page)
    if not groups and (page not in ("people","plan") or len(scope.selection())>1):
        st.info("Sélectionne une session pour continuer." if scope.groups(code) else "Crée une session dans Mes stagiaires pour commencer.")
        return
    if page=="dash":
        return _summary(code,groups,domains,routes)
    if page=="activities":
        return _catalogue(code,groups)
    if code==scope.ISO and page in ("books","review"):
        from utils import nav_reports
        if page=="books":
            nav_reports.books(code,groups[0])
        else:
            nav_reports.bilan(code,groups[0])
        return
    return page


def student(account,learner,logout,*,progress,books,index,review):
    from utils import nav_access
    state=st.session_state
    code=nav_access.register(account)
    if not code:
        state.pop("_nav_scope",None)
        return None
    state["_nav_scope"]=code
    page,routes=_sidebar(code,nav_access.available(account),logout,
                         dict(dash=progress,books=books,index=index,review=review),account=account)
    groups=[account["cohort"]]
    if page!="index" or state.get("_nav_add"):
        state.pop("_qa_index_visible",None)
        state["learner_page_v21_4"]="Passer un quiz / s’entraîner"
    if state.get("_nav_add"):
        nav_access.add_form(account)
        return "done"
    if page in ("dash","path"):
        _title(routes[page],code)
        domains=[]
        if page=="dash":
            with st.container(key="n18filters"):
                domains=_filter_domains(code)
        _summary(code,groups,domains,routes,account,learner,path=page=="path")
        return "done"
    if page=="books" or (page=="review" and code==scope.ISO):
        from utils import nav_reports
        if page=="books":
            nav_reports.books(code,groups[0],account=account,learner=learner)
        else:
            nav_reports.inbox(code,account)
        return "done"
    return page
