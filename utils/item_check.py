"""Trainer-only comparison of visible stems, decisions and feedback. No persistence."""
from collections import defaultdict, Counter
import unicodedata
import re


def clean(text):
    return " ".join(re.sub(r"[^\w%+<>=/-]+", " ", unicodedata.normalize(
        "NFKC", str(text or "").casefold().replace("’","'"))).split())


def keys(q):
    opts = q.get("options")
    opts = opts if isinstance(opts,list) and all(isinstance(x,str) for x in opts) else []
    opts = [x.strip() for x in opts if clean(x) not in ("je ne sais pas encore", "je ne sais pas")]
    stem = clean(q.get("question"))
    skill = clean(q.get("learning_objective") or q.get("competency"))
    return {"Énoncé":stem, "Options réordonnées":tuple(sorted(clean(t) for t in opts))
            if len(opts)>=3 and sum(map(len,opts))>65 else (),
            "Objectif":skill if len(skill)>=16 else "",
            "Explication":clean(q.get("explanation")) if len(str(q.get("explanation") or ""))>=70 else ""}


def check(quiz, sources=()):
    index = defaultdict(list)
    def feed(q, ident):
        if isinstance(q, dict):
            for field,key in keys(q).items():
                if key:
                    index[(field,key)].append(ident)
    for label,q in sources:
        feed(q,label)
    counts,alerts = Counter(), []
    for pos,q in enumerate(quiz.get("questions") or [],1):
        if not isinstance(q,dict):
            continue
        label = f"Q{pos:02}"
        hits = {}
        for field,key in keys(q).items():
            if key and index.get((field,key)):
                matches=index[field,key]
                hits[field]=", ".join(matches[:4]) + (f" +{len(matches)-4}" if len(matches)>4 else "")
                counts[field]+=1
        if hits:
            alerts.append({"Question":label,**hits})
        feed(q,"Lot "+label)
        opts,answer = q.get("options"),q.get("correct_answer")
        if (q.get("type") == "single_choice" and isinstance(opts,list) and all(isinstance(t,str) for t in opts)
            and isinstance(answer,str) and re.fullmatch("[A-Z]",answer) and ord(answer)-65<len(opts)):
            sizes = {i:len(t.strip()) for i,t in enumerate(opts) if clean(t) not in
                     ("je ne sais pas encore", "je ne sais pas")}
            k = ord(answer)-65
            if len(sizes)>=3 and k in sizes:
                counts["items"]+=1
                counts[answer]+=1
                alt = [v for i,v in sizes.items() if i!=k]
                counts["long"]+=int(sizes[k]>max(alt))
                counts["court"]+=int(sizes[k]<min(alt))
    return dict(counts),alerts


def sources(skip=None):
    from utils import database,question_bank
    saved=database.list_saved_quizzes_with_content(limit=501)
    bank=question_bank.list_question_bank_records_for_audit(include_inactive=False,limit=5001)
    records=[]
    for row in saved[:500]:
        quiz=row.get("quiz_json")
        if row.get("id")!=skip and isinstance(quiz,dict):
            for i,q in enumerate(quiz.get("questions") or [],1):
                records.append((f"#{row['id']} Q{i:02}",q))
    records.extend((f"Banque {row['id']}",row.get("question_json")) for row in bank[:5000])
    return records, len(saved)>500 or len(bank)>5000


def render(quiz,key,skip=None):
    import streamlit as st
    if not st.session_state.get("trainer_proof") or not quiz:
        return
    with st.expander("Contrôler les répétitions et les indices de réponse"):
        st.caption("Comparaison du lot, du catalogue et de la banque active. Les rapprochements servent à la relecture. "
                   "Un objectif commun peut être volontaire. Aucun élément n’est supprimé.")
        if not st.button("Comparer les questions",key="review_items_"+str(key)):
            return
        try:
            records,capped=sources(skip)
            counts,rows=check(quiz,records)
        except Exception:
            st.warning("Comparaison incomplète. Vérifie le chargement du catalogue et de la banque.")
            return
        if capped:
            st.warning("Périmètre limité aux 500 derniers quiz et aux 5 000 premières questions actives.")
        st.write(f"{len(records)} questions de référence · {counts.get('Énoncé',0)} énoncé(s) déjà présent(s) "
                 f"· {counts.get('Objectif',0)} objectif(s) commun(s) · {counts.get('Explication',0)} explication(s) répétée(s).")
        n=counts.get("items",0)
        if n:
            st.write(f"Sur {n} QCM à choix unique, la bonne réponse est strictement la plus longue "
                     f"{counts.get('long',0)} fois et la plus courte {counts.get('court',0)} fois.")
            st.caption(" · ".join(f"{letter} {counts[letter]}" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if counts.get(letter)))
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        st.caption("Pour les thèmes voisins, compare la décision, la preuve et le fait qui ferait changer la réponse. "
                   "Les paraphrases ne sont pas toutes détectées par ce contrôle textuel.")
