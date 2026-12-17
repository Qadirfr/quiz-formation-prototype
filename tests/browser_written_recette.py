"""Recette navigateur privée : python tests/browser_written_recette.py [02|03].

Nécessite CDPO_DOSSIER et CDPO_RECETTE=1. Lance un serveur éphémère sur
127.0.0.1 et une base SQLite neuve ; aucune copie ni clé dans les traces.
Les deux vues sont celles de written_ui, pas les pages de connexion de l'app.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import traceback

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STAGE = "préparation"
HOST = """
import os
import streamlit as st
from utils import enrolment, written_ui

st.set_page_config(layout="wide")
if st.query_params.get("role") == "trainer":
    written_ui.trainer()
else:
    login = os.environ["_TEST_LOGIN"]
    account = enrolment.account(login, code=os.environ["_TEST_INVITATION"])
    if not account:
        st.stop()
    learner = {"email": login, "name": account["name"], "group_name": account["cohort"]}
    if st.query_params.get("role") == "results":
        published = written_ui.results_access(learner, account)
        st.caption("Bilans disponibles : " + str(len(published)))
        for result in published:
            written_ui.report(result)
    else:
        written_ui.learner_exam(learner, account)
"""


def stage(label):
    global STAGE
    STAGE = label
    print("→", label, flush=True)


def check(value):
    if not value:
        raise AssertionError()


def button(scope, name):
    return scope.get_by_role("button", name=name, exact=not isinstance(name, re.Pattern)).first


def check_read_only(page):
    check(page.locator('[data-testid="stDownloadButton"]').count() == 0)
    for label in ("Télécharger la copie JSON", "Exporter la copie remise (JSON)",
                  "Copie lisible et imprimable", "Télécharger le bilan imprimable"):
        check(not button(page, label).count())


def eventually(page, predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        page.wait_for_timeout(100)
    raise TimeoutError()


@contextlib.contextmanager
def serve(folder, login, invitation):
    driver = folder / "driver.py"
    driver.write_text(HOST, encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [sys.executable, "-m", "streamlit", "run", str(driver),
               "--server.address=127.0.0.1", "--server.headless=true", "--server.port=" + str(port),
               "--server.fileWatcherType=none", "--browser.gatherUsageStats=false"]
    env = dict(os.environ, PYTHONPATH=str(ROOT), _TEST_LOGIN=login, _TEST_INVITATION=invitation)
    proc = subprocess.Popen(command, env=env, cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(120):
            check(proc.poll() is None)
            with socket.socket() as client:
                if client.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(.1)
        else:
            raise TimeoutError()
        yield f"http://127.0.0.1:{port}/"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


class Run:
    def __init__(self, number, folder, browser):
        from utils import enrolment, written_catalog, written_exam

        self.number = number
        self.browser = browser
        self.errors = []
        self.folder = folder
        dossier = Path(os.environ["CDPO_DOSSIER"])
        fixtures = dossier / "04_Tests" / ("Sujet_" + number)
        self.answers = [r["answer"] for r in json.loads(next(fixtures.glob("COPIE*.json")).read_text())["answers"]]
        self.proposal = json.loads(next(fixtures.glob("REVUE*" if number == "02" else "PROPOSITION*")).read_text())
        self.model = json.loads(next(fixtures.glob("DEMANDE*")).read_text())
        self.scratch = secrets.token_hex(18)
        self.private_note = secrets.token_hex(18)
        self.staff = secrets.token_urlsafe(27)
        self.login = "test-" + secrets.token_hex(8)
        exam_map = written_catalog.import_exams(dossier, self.staff)
        self.slug = next(k for k in exam_map if ("-" + number + "-") in k)
        self.title = next(r["title"] for r in written_exam.catalog() if r["slug"] == self.slug)
        today = enrolment.today()
        enrolment.cohort_settings(self.login, today, today, today, ["written:" + self.slug])
        self.invitation = enrolment.invite("Recette", self.login, self.login)
        account = enrolment.account(self.login, code=self.invitation)
        self.token = enrolment.written_token(account, self.slug)
        self.paper = lambda: written_exam.learner_copy(self.login, self.token)

    def visit(self, role="learner", mobile=False):
        page = self.browser.new_page(viewport={"width": 390 if mobile else 1460, "height": 940})
        page.set_default_timeout(10000)
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
            (self.url, "data:", "blob:")) else route.abort())
        page.on("pageerror", lambda _: self.errors.append("JS"))
        private = [self.scratch] if role == "trainer" else [
            self.staff, self.token, self.private_note, '"model_answer"', '"review.proposal"', '"proposed_total"',
            *[row["expected"][:80] for row in self.model["questions"] if len(row["expected"]) > 80]]
        forbidden = [item.encode() for item in private]

        def inspect(payload):
            data = payload if isinstance(payload, bytes) else payload.encode()
            if any(marker in data for marker in forbidden):
                self.errors.append("private")
        page.on("websocket", lambda socket: socket.on("framereceived", inspect))
        page.goto(self.url + "?role=" + role, wait_until="domcontentloaded")
        return page

    def save(self, page, frame, predicate):
        save = frame.locator("#save")
        if save.is_enabled():
            save.click()
        eventually(page, lambda: predicate(self.paper()))

    def learner(self):
        stage("R03 · conditions avant le départ")
        p = self.visit()
        start = button(p, re.compile("Démarrer les 3 heures"))
        start.wait_for()
        check(not self.paper()["deadline"])
        start.click()
        f = p.frame_locator("iframe").first
        f.locator("#answer").wait_for()
        initial = self.paper()
        check(initial["deadline"] - initial["started_at"] == 10800)
        stage("R04 · brouillon, transfert, sauvegarde")
        draft = f.locator("#draft")
        if not draft.is_visible():
            f.locator("details.scratch > summary").click()
        draft.fill(self.scratch)
        f.locator("#transfer").click()
        if f.locator("#accept").is_visible():
            f.locator("#accept").click()
        check(self.scratch in f.locator("#answer").input_value())
        f.locator("#answer").fill(self.answers[0])
        if not draft.is_visible():
            f.locator("details.scratch > summary").click()
        draft.fill(self.scratch)
        f.locator('[data-question="8"]').click()
        f.locator("#flag").click()
        self.save(p, f, lambda row: row["position"] == 8 and 8 in row["flags"]
                  and row["answers"].get("1") == self.answers[0] and row["scratch"].get("1") == self.scratch)
        stage("Travail privé · téléchargement JSON")
        f.locator("#backup").click()
        with p.expect_download() as download:
            f.locator("#accept").click()
        backup = download.value.path()
        data = json.loads(backup.read_text())
        check(data["schema"] == "qa.cdpo.travail.v1" and self.scratch in backup.read_text())
        check(self.staff not in backup.read_text() and self.token not in backup.read_text())
        stage("Travail privé · import, annulation puis confirmation")
        f.locator("#answer").fill("Texte à remplacer")
        self.save(p, f, lambda row: bool(row["answers"].get("8")))
        # A local work file must never extend the server deadline.
        data["state"]["end"] += 60000
        f.locator("#backupFile").set_input_files({
            "name": "autre.json", "mimeType": "application/json", "buffer": json.dumps(data).encode()})
        f.get_by_text(re.compile("Fichier incompatible")).wait_for()
        check(self.paper()["deadline"] == initial["deadline"])
        check(f.locator("#answer").input_value() == "Texte à remplacer")
        for confirm in (False, True):
            with p.expect_file_chooser() as picker:
                f.locator("#resumeFile").click()
            picker.value.set_files({"name": "travail.json", "mimeType": "application/json", "buffer": backup.read_bytes()})
            f.locator("#accept" if confirm else "#cancel").click()
            if not confirm:
                check(f.locator("#answer").input_value() == "Texte à remplacer")
        self.save(p, f, lambda row: row["position"] == 8 and 8 in row["flags"] and not row["answers"].get("8"))
        p.close()
        stage("R03–R04 · reprise sur mobile et échéance unique")
        p = self.visit(mobile=True)
        f = p.frame_locator("iframe").first
        f.locator("#answer").wait_for()
        check(self.paper()["deadline"] == initial["deadline"])
        check(f.locator("#answer").input_value() == "")
        f.locator("#mob").click()
        f.locator("#filter").select_option("flagged")
        check(f.locator('[data-question="8"]').is_visible())
        f.locator("#filter").select_option("all")
        f.locator('[data-question="1"]').click()
        check(f.locator("#answer").input_value() == self.answers[0])
        check(f.locator("#draft").input_value() == self.scratch)
        p.set_viewport_size({"width": 1460, "height": 940})
        stage("R06 · tentative de remise incomplète")
        f.locator('[data-question="2"]').click()
        f.locator("#answer").fill("   ")
        f.locator("#review").click()
        check(not f.locator("#send").is_visible() or not f.locator("#send").is_enabled())
        button(f, "Retour").click()
        check(self.paper()["state"] == "draft")
        stage("R06 · rédaction des 12 réponses, relecture")
        for i in range(2, 13):
            f.locator(f'[data-question="{i}"]').click()
            f.locator("#answer").fill(self.answers[i-1])
        self.save(p, f, lambda row: all(row["answers"].get(str(i)) == v for i, v in enumerate(self.answers, 1)))
        f.locator("#review").click()
        f.locator("#send").click()
        f.locator("#cancel").click()
        check(self.paper()["state"] == "draft")
        stage("R06–R08 · remise définitive, accusé et verrouillage")
        f.locator("#send").click()
        f.locator("#accept").click()
        p.get_by_text(re.compile("En attente de correction")).first.wait_for()
        row = self.paper()
        check(row["state"] == "submitted" and not row["scratch"] and not row["flags"])
        check([row["answers"][str(i)] for i in range(1, 13)] == self.answers)
        p.locator("iframe").first.wait_for(state="detached")
        check(not self.errors)
        p.get_by_text(re.compile("Remise confirmée")).first.wait_for()
        check_read_only(p)
        p.close()
        self.results(0)

    def results(self, count):
        p = self.visit("results")
        p.get_by_text("Bilans disponibles : " + str(count), exact=True).wait_for()
        if count:
            p.get_by_text(re.compile(r"^Q12 ·")).first.wait_for()
            metrics = p.locator('[data-testid="stMetricValue"]').all_inner_texts()
            wanted = ["57 / 75", "22.75 / 30", "12.25 / 15", "22 / 30"] if self.number == "02" else [
                "0 / 75", "0 / 30", "0 / 15", "0 / 30"]
            check(metrics == wanted)
        check_read_only(p)
        check(not self.errors)
        p.close()

    def instructor(self):
        p = self.visit("trainer")
        selector = p.get_by_role("combobox").first
        selector.wait_for()
        selector.click()
        p.get_by_role("option").filter(has_text=self.title).first.click()
        check_read_only(p)
        p.get_by_label("Code formateur de l’épreuve", exact=True).fill(self.staff)
        button(p, "Accéder aux copies").click()
        return p

    def trainer(self):
        stage("R09 · vérification et export de la demande")
        p = self.instructor()
        for label in ("Exporter la copie remise (JSON)", "Copie lisible et imprimable"):
            with p.expect_download() as downloaded:
                button(p, label).click()
            exported = downloaded.value.path().read_text(encoding="utf-8")
            check(not any(item in exported for item in (self.scratch, self.staff, self.token)))
            if label.endswith("(JSON)"):
                final = json.loads(exported)
                check(final["schema"] == "qa.cdpo.copie.v1")
                check([item["answer"] for item in final["answers"]] == self.answers)
            else:
                check(exported.count("<blockquote>") == 12)
        check(not button(p, "Télécharger le bilan imprimable").count())
        button(p, "Échanges avec le Coach").click()
        p.get_by_text("Relire les réponses et préparer la demande", exact=True).first.click()
        p.get_by_text(re.compile("J.ai relu les 12 réponses")).first.click()
        button(p, "Préparer la demande").click()
        with p.expect_download() as download:
            button(p, "Télécharger la demande JSON").click()
        raw = download.value.path().read_text()
        packet = json.loads(raw)
        check(packet["schema"] == "qa.cdpo.demande.v1")
        check(not any(item in raw for item in (self.scratch, self.login, self.staff, self.token)))
        check([q["answer"] for q in packet["questions"]] == self.answers)
        expected = packet["modele_retour"]["reference"]
        check(self.proposal["reference"] != expected)
        stage("R10 · refus de la proposition liée à une autre remise")
        p.get_by_label("Coller le JSON", exact=True).fill(json.dumps(self.proposal, ensure_ascii=False))
        button(p, "Importer la proposition de mon agent").click()
        p.get_by_text(re.compile("La référence ne correspond pas")).first.wait_for()
        stage("R11 · proposition adaptée à la référence de cette remise de test")
        # A fresh submission cannot have the fixture's original ID or timestamp.
        # Keep every excerpt, point and opinion from the supplied fixture.
        proposal = dict(self.proposal, reference=expected)
        p.get_by_label("Coller le JSON", exact=True).fill(json.dumps(proposal, ensure_ascii=False))
        button(p, "Importer la proposition de mon agent").click()
        p.get_by_text(re.compile("0 / 12 questions validées · Proposition reçue")).first.wait_for()
        check(self.paper()["state"] == "submitted")
        stage("R12 · première décision puis reprise dans un autre navigateur")
        p.get_by_label("Motif interne", exact=True).fill(self.private_note)
        p.get_by_label("Motif interne", exact=True).press("Tab")
        button(p, "Valider la proposition en l’état").click()
        p.get_by_text(re.compile("^1 / 12 questions validées")).first.wait_for()
        button(p, "Grille et historique").click()
        with p.expect_download() as exported:
            button(p, "Exporter la grille JSON").click()
        grid = json.loads(exported.value.path().read_text())
        check(grid["proposed_total"] == (57 if self.number == "02" else 0))
        check(grid["final_total"] is None and grid["review"]["notes"][0] == self.private_note)
        button(p, "Bilan et avis final").click()
        check(not button(p, "Valider la correction finale").is_enabled())
        p.close()
        self.results(0)
        p = self.instructor()
        button(p, "Correction").click()
        for i in range(2, 13):
            stage(f"R12 · décision {i}/12")
            button(p, "Valider la proposition en l’état").click()
            p.get_by_text(re.compile(f"^{i} / 12 questions validées")).first.wait_for()
        stage("R13 · validation du bilan")
        button(p, "Bilan et avis final").click()
        button(p, "Reprendre l’avis proposé").click()
        # Do not click a transient button belonging to the previous Streamlit
        # revision while the fragment is swapping out the opinion fields.
        p.get_by_text("Modifications non enregistrées.", exact=False).first.wait_for()
        button(p, "Enregistrer mon avis").click()
        p.get_by_text("Avis enregistré.", exact=True).first.wait_for()
        button(p, "Valider la correction finale").click()
        p.get_by_text(re.compile("Correction validée, non publiée")).first.wait_for()
        self.results(0)
        stage("R14 · publication distincte de la validation")
        p.get_by_text(re.compile("J.ai vérifié le destinataire")).first.click()
        button(p, "Publier la correction").click()
        eventually(p, lambda: self.paper()["state"] == "published")
        total = sum(v["score"] for v in self.paper()["marks"].values())
        check(total == (57 if self.number == "02" else 0))
        with p.expect_download() as downloaded:
            button(p, "Télécharger le bilan imprimable").click()
        html = downloaded.value.path().read_text(encoding="utf-8")
        check("Bilan ·" in html and not any(item in html for item in (
            self.scratch, self.staff, self.private_note, self.token)))
        self.results(1)
        check(not self.errors)
        p.close()
        p = self.visit()
        p.get_by_text(re.compile(r"^Q12 ·")).first.wait_for()
        check_read_only(p)
        check(not self.errors)
        p.close()


def main():
    if os.environ.get("CDPO_RECETTE") != "1":
        raise RuntimeError("Recette locale uniquement.")
    number = sys.argv[1] if len(sys.argv) > 1 else "02"
    check(number in ("02", "03"))
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="cdpo-web-") as directory, sync_playwright() as runtime:
        folder = Path(directory)
        os.environ.update(APP_DATABASE_MODE="sqlite", SQLITE_DB_PATH=str(folder / "test.sqlite"),
                          CDPO_WRITTEN_ENABLED="02,03")
        browser = runtime.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), headless=True,
                                          args=["--disable-gpu", "--disable-dev-shm-usage", "--no-proxy-server"])
        try:
            run = Run(number, folder, browser)
            with serve(folder, run.login, run.invitation) as run.url:
                run.learner()
                run.trainer()
            print("OK · parcours écrit", number)
        finally:
            browser.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never echo DOM snapshots, answer text, file contents or credentials.
        places = [str(x.lineno) for x in traceback.extract_tb(exc.__traceback__) if x.filename == __file__]
        print("ÉCHEC", STAGE, type(exc).__name__, "lignes", ",".join(places))
        sys.exit(1)
