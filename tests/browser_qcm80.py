"""Recette du composant QCM 80 : python tests/browser_qcm80.py

Prérequis : pip install playwright ; python -m playwright install chromium.
CHROMIUM_PATH peut désigner un autre exécutable. Ni serveur, ni base, ni
sujet d'examen : Playwright intercepte toutes les requêtes. Le parent ne
confirme une sauvegarde que sur ordre explicite du scénario.
"""
import os
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1] / "utils" / "qcm80_widget"
ORIGIN = "http://127.0.0.1:8111/"
HOST = """<!doctype html><body style="margin:0">
<script>
const messages = [];
const frame = document.createElement('iframe');
frame.style = "border:0;display:block;width:100%;height:900px";
frame.name = "exam";
window.addEventListener('message', ({source, data}) => {
    if (source !== frame.contentWindow) return;
    if (data.type === 'streamlit:componentReady') window.ready = true;
    if (data.type === 'streamlit:setFrameHeight') frame.style.height = data.height + 'px';
    if (data.type === 'streamlit:setComponentValue') messages.push(data.value);
});
frame.src = "index.html";
document.body.append(frame);
</script>"""


def respond(route):
    name = route.request.url.removeprefix(ORIGIN)
    if name == "host":
        route.fulfill(content_type="text/html; charset=utf-8", body=HOST)
    elif name in {"index.html", "exam.js", "exam.css"}:
        route.fulfill(path=ROOT / name)
    else:
        route.abort()


class Exam:
    def __init__(self, browser, *, width=1320, seconds=10800, **seed):
        self.page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
        self.page.set_default_timeout(5000)
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.page.route("**/*", respond)
        self.page.clock.install()
        self.page.goto(ORIGIN + "host")
        self.page.wait_for_function("window.ready === true")
        self.frame = self.page.frame(name="exam")
        # L'hôte garde les instantanés ; le navigateur reçoit uniquement la liste.
        self.saved = {}
        # Le premier choix visible A doit renvoyer la vraie clé B, pas sa position.
        self.data = dict(
            attempt="essai-24", title="Recette fictive", preview=False,
            questions=[{"text": f"Essai {i + 1} : <b>texte littéral</b>",
                        "options": [{"key": k, "text": "Proposition " + k} for k in "BCD"]}
                       for i in range(80)],
            answers={}, flags=[], position=0, revision=0, server_now=1700000000, checkpoints=[],
            deadline=1700000000 + seconds, ack=None, error=None, conflict=False,
        )
        self.data.update(seed)
        self.render()
        expect(self.at("#number")).to_have_text(str(self.data["position"] + 1))

    def at(self, selector):
        return self.frame.locator(selector)

    def render(self, **changes):
        self.page.evaluate("""args => frame.contentWindow.postMessage(
            {type: 'streamlit:render', args, disabled: false}, location.origin)""",
                           {**self.data, **changes})

    def event(self, expected):
        self.page.wait_for_function("messages.length > 0")
        packet = self.page.evaluate("messages.shift()")
        assert packet["event_id"] and packet["action"] == expected, packet
        assert packet["attempt"] == self.data["attempt"]
        assert packet["revision"] == self.data["revision"]
        return packet

    def accept(self, packet):
        if packet["action"] == "restore":
            assert not {"answers", "position", "flags"} & packet.keys()
            self.data.update(self.saved[packet["checkpoint_id"]])
        else:
            snapshot = {k: packet[k] for k in ("answers", "position", "flags")}
            self.data.update(snapshot)
            if packet.get("manual"):
                key = packet["event_id"][:24]
                self.saved[key] = snapshot
                entry = dict(id=key, at=self.data["server_now"], count=len(packet["answers"]),
                             position=packet["position"], flags_count=len(packet["flags"]))
                self.data["checkpoints"] = [entry, *self.data["checkpoints"][:2]]
        self.data.update(revision=self.data["revision"] + 1, ack=packet["event_id"])
        self.render()

    def close(self):
        assert not self.errors, self.errors
        assert not self.page.evaluate("messages.length"), "Envoi inattendu"
        assert self.frame.evaluate("!localStorage.length && !sessionStorage.length")
        self.page.close()


def edits_and_recovery(browser):
    x = Exam(browser)
    expect(x.at("#numbers button")).to_have_count(80)
    expect(x.at("#prev")).to_be_disabled()
    expect(x.at("#prompt b")).to_have_count(0)
    expect(x.at("#prompt")).to_contain_text("<b>texte littéral</b>")
    expect(x.at("#options label")).to_have_count(3)
    x.at("#options label").first.click()
    first = x.event("save")
    assert first["answers"] == {"0": "B"} and not first.get("manual")
    # Clics rapides pendant l'aller-retour réseau ; une réémission Streamlit
    # de l'ancien état ne doit écraser ni le choix, ni le repère, ni la position.
    x.frame.evaluate("""() => {
        const click = s => document.querySelector(s).click();
        click('#options input[value="1"]'); click('#options input[value="2"]');
        click('#flag'); click('#next');
    }""")
    x.render()
    x.page.clock.fast_forward(700)
    expect(x.at("#number")).to_have_text("2")
    assert not x.page.evaluate("messages.length")
    x.accept(first)
    second = x.event("save")
    assert second["answers"] == {"0": "D"} and second["flags"] == [0] and second["position"] == 1
    x.accept(second)
    x.at("#filter-flags").click()
    expect(x.at("#numbers button")).to_have_count(1)
    x.at("#numbers [data-jump='0']").click()
    expect(x.at("#options input").last).to_be_checked()
    x.accept(x.event("save"))
    x.at("#filter-blank").click()
    expect(x.at("#numbers button")).to_have_count(79)
    x.at("#numbers button").first.press("End")
    expect(x.at("#numbers [data-jump='79']")).to_be_focused()
    x.page.keyboard.press("Enter")
    x.accept(x.event("save"))
    x.at("#flag").press("Space")
    x.accept(x.event("save"))
    x.at("#save").click()
    saved = x.event("save")
    assert saved["manual"] is True
    assert sorted(saved["flags"]) == [0, 79] and saved["position"] == 79
    x.accept(saved)
    expect(x.at("#toast")).to_contain_text("Sauvegarde confirmée")
    x.at("#leave").click()
    x.at("#actions .primary").click()
    out = x.event("quit")
    assert out["answers"] == {"0": "D"} and out["position"] == 79
    x.close()

    # Nouvel appareil, même copie 20 minutes plus tard, sans stockage local.
    y = Exam(browser, width=375, seconds=9600, answers=out["answers"], flags=out["flags"],
             position=out["position"], revision=out["revision"] + 1)
    expect(y.at("#digits")).to_have_text(re.compile(r"02:(40:00|39:5\d)"))
    assert y.frame.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(y.at("#flag")).to_have_attribute("aria-pressed", "true")
    y.at("#showSide").click()
    expect(y.at("#flagCount")).to_have_text("2")
    y.at("#filter-flags").click()
    y.at("#numbers [data-jump='0']").click()
    expect(y.at("#drawer")).to_be_hidden()
    expect(y.at("#options input").last).to_be_checked()
    y.accept(y.event("save"))
    y.at("#clear").click()
    expect(y.at("#options input:checked")).to_have_count(0)
    expect(y.at("#flag")).to_have_attribute("aria-pressed", "true")
    y.accept(y.event("save"))
    assert y.data["answers"] == {} and sorted(y.data["flags"]) == [0, 79]
    y.close()


def failed_save(browser):
    x = Exam(browser, revision=7)
    x.at("#options label").nth(1).click()
    first = x.event("save")
    x.render(ack=first["event_id"], error="Échec temporaire")
    expect(x.at("#retry")).to_be_visible()
    expect(x.at("#options input").nth(1)).to_be_checked()
    x.at("#retry").click()
    retry = x.event("save")
    assert retry["answers"] == {"0": "C"} and not retry.get("manual")
    x.render(ack=retry["event_id"], error="Autre onglet plus récent", conflict=True)
    expect(x.at("#back")).to_be_visible()
    expect(x.at("#retry")).to_be_hidden()
    x.page.clock.fast_forward(3000)
    x.at("#back").click()
    x.event("back")
    x.close()


def checkpoints_mobile(browser):
    x = Exam(browser, width=375, position=4, answers={"4": "B"}, flags=[4], revision=5)
    for i in range(4):
        if i:
            x.frame.evaluate("""i => {
                document.querySelector('#next').click();
                document.querySelectorAll('#options input')[i % 3].click();
                document.querySelector('#flag').click();
            }""", i)
            auto = x.event("save")
            assert not auto.get("manual")
            expect(x.at("#history")).to_be_disabled()
            x.accept(auto)
        x.at("#save").click()
        saved = x.event("save")
        assert saved["manual"] is True
        x.accept(saved)
        expect(x.at("#history")).to_be_enabled()
    x.page.clock.fast_forward(1200000)  # 20 minutes sans actualisation serveur
    x.at("#history").click()
    expect(x.at("#details [data-load]")).to_have_count(3)
    assert x.at("#details").evaluate("el => el.scrollWidth <= el.clientWidth")
    x.at("#details [data-load='0']").click()
    x.at("#actions .secondary").click()
    expect(x.at("#details [data-load]")).to_have_count(3)
    assert not x.page.evaluate("messages.length")
    x.at("#details [data-load='2']").click()
    x.at("#actions .primary").click()
    request = x.event("restore")
    assert request["checkpoint_id"] == x.data["checkpoints"][2]["id"]
    # Un ancien rendu pendant la demande ne doit pas anticiper la restauration.
    x.render()
    expect(x.at("#number")).to_have_text("8")
    x.accept(request)
    expect(x.at("#number")).to_have_text("6")
    expect(x.at("#options input").nth(1)).to_be_checked()
    expect(x.at("#flag")).to_have_attribute("aria-pressed", "true")
    expect(x.at("#digits")).to_have_text(re.compile(r"02:(40:00|39:\d\d)"))
    assert x.frame.evaluate("document.documentElement.scrollWidth <= innerWidth")
    x.at("#showSide").click()
    expect(x.at("#numAnswered")).to_have_text("2")
    expect(x.at("#flagCount")).to_have_text("2")
    x.at("#hideSide").click()
    x.at("#flag").click()
    updated = x.event("save")
    assert updated["answers"] == {"4": "B", "5": "C"} and updated["flags"] == [4]
    x.close()


def refused_checkpoint(browser):
    x = Exam(browser, answers={"0": "C"}, flags=[0])
    x.at("#save").click()
    rejected = x.event("save")
    x.render(ack=rejected["event_id"], error="Échec temporaire")
    expect(x.at("#retry")).to_be_visible()
    expect(x.at("#options input").nth(1)).to_be_checked()
    x.at("#retry").click()
    retry = x.event("save")
    assert retry["manual"] is True
    x.accept(retry)
    x.at("#options label").last.click()
    x.accept(x.event("save"))
    x.at("#history").click()
    x.at("#details [data-load='0']").click()
    x.at("#actions .primary").click()
    restore = x.event("restore")
    x.render(ack=restore["event_id"], error="Restauration refusée", answers={}, flags=[])
    expect(x.at("#retry")).to_contain_text("Retour")
    x.at("#retry").click()
    expect(x.at("#options input").last).to_be_checked()
    expect(x.at("#flag")).to_have_attribute("aria-pressed", "true")
    x.page.clock.fast_forward(1000)
    x.close()


def restoring_at_deadline(browser):
    x = Exam(browser, seconds=45, answers={"0": "B"})
    x.at("#save").click()
    x.accept(x.event("save"))
    x.at("#clear").click()
    x.accept(x.event("save"))
    x.page.clock.fast_forward(35000)
    x.at("#history").click()
    x.at("#details [data-load='0']").click()
    x.at("#actions .primary").click()
    request = x.event("restore")
    x.page.clock.fast_forward(11000)
    expect(x.at("#timeLabel")).to_have_text("Temps écoulé")
    assert not x.page.evaluate("messages.length")
    x.accept(request)
    final = x.event("expire")
    assert final["answers"] == {"0": "B"} and final["revision"] == 3
    x.close()


def submission(browser):
    x = Exam(browser, position=79, flags=[12], answers={str(i): "C" for i in range(80)})
    x.at("#next").click()
    x.at("#details [data-jump='12']").first.click()
    expect(x.at("#number")).to_have_text("13")
    x.accept(x.event("save"))
    x.at("#review").click()
    x.at("#actions .primary").click()
    expect(x.at("#panelTitle")).to_contain_text("Confirmer")
    x.at("#actions .primary").click()
    packet = x.event("submit")
    assert packet["flags"] == [12] and len(packet["answers"]) == 80
    x.close()


def preview_and_blanks(browser):
    x = Exam(browser, preview=True, answers={str(i): "C" for i in range(79)})
    expect(x.at("#preview")).to_be_visible()
    x.at("#save").click()
    x.accept(x.event("save"))
    expect(x.at("#toast")).to_contain_text("aucune réponse enregistrée")
    x.at("#recent").click()
    expect(x.at("#details")).to_contain_text("limités à cet aperçu")
    x.at("#close").click()
    x.at("#review").click()
    x.at("#actions .primary").click()
    expect(x.at("#details .notice")).to_contain_text("Une question restera sans réponse")
    expect(x.at("#details")).to_contain_text("aucune copie ne sera remise")
    x.at("#actions .secondary").click()
    expect(x.at("#panelTitle")).to_contain_text("Relire")
    x.close()


def expiration(browser):
    x = Exam(browser, seconds=45)
    x.page.clock.fast_forward(30000)
    x.render()  # Un nouveau rendu ne doit pas rendre les secondes écoulées.
    x.at("#review").click()
    x.page.clock.fast_forward(17000)
    x.event("expire")
    x.page.clock.fast_forward(2000)
    x.close()


def pending_at_deadline(browser):
    x = Exam(browser, seconds=6)
    x.at("#options label").first.click()
    first = x.event("save")
    x.page.clock.fast_forward(7000)
    expect(x.at("#timeLabel")).to_have_text("Temps écoulé")
    assert not x.page.evaluate("messages.length")
    x.accept(first)
    final = x.event("expire")
    assert final["answers"] == first["answers"] and final["revision"] == 1
    x.close()


def unconfirmed_at_deadline(browser):
    x = Exam(browser, seconds=40)
    x.at("#options label").first.click()
    x.event("save")
    x.page.clock.fast_forward(17500)
    expect(x.at("#retry")).to_be_visible()
    x.page.clock.fast_forward(25000)
    x.event("expire")
    x.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH")) as browser:
            for test in (edits_and_recovery, failed_save, submission, preview_and_blanks,
                         expiration, pending_at_deadline, unconfirmed_at_deadline,
                         checkpoints_mobile, refused_checkpoint, restoring_at_deadline):
                test(browser)
                print("OK", test.__name__, flush=True)
