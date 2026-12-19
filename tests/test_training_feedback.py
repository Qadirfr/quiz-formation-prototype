"""Synthetic and independent of the private training kit."""
import json
from types import SimpleNamespace

import pytest

from utils import training_feedback as f


def data(obj):
    return json.dumps(obj).encode()


def upload(raw, size=None):
    return SimpleNamespace(size=len(raw) if size is None else size, getvalue=lambda:raw)


def test_feedback_roundtrip_and_scope():
    result = f.make_feedback(" Audit  interne ", {"aide":"   Cas  ", "question":" "}, "Dossier A", "12")
    assert result["avis"] == {"aide":"Cas"}
    assert result["formation"] == "AUDIT INTERNE"
    assert result == f.parse_feedback("audit interne", b"\xef\xbb\xbf"+data(result))
    with pytest.raises(ValueError):
        f.parse_feedback("cdpo", data(result))
    with pytest.raises(ValueError):
        f.parse_feedback("audit interne", data(dict(result, identity="secret")))


def test_ignored_answers_and_duplicate_p20_feedback():
    base = dict(version="CDPO-P20-1.0", code="unknown1", choix=["A"]*20, ecrits=["hidden","hidden"],
                avis=["level","ambiguous","help"])
    result = f.parse_feedback("CDPO", data(base))
    assert result["avis"] == {"aide":"help","ambiguite":"ambiguous","difficulte":"level"}
    assert "hidden" not in str(result) and "unknown1" not in str(result)
    rows, doubles, bad = f.read_batch("CDPO", [upload(data(base)), upload(data(dict(base,code="unknown2")))])
    assert rows == [result] and doubles == 1 and not bad
    with pytest.raises(ValueError):
        f.parse_feedback("Audit",data(base))


@pytest.mark.parametrize("bad",[b"{",b'{"k":1,"k":2}',b"[]",b"\xff",b"["*5000,
    data(dict(version=f.PILOT, avis=["","",""])),data(dict(version=f.PILOT,avis=[1,2,3])),
    data(dict(version=f.PILOT,avis=["a","b"])),data(dict(version=f.PILOT,avis=["a","b","\udfff"])),
    data(dict(version=f.PILOT,avis=["a","b","c"*16001]))])
def test_bad_files(bad):
    assert f.read_batch("CDPO",[upload(bad)]) == ([],0,[1])


@pytest.mark.parametrize("value",["0","1.5","12345","6A","-1",3,None])
def test_number(value):
    with pytest.raises(ValueError):
        f.make_feedback("CDPO",{"aide":"example"},number=value)


def test_boundaries():
    for obj in ({}, {"aide":"   "}, {"other":"a"},{"aide":"\x00"}, {"aide":"a"*1201}):
        with pytest.raises(ValueError):
            f.make_feedback("CDPO",obj)
    with pytest.raises(ValueError):
        f.read_batch("CDPO",[upload(b"{}")]*31)
    assert f.read_batch("CDPO",[upload(b"{}",f.MAX_BYTES+1)]) == ([],0,[1])


def test_summary_redaction_and_threshold():
    rows = [f.make_feedback("ABC",dict(aide="secret "+str(i), priorite="x" if i else ""), "private title", "999")
            for i in range(3)]
    _, none = f.reports(rows[:2])
    assert none is None
    local, summary = f.reports(rows)
    assert summary["rubriques_renseignees"] == {"Aide attendue":3}
    for secret in ("secret","ABC","private title","999","Modification prioritaire"):
        assert secret not in str(summary)
        assert secret in str(local)
    with pytest.raises(ValueError):
        f.reports([rows[0],dict(rows[1],formation="DEF")])
