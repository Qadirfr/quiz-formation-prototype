"""Recette complète et isolée : python tests/browser_qcm80_streamlit.py.

Dépendances du projet + playwright et Chromium (variable CHROMIUM_PATH facultative).
Deux séries fictives et une invitation éphémère ; aucun accès à la production.
QCM80_TEST_EXPIRY=1 remplace le parcours de 180 min par deux expirations
en temps réel (durée configurée : 1 min), onglet fermé puis onglet ouvert.
"""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
LOGIN = "recette@example.invalid"
PRIVATE = "CORRECTION-RESERVEE-QCM80"
SERIES = ["Série 1 (V3)", "Série 2 (V4)"]


def fixture():
    from utils import database, enrolment

    ids = []
    for series in SERIES:
        quiz = {
            "quiz_title": f"CDPO – Examen blanc QCM · {series} · 80 questions",
            "question_set_type": "Examen blanc", "training_scope": "CDPO",
            "questions": [
                dict(type="single_choice", domain=f"Domaine {i % 3 + 1}",
                     question=f"Cas fictif {i} de la {series}. Quel choix retenez-vous ?",
                     options=["Je ne sais pas encore.", "Choix un", "Choix deux", "Choix trois"],
                     correct_answer="B", explanation=f"{PRIVATE} {i}")
                for i in range(1, 81)
            ],
        }
        ids.append(database.save_quiz(quiz, module="CDPO"))
    today = enrolment.today()
    enrolment.cohort_settings("Recette", today, today, today, [f"quiz:{qid}" for qid in ids])
    return ids, enrolment.invite("Essai", LOGIN, "Recette")


@contextmanager
def serve(folder):
    # Same application, without the developer's data folder or local Streamlit secrets.
    shutil.copy2(ROOT / "app.py", folder)
    shutil.copytree(ROOT / "assets", folder / "assets")
    shutil.copytree(ROOT / "utils", folder / "utils", ignore=shutil.ignore_patterns("__pycache__"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [sys.executable, "-m", "streamlit", "run", "app.py",
               "--global.developmentMode=false", "--server.address=127.0.0.1",
               f"--server.port={port}", "--server.headless=true", "--server.fileWatcherType=none",
               "--browser.gatherUsageStats=false"]
    proc = subprocess.Popen(command, cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(160):
            assert proc.poll() is None, "Le serveur de test ne démarre pas"
            with socket.socket() as client:
                if client.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(.1)
        else:
            raise TimeoutError("Démarrage de Streamlit")
        yield f"http://127.0.0.1:{port}/"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def button(scope, name):
    return scope.get_by_role("button", name=name, exact=isinstance(name, str))


def visit(browser, url, code, *, trainer=False, width=1366):
    # browser.new_page creates a fresh browser context with no prior session.
    page = browser.new_page(viewport={"width": width, "height": 768})
    page.set_default_timeout(20000)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
        (url, "data:", "blob:")) else route.abort())
    if not trainer:
        page.keys_seen = []

        def inspect(payload):
            data = payload if isinstance(payload, bytes) else payload.encode()
            if PRIVATE.encode() in data:
                page.keys_seen.append(True)
        page.on("websocket", lambda socket: socket.on("framereceived", inspect))
    page.goto(url)
    if trainer:
        page.get_by_label("Mot de passe formateur", exact=True).fill(code)
        button(page, "Entrer comme formateur").click()
        page.get_by_role("tab", name="6. Historique quiz").click()
    else:
        page.get_by_label("Email ou identifiant", exact=True).fill(LOGIN)
        page.get_by_label("Code personnel de l’invitation", exact=True).fill(code)
        button(page, "Entrer comme apprenant").click()
        page.get_by_text("Choisir et passer un quiz", exact=True).wait_for()
    return page


def select_series(page, name, series):
    select = page.get_by_role("combobox", name=name, exact=True)
    if series in select.input_value():
        return
    option = page.get_by_role("option").filter(has_text=series)
    # Streamlit may remount the select while the new login page settles.
    for retry in range(3):
        select.scroll_into_view_if_needed()
        select.press("ArrowDown")
        try:
            expect(option).to_be_visible(timeout=1500)
            break
        except AssertionError:
            if retry == 2:
                raise
    option.click()
    expect(select).to_have_value(re.compile(re.escape(series)))


def reader(page):
    frame = page.frame_locator('iframe[src*="qcm80"]').first
    expect(frame.locator("#digits")).to_have_text(re.compile(r"0[23]:\d\d:\d\d"), timeout=20000)
    return frame


def choose(frame, index):
    frame.locator("#options label").nth(index).click()
    expect(frame.locator("#options input").nth(index)).to_be_checked()


def check_layout(page, frame):
    # The Streamlit toolbar must not overlap the countdown or the exit button.
    toolbar = page.locator('[data-testid="stHeader"]').bounding_box()
    top = toolbar["y"] + toolbar["height"] if toolbar else 0
    for selector in ("#digits", "#leave", "#numbers"):
        element = frame.locator(selector)
        expect(element).to_be_visible()
        box = element.bounding_box()
        assert top <= box["y"] and box["y"] + box["height"] <= page.viewport_size["height"], (selector, box)


def preview(browser, url, trainer):
    page = visit(browser, url, trainer, trainer=True)
    for series in SERIES:
        print("Aperçu formateur :", series, flush=True)
        select_series(page, "Quiz sauvegardés", series)
        button(page, re.compile("Tester les 80 questions")).click()
        frame = reader(page)
        expect(frame.locator("#preview")).to_be_visible()
        expect(frame.locator("#title")).to_contain_text(series)
        choose(frame, 0)
        frame.locator("#flag").click()
        frame.locator("#save").click()
        expect(frame.locator("#toast")).to_contain_text("aucune réponse enregistrée")
        frame.locator("#review").click()
        button(frame, "Remettre ma copie").click()
        button(frame, "Confirmer la remise").click()
        expect(frame.locator("#digits")).to_have_count(0)
    page.close()


def draft(conn, qid):
    rows = conn.execute("""
        SELECT p.entries, p.position, p.attempt_id, p.revision
        FROM quiz_progress p JOIN quiz_attempts a ON p.attempt_id=a.id
        WHERE a.quiz_id=? AND a.finished_at IS NULL
    """, (qid,)).fetchall()
    assert len(rows) == 1
    entries, position, attempt, revision = rows[0]
    return json.loads(entries), position, attempt, revision


def restore(frame, conn, qid, deadline):
    # Replace the flagged wrong answer by the right one and leave Q80.
    # Restore a manual checkpoint saved in the previous browser context.
    frame.locator("#flag").click()
    choose(frame, 0)
    frame.locator("#prev").click()
    expect(frame.locator("#auto")).to_contain_text("Enregistré à")
    entries, position, _, _ = draft(conn, qid)
    assert position == 78 and entries["79"] == "B" and entries["_qcm80"]["flags"] == []
    frame.locator("#history").click()
    expect(frame.locator("#details [data-load]")).to_have_count(1)
    frame.locator('#details [data-load="0"]').click()
    button(frame, "Restaurer").click()
    expect(frame.locator("#toast")).to_contain_text("Sauvegarde restaurée")
    expect(frame.locator("#number")).to_have_text("80")
    expect(frame.locator("#flag")).to_have_attribute("aria-pressed", "true")
    expect(frame.locator("#options input").nth(1)).to_be_checked()
    entries, position, _, _ = draft(conn, qid)
    assert position == 79 and entries["79"] == "C" and entries["_qcm80"]["flags"] == [79]
    assert entries["_qcm80"]["deadline"] == deadline


def learner(browser, url, code, conn, qid, series):
    print("Passation :", series, flush=True)
    width = 1366 if series == SERIES[0] else 1280
    page = visit(browser, url, code, width=width)
    select_series(page, "Quiz disponible", series)
    button(page, re.compile("^Démarrer.*180")).click()
    frame = reader(page)
    expect(frame.locator("#preview")).to_be_hidden()
    expect(frame.locator("#title")).to_contain_text(series)
    check_layout(page, frame)
    expect(frame.locator("#options .copy")).to_have_text(["Choix un", "Choix deux", "Choix trois"])
    expect(frame.locator("#numbers [data-jump]")).to_have_count(80)
    choose(frame, 0)
    expect(frame.locator("#auto")).to_contain_text("Enregistré à")
    entries, position, attempt, revision = draft(conn, qid)
    assert entries["0"] == "B" and position == 0 and revision > 0
    clock = entries["_qcm80"]
    assert clock["deadline"] - clock["started"] == 180 * 60

    frame.locator('#numbers [data-jump="79"]').click()
    check_layout(page, frame)
    frame.locator("#flag").click()
    choose(frame, 1)
    frame.locator("#save").click()
    expect(frame.locator("#toast")).to_contain_text("Sauvegarde confirmée")
    entries, position, current, version = draft(conn, qid)
    assert current == attempt and version > revision and position == 79
    assert entries["79"] == "C" and entries["_qcm80"]["flags"] == [79]
    previous_time = frame.locator("#digits").inner_text()
    frame.locator("#leave").click()
    button(frame, "Sauvegarder et quitter").click()
    button(page, "Reprendre").wait_for()
    assert not page.keys_seen, "Correction transmise avant remise"
    page.close()

    print("Reprise et remise :", series, flush=True)
    page = visit(browser, url, code, width=width)
    button(page, "Reprendre").click()
    frame = reader(page)
    check_layout(page, frame)
    expect(frame.locator("#number")).to_have_text("80")
    expect(frame.locator("#numAnswered")).to_have_text("2")
    expect(frame.locator("#flag")).to_have_attribute("aria-pressed", "true")
    expect(frame.locator("#options input").nth(1)).to_be_checked()
    assert frame.locator("#digits").inner_text() <= previous_time
    assert draft(conn, qid)[0]["_qcm80"]["deadline"] == clock["deadline"]
    restore(frame, conn, qid, clock["deadline"])
    check_layout(page, frame)
    frame.locator('#numbers [data-jump="0"]').click()
    expect(frame.locator("#options input").first).to_be_checked()
    frame.locator("#filter-flags").click()
    expect(frame.locator("#numbers [data-jump]")).to_have_count(1)
    frame.locator('#numbers [data-jump="79"]').click()
    frame.locator("#review").click()
    button(frame, "Remettre ma copie").click()
    expect(frame.locator("#details")).to_contain_text("78 questions resteront sans réponse")
    assert not page.keys_seen, "Correction transmise avant remise"
    button(frame, "Confirmer la remise").click()
    page.get_by_text("Synthèse visuelle", exact=True).wait_for()
    assert conn.execute("""SELECT id,score,max_score FROM quiz_attempts
                           WHERE quiz_id=? AND finished_at IS NOT NULL""",
                        (qid,)).fetchall() == [(attempt, 1, 80)]
    assert conn.execute("SELECT COUNT(*) FROM quiz_progress").fetchone()[0] == 0
    rows = conn.execute("""SELECT user_answer_json,score FROM learner_answers
                           WHERE attempt_id=? ORDER BY question_index""", (attempt,)).fetchall()
    assert len(rows) == 80
    assert json.loads(rows[0][0]) == "B" and rows[0][1] == 1
    assert json.loads(rows[-1][0]) == "C" and rows[-1][1] == 0
    page.close()


def expiry(browser, url, code, conn, ids):
    for index, (qid, series) in enumerate(zip(ids, SERIES)):
        print("Échéance à 1 minute :", series, flush=True)
        page = visit(browser, url, code)
        select_series(page, "Quiz disponible", series)
        button(page, re.compile("^Démarrer.*1 min")).click()
        frame = page.frame_locator('iframe[src*="qcm80"]').first
        expect(frame.locator("#digits")).to_have_text(re.compile(r"00:0[01]:\d\d"), timeout=20000)
        choose(frame, index)
        expect(frame.locator("#auto")).to_contain_text("Enregistré à")
        clock = draft(conn, qid)[0]["_qcm80"]
        assert clock["deadline"] - clock["started"] == 60
        # Close the first page without quitting. The server alone must finish
        # its copy. Leave the second page untouched until the report appears.
        if index == 1:
            page.get_by_text("Synthèse visuelle", exact=True).wait_for(timeout=82000)
            assert time.time() >= clock["deadline"]
        page.close()

    # Allow for one 30 s server watchdog tick after the first deadline.
    for _ in range(45):
        rows = conn.execute("""SELECT quiz_id,score,max_score FROM quiz_attempts
                               WHERE finished_at IS NOT NULL ORDER BY quiz_id""").fetchall()
        if len(rows) == 2:
            break
        time.sleep(1)
    assert rows == [(ids[0], 1, 80), (ids[1], 0, 80)]
    assert conn.execute("SELECT COUNT(*) FROM learner_answers").fetchone()[0] == 160
    assert conn.execute("SELECT COUNT(*) FROM quiz_progress").fetchone()[0] == 0
    print("OK : 2 remises automatiques, onglet fermé et onglet ouvert.")


def run():
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        db = folder / "recette.sqlite"
        trainer = secrets.token_urlsafe(27)
        test_expiry = os.getenv("QCM80_TEST_EXPIRY") == "1"
        os.environ.update(APP_DATABASE_MODE="sqlite", SQLITE_DB_PATH=str(db),
                          QUIZ_RESUME_ENABLED="1", QCM80_ENABLED="1",
                          QCM80_MINUTES="1" if test_expiry else "180",
                          QUIZ_TRAINER_PASSWORD=trainer,
                          PYTHONPATH=os.pathsep.join([str(folder), os.getenv("PYTHONPATH", "")]))
        ids, code = fixture()
        with closing(sqlite3.connect(db)) as conn, serve(folder) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM_PATH"))
            try:
                if test_expiry:
                    expiry(browser, url, code, conn, ids)
                    return
                preview(browser, url, trainer)
                for table in ("quiz_attempts", "learner_answers"):
                    assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
                for qid, series in zip(ids, SERIES):
                    learner(browser, url, code, conn, qid, series)
                print("OK : 2 aperçus et 2 copies vérifiées de bout en bout.")
            finally:
                browser.close()


if __name__ == "__main__":
    run()
