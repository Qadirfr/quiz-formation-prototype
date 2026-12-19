"""Trainer-only exports. Synthetic attempts; no hosted credentials required."""
import io
import zipfile

import pytest

from utils import booklets_ui as ui, db_runtime, enrolment, learner_db


@pytest.mark.parametrize("enabled, trainer, signed", [
    (False, True, True), (True, False, True), (True, True, False)
])
def test_fail_closed(enabled, trainer, signed, monkeypatch):
    monkeypatch.setenv("QA_BOOKLETS_V243", str(int(enabled)))
    monkeypatch.setattr(ui.st, "session_state", {"trainer_proof": signed})
    with db_runtime.learner_records(trainer=trainer):
        with pytest.raises(PermissionError):
            ui.trainer()


def test_scoped_delivery_outdated_and_incomplete(monkeypatch, tmp_path):
    from test_booklet_source import _attempt
    monkeypatch.setenv("QA_BOOKLETS_V243","1")
    monkeypatch.setenv("APP_DATABASE_MODE","sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH",str(tmp_path / "reports.sqlite"))
    learner_db.init_learner_db.cache_clear()
    monkeypatch.setattr(ui.st, "session_state", {"trainer_proof": True})
    group = "Promotion privée"
    day = enrolment.today()
    enrolment.cohort_settings(group, day, day, day, [])
    names = {f"demo-{i}": f"Stagiaire {i}" for i in range(3)}
    with db_runtime.learner_records():
        for login, name in names.items():
            enrolment.invite(name, login, group)
            _attempt(learner_db.create_or_get_learner(name, login, group)["id"])
    files = []
    notices = []
    class Progress:
        def progress(self, *args, **kwargs):
            pass

        def empty(self):
            pass
    monkeypatch.setattr(ui.st, "progress", lambda *args, **kwargs: Progress())
    monkeypatch.setattr(ui.st, "text", notices.append)
    monkeypatch.setattr(ui.st, "warning", notices.append)
    monkeypatch.setattr(ui.st, "caption", notices.append)
    monkeypatch.setattr(ui.st, "download_button",
                        lambda label, data, **kw: files.append((label, data, kw)))
    monkeypatch.setattr(ui, "_render", lambda model: (model["name"] or "collectif").encode())
    with db_runtime.learner_records(trainer=True):
        copies = ui.source.list_copies(group, list(names))
        assert len(copies)==3
        ui._deliver(ui._ONE, names, copies[:1], group, {}, None)
        assert files.pop()[1].decode()==names[copies[0]["login"]]
        with pytest.raises(ValueError):
            ui._deliver(ui._ONE, names, [dict(copies[0], score=77)], group, {}, None)
        assert not files
        real = ui.source.load_copy
        def damaged(cohort, login, attempt):
            if login == "demo-1":
                raise ValueError("simulated damaged archive")
            return real(cohort,login,attempt)
        monkeypatch.setattr(ui.source, "load_copy", damaged)
        ui._deliver(ui._ZIP, names, copies, group, {}, None)
        label, data, flags = files.pop()
        assert "2 sur 3" in label and flags["mime"]=="application/zip"
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assert sorted(archive.read(k) for k in archive.namelist()) == [b"Stagiaire 0",b"Stagiaire 2"]
        assert names["demo-1"] in notices
        ui._deliver(ui._GROUP, names, copies, group, {}, None)
        assert files.pop()[1] == b"collectif"
        assert any("sans comparaison" in n for n in notices)
        assert "/" not in ui._filename("../../A?*\n", 1)
    learner_db.init_learner_db.cache_clear()
