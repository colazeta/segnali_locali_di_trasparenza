import sys
from pathlib import Path
from copy import deepcopy
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import piao_portal as api
from piao_pilot import choose


def batch():
    return {
        "total": 2,
        "totalPages": 1,
        "pageSize": 100,
        "page": 1,
        "success": True,
        "items": [
            {
                "id": str(i),
                "versione": 1,
                "dataPubblicazione": "12/01/2026",
                "dataApprovazione": "11/01/2026",
            }
            for i in [1, 2]
        ],
    }


def test_drift():
    a = batch()
    api.validate([a], a)
    b = deepcopy(a)
    b["items"][0]["dataPubblicazione"] = "13/01/2026"
    with pytest.raises(ValueError):
        api.validate([a], b)


def test_dupes():
    a = batch()
    a["items"][1]["id"] = "1"
    with pytest.raises(ValueError):
        api.validate([a], a)


@pytest.mark.parametrize(
    "key,value", [("total", 3), ("page", 2), ("totalPages", 2), ("success", False), ("items", [])]
)
def test_bad_pages(key, value):
    a = batch()
    a[key] = value
    with pytest.raises(ValueError):
        api.validate([a], a)


def test_missing():
    assert api.iso(None) == ""
    assert api.iso("01/10/2026") == "2026-10-01"
    with pytest.raises(ValueError):
        api.iso("31/02/2026")


def test_empty_sample():
    with pytest.raises(ValueError):
        choose([], {})


def test_index_is_not_content():
    from piao_pilot import section

    t = "2.3 Rischi corruttivi e trasparenza ..... 4\n3.1 Struttura organizzativa .... 5\f2.3 Rischi corruttivi e trasparenza\nMisure\fSezione 3 - Organizzazione e capitale umano\nPersonale"
    info, block = section(t)
    assert info["start"] == 2 and info["end"] == 3
    assert "Misure" in block and "Personale" not in block


def test_same_page_boundaries():
    from piao_pilot import section

    info, block = section(
        "2.3 Rischi corruttivi e trasparenza\nSi rinvia al piano\n3.1 Struttura organizzativa"
    )
    assert info["rinvio"] and info["end"] == 1 and "3.1" not in block


def test_scan_without_text():
    from piao_pilot import section

    assert section("\f")[0]["status"] == "testo_scarso"
