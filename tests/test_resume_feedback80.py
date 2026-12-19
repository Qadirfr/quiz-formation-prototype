"""No private exam content. Test redundant labels, omissions and age of snapshots."""
import json
from copy import deepcopy

import pytest

from utils.qcm80_feedback import sections, booklet_explanation


def sample(key="D", old=False):
    items = ["Alpha", "Beta", "Gamma", "Delta"][:3 if old else 4]
    correct = "C" if old else "D"
    ref = "Article de démonstration"
    notes = {chr(65+i): "Raison de " + opt for i, opt in enumerate(items)}
    q = dict(type="single_choice", options=items, correct_answer=correct,
             reference=ref, remediation="Action utile", feedbacks=notes)
    if old:
        q.update(question_id="QA-CDPO-V5-S2-Q31",
                 explanation="Réponse C — Raison de Gamma\n\nChoix A — Raison de Alpha\n\n"
                             "Choix B — Raison de Beta\n\nRéférence · " + ref)
        notes[correct] += "\n\nRéférence · " + ref
    else:
        q.update(qcm80_feedback_v=1, explanation="Règle générale")
    record = dict(correct_answer_json=correct, user_answer_json=json.dumps(key),
                  is_correct=key == correct, selected_feedback=notes.get(key, "Sans réponse."),
                  correct_feedback=notes[correct], explanation=q["explanation"])
    return q, record


@pytest.mark.parametrize("old", [True, False])
@pytest.mark.parametrize("ans", ["A", "B", "correct", "Je ne sais pas encore"])
def test_summary(old, ans):
    if ans == "correct":
        ans = "C" if old else "D"
    q,r=sample(ans,old)
    frozen=deepcopy((q,r))
    parts=sections(q,r)
    assert parts["blank"] == (len(ans)>1)
    assert bool(parts["error"]) == (len(ans)==1 and not r["is_correct"])
    assert parts["reference"] == q["reference"]
    assert parts["action"] == q["remediation"]
    all_lines = "\n".join([parts["reason"],parts["rule"],parts["error"],*parts["others"]])
    for name in q["options"]:
        assert all_lines.count("Raison de "+name)==1
    pdf = booklet_explanation(q,r)
    assert parts["reference"] not in pdf and pdf.count(parts["reason"])==1
    assert (q,r)==frozen


def test_keep_unrecognised_archives():
    q,r=sample("A",True)
    r["explanation"] += "\n\nConsigne spécifique à préserver."
    assert sections(q,r) is None
    assert booklet_explanation(q,r)==""
    q,r=sample()
    del q["qcm80_feedback_v"]
    assert sections(q,r) is None


def test_no_repeat_on_equivalent_wording():
    q,r=sample("A")
    r["explanation"] = "  raison de   delta."
    assert sections(q,r)["rule"]==""
    r["explanation"]="Raison de Delta si x < 5"
    r["correct_feedback"]="Raison de Delta si x > 5"
    assert sections(q,r)["rule"]==r["explanation"]
