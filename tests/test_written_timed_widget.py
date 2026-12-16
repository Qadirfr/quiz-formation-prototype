"""Offline-only component tests. No candidate data, server or deployment needed."""
import json
import os
from pathlib import Path
import shutil

import pytest

pw = pytest.importorskip("playwright.sync_api")
WIDGET = Path(__file__).resolve().parents[1] / "utils" / "written_timed_widget" / "index.html"


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as driver:
        exe = os.getenv("CHROMIUM_PATH") or shutil.which("chromium") or driver.chromium.executable_path
        if not Path(exe).is_file():
            pytest.skip("Set CHROMIUM_PATH to a local Chromium executable")
        instance = driver.chromium.launch(executable_path=exe)
        yield instance
        instance.close()


@pytest.fixture
def paper():
    return dict(id="sample", exam_id="SAMPLE-V1", subject_hash="1" * 64, started_at=1000.123,
                deadline=11800.123, server_now=1001.123, version=1, updated_at="2026-01-02T03:04:05Z",
                answers={}, scratch={}, flags=[], position=1, filter="all", limits=[0] * 12,
                questions=[dict(context="Contexte", domain="D", title="Cas " + str(i), task="Consigne",
                                points=5, suggested_minutes=11, number=i) for i in range(1, 13)])


@pytest.fixture
def page(browser):
    p = browser.new_page()
    errors = []
    p.set_default_timeout(3000)
    p.on("pageerror", lambda exc: errors.append(str(exc)))
    p.clock.install()
    p.add_init_script("""
        window.sent = [];
        addEventListener("message", e => {
            if (e.data.type === "streamlit:setComponentValue") sent.push(e.data.value);
        });
    """)
    p.goto(WIDGET.as_uri())
    yield p
    p.close()
    assert not errors


def render(p, paper, failure=None):
    p.evaluate('args => window.postMessage({type:"streamlit:render", args}, "*")',
               dict(paper=paper, failure=failure))


def event(p, n=1):
    p.wait_for_function("n => sent.length >= n", arg=n)
    return p.evaluate("n => sent[n-1]", n)


def ack(p, paper, ev):
    paper.update({k: ev[k] for k in ("answers", "scratch", "flags", "position", "filter")})
    paper.update(last_event=ev["event"], version=ev["version"] + 1)
    render(p, paper)


def test_save_queue_preserves_edits_and_mobile_filter(page, paper):
    page.set_viewport_size({"width": 360, "height": 780})
    render(page, paper)
    page.fill("#draft", "plan")
    page.fill("#answer", "début")
    page.click("#transfer")
    page.click("#cancel")
    assert page.input_value("#answer") == "début"
    page.click("#transfer")
    page.click("#accept")
    assert page.input_value("#answer") == "début\n\nplan"
    page.click("#flag")
    ev = event(page)
    page.fill("#answer", "réponse modifiée")
    page.click("#mob")
    page.select_option("#filter", "flagged")
    assert page.locator("[data-question='1']").is_visible()
    assert page.locator("[data-question]").count() == 1
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    ack(page, paper, ev)
    second = event(page, 2)
    assert second["answers"] == {"1": "réponse modifiée"} and second["scratch"] == {"1": "plan"}
    assert second["filter"] == "flagged" and second["flags"] == [1]
    ack(page, paper, second)
    page.reload()
    render(page, paper)
    assert page.input_value("#answer") == "réponse modifiée"
    assert page.locator("#flag").get_attribute("aria-pressed") == "true"
    page.click("#mob")
    assert page.input_value("#filter") == "flagged"


def test_recovery_conflict_and_retransmission(page, paper):
    render(page, paper)
    page.fill("#answer", "local")
    page.click("#save")
    ev = event(page)
    page.clock.fast_forward(10050)
    resent = event(page, 2)
    assert resent["event"] == ev["event"] and resent["delivery"] == 2
    render(page, paper, dict(id=ev["event"], message="Réseau", retry=True))
    page.click("#recovery button")
    failed = event(page, 3)
    assert failed["event"] != ev["event"] and failed["version"] == ev["version"]
    paper.update(version=2, answers={"1": "autre onglet"}, last_event="different")
    render(page, paper, dict(id=failed["event"], message="Conflit"))
    page.wait_for_selector("#recovery button")
    assert page.input_value("#answer") == "local"
    assert page.locator("#answer").get_attribute("readonly") is not None
    page.click("#recovery button")
    page.click("#accept")
    assert page.input_value("#answer") == "autre onglet"
    assert page.evaluate("sent.length") == 3


def test_private_file_rejects_mismatches_and_requires_confirmation(page, paper):
    paper.update(position=8, answers={"8": "réponse"}, scratch={"8": "notes"}, flags=[8])
    render(page, paper)
    page.click("#backup")
    with page.expect_download() as downloaded:
        page.click("#accept")
    data = json.loads(downloaded.value.path().read_bytes())
    assert data["schema"] == "qa.cdpo.travail.v1"
    z = data["state"]
    assert z["start"] == 1000123 and z["end"] == 11800123 and z["i"] == 7
    assert z["f"][7] and z["a"][7] == "réponse" and z["d"][7] == "notes"

    def upload(packet):
        page.set_input_files("#backupFile", {"name": "sample.json", "mimeType": "application/json",
                                             "buffer": json.dumps(packet).encode()})

    page.fill("#answer", "plus récent")
    for bad in (dict(data, subject_hash="other"), dict(data, schema="other"),
                *(dict(data, state=dict(z, **v)) for v in (
                    {"id": "other"}, {"end": z["end"] + 1}, {"test": True}, {"stop": 1},
                    {"f": [1] * 12}, {"d": []}, {"i": 12}))):
        upload(bad)
        page.wait_for_selector("#fileAlert:not(:empty)")
        assert not page.locator("#dialog").is_visible()
        page.evaluate("document.getElementById('fileAlert').textContent = ''")
    upload(data)
    page.click("#cancel")
    assert page.input_value("#answer") == "plus récent"
    upload(data)
    page.click("#accept")
    assert page.input_value("#answer") == "réponse"
    ev = event(page)
    if ev["answers"]["8"] == "plus récent":
        ack(page, paper, ev)
        ev = event(page, 2)
    assert ev["action"] == "save" and ev["answers"]["8"] == "réponse" and ev["position"] == 8
    assert set(ev).isdisjoint({"started_at", "deadline", "end"})


def test_complete_review_then_submit_once_with_no_private_fields(page, paper):
    paper.update(answers={str(n): "mot" for n in range(2, 13)}, flags=[8], scratch={"1": "privé"})
    paper["limits"][0] = 2
    render(page, paper)
    for invalid in ("   ", "trois mots ici"):
        page.fill("#answer", invalid)
        page.click("#review")
        assert page.is_disabled("#send")
        page.click(".review:first-of-type")
    page.fill("#answer", "<b>texte</b>")
    page.click("#review")
    assert page.locator(".copy b").count() == 0
    assert page.locator(".copy").first.text_content() == "<b>texte</b>"
    page.click("#send")
    page.click("#cancel")
    assert page.is_enabled("#send")
    page.click("#send")
    page.click("#accept")
    for i in range(1, 5):
        ev = event(page, i)
        if ev["action"] == "submit":
            break
        ack(page, paper, ev)
    assert ev["action"] == "submit" and ev["scratch"] == {} and ev["flags"] == []
    assert ev["answers"]["1"] == "<b>texte</b>" and len(ev["answers"]) == 12
    assert page.is_disabled("#send")


def test_monotonic_timer_and_expiry_do_not_send_late_edits(page, paper):
    paper.update(server_now=paper["deadline"] - 8)
    render(page, paper)
    page.wait_for_selector("#answer")
    assert "relecture" in page.text_content("#timeLabel")
    page.evaluate("Date.now = () => 0")
    page.clock.fast_forward(5000)
    render(page, paper)  # Streamlit re-renders stale props on a frame resize.
    page.clock.fast_forward(3500)
    ev = event(page)
    assert ev["action"] == "expire" and not ev["answers"] and not ev["scratch"]
    assert not page.locator("#answer").count() and not page.is_visible("#resumeFile")


def test_continuous_typing_and_error_with_stale_host_snapshot(page, paper):
    render(page, paper)
    stale = dict(paper)
    for i in range(10):
        page.fill("#answer", str(i))
        page.clock.fast_forward(450)
    first = event(page)
    ack(page, paper, first)
    page.fill("#answer", "nouveau")
    page.clock.fast_forward(1000)
    second = event(page, 2)
    render(page, stale, dict(id=second["event"], message="Base indisponible", retry=True))
    page.click("#recovery button")
    retry = event(page, 3)
    assert retry["version"] == paper["version"] and retry["answers"] == {"1": "nouveau"}


def test_offline_backup_before_expiry_no_late_text(page, paper):
    paper.update(server_now=paper["deadline"] - 30)
    render(page, paper)
    page.fill("#answer", "en transit")
    page.click("#save")
    page.clock.fast_forward(10100)
    page.clock.fast_forward(10100)
    page.wait_for_selector("#recovery button")
    page.fill("#answer", "local uniquement")
    page.click("#backup")
    with page.expect_download() as downloaded:
        page.click("#accept")
    data = json.loads(downloaded.value.path().read_bytes())
    assert data["state"]["a"][0] == "local uniquement"
    page.clock.fast_forward(11000)
    expiring = event(page, 3)
    assert expiring["action"] == "expire"
    assert not expiring["answers"] and not expiring["scratch"]


def test_rejected_backup_remains_visible_after_simultaneous_save_receipt(page, paper):
    render(page, paper)
    page.fill("#answer", "Saisie à conserver")
    page.click("#save")
    ev = event(page)
    page.set_input_files("#backupFile", {"name":"wrong.json", "mimeType":"application/json", "buffer": b"{}"})
    page.wait_for_selector("#fileAlert:not(:empty)")
    ack(page, paper, ev)
    page.wait_for_selector("#save:enabled")
    assert page.locator("#fileAlert").is_visible()
    assert page.input_value("#answer") == "Saisie à conserver"
