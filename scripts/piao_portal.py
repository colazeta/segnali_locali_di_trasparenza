"""Public PIAO catalogue since December 2026. Run from a fresh workspace."""

import json, time, hashlib, subprocess
from collections import defaultdict, Counter
from datetime import datetime, UTC
from pathlib import Path
from urllib.parse import urlencode
import csv
from piao_pilot import ROOT, population, write

CATEGORY = "Comuni e loro Consorzi e Associazioni"
SEARCH = ROOT + "ricerca-piao-ajax.jsp?"


def url(page, ipa=""):
    return SEARCH + urlencode(
        {
            "action": "search",
            "tipologia": CATEGORY,
            "amministrazione": "",
            "codiceIPA": ipa,
            "page": page,
            "pageSize": 100,
        }
    )


def get(link, path):
    for delay in [1, 3, 10, 30]:
        time.sleep(delay)
        try:
            raw = subprocess.check_output(["curl", "-fsSL", "--max-time", "90", link])
            data = json.loads(raw)
            path.write_bytes(raw)
            return data
        except (ValueError, subprocess.CalledProcessError):
            continue
    raise RuntimeError(link)


def check(page, i, total):
    count = (total + 99) // 100
    if not (
        page["success"] is True
        and total > 0
        and page["page"] == i
        and page["total"] == total
        and page["totalPages"] == count
        and page["pageSize"] == 100
        and len(page["items"]) == min(100, total - 100 * (i - 1))
    ):
        raise ValueError(f"Inconsistent page {i}")


def validate(pages, repeat):
    total = pages[0]["total"]
    if len(pages) != (total + 99) // 100:
        raise ValueError("Incomplete catalogue")
    check(repeat, 1, total)

    def signature(p):
        return [
            (x["id"], x["versione"], x["dataPubblicazione"], x["dataApprovazione"])
            for x in p["items"]
        ]

    if signature(pages[0]) != signature(repeat):
        raise ValueError("Changed head")
    seen = set()
    for i, p in enumerate(pages, 1):
        check(p, i, total)
        for x in p["items"]:
            if not x["id"] or x["id"] in seen:
                raise ValueError("Missing or repeated ID")
            seen.add(x["id"])
    if len(seen) != total:
        raise ValueError("Count mismatch")


def fetch():
    Path("pages").mkdir(exist_ok=False)
    get(SEARCH + "action=getAmministrazioni", Path("enti.json"))
    first = get(url(1), Path("pages/1"))
    check(first, 1, first["total"])
    for i in range(2, first["totalPages"] + 1):
        check(get(url(i), Path("pages", str(i))), i, first["total"])
    get(url(1), Path("repeat.json"))


def iso(s):
    return datetime.strptime(s, "%d/%m/%Y").date().isoformat() if s else ""


def identities(entities):
    names = defaultdict(set)
    for x in entities:
        if x["tipologia"] == CATEGORY:
            names[x["nome"]].add(x["codiceIpa"].lower())
    ambiguous = defaultdict(set)
    for name, codes in names.items():
        if len(codes) < 2:
            continue
        for code in codes:
            f = Path("ipa_" + code + ".json")
            data = json.loads(f.read_text()) if f.exists() else get(url(1, code), f)
            if not data["success"] or data["total"] != len(data["items"]):
                raise ValueError(code)
            for x in data["items"]:
                if x["amministrazione"] == name:
                    ambiguous[x["id"]].add(code)
    return names, ambiguous


def summarize():
    Path("out").mkdir(exist_ok=True)
    pages = [
        json.loads(p.read_bytes())
        for p in sorted(Path("pages").iterdir(), key=lambda p: int(p.name))
    ]
    validate(pages, json.loads(Path("repeat.json").read_bytes()))
    reg = list(
        csv.DictReader(
            Path("data/processed/municipalities.csv").read_text(encoding="utf-8-sig").splitlines()
        )
    )
    population(reg)
    ipa = {x["ipa_code"].lower(): x for x in reg}
    if "" in ipa or len(ipa) != len(reg) or len({x["istat_code"] for x in reg}) != len(reg):
        raise ValueError("Registry")
    names, ambiguities = identities(json.loads(Path("enti.json").read_bytes()))
    records = []
    links = defaultdict(list)
    for page in pages:
        stamp = datetime.fromtimestamp(
            Path("pages", str(page["page"])).stat().st_mtime, UTC
        ).isoformat()
        for x in page["items"]:
            codes = names.get(x["amministrazione"], set())
            route = "nome_esatto_univoco"
            if len(codes) > 1:
                codes = codes & ambiguities[x["id"]]
                route = "filtro_ipa"
            code = next(iter(codes)) if len(codes) == 1 else ""
            regrow = ipa.get(code, {})
            reason = route if regrow else ("fuori_registro" if code else "irrisolto")
            a = iso(x["dataApprovazione"])
            p = iso(x["dataPubblicazione"])
            diff = (datetime.fromisoformat(p) - datetime.fromisoformat(a)).days if a and p else ""
            key = (x.get("documentoPrincipale") or {}).get("s3Key") or ""
            attachments = sorted((al.get("s3Key") or "") for al in (x.get("allegati") or []))
            r = {
                "id": x["id"],
                "ente": x["amministrazione"],
                "ipa": code,
                "istat": regrow.get("istat_code", ""),
                "metodo": reason,
                "piano": x["piaoCode"],
                "versione": x["versione"],
                "approvazione": a,
                "pubblicazione": p,
                "giorni": diff,
                "allegati": len(attachments),
                "formato": key.rsplit(".", 1)[-1].lower() if "." in key else "",
                "impronta_chiavi": hashlib.sha256(
                    json.dumps([key, attachments]).encode()
                ).hexdigest(),
                "osservazione_utc": stamp,
            }
            records.append(r)
            if regrow:
                links[code].append(r)
    rows = []
    for code, x in ipa.items():
        rr = links[code]
        target = [r for r in rr if r["piano"] == "PIAO 26-28"]
        dates = [r["pubblicazione"] for r in target if r["pubblicazione"]]
        row = {
            k: x[k]
            for k in (
                "istat_code",
                "name",
                "region_name",
                "ipa_code",
                "pop_2026",
                "posas_ids",
                "area",
                "classe",
            )
        }
        row.update(
            record=len(rr),
            record_2026=len(target),
            stato="osservato_2026" if target else ("altri_cicli" if rr else "non_osservato"),
            prima_data_2026=min(dates, default=""),
            ultima_data_2026=max(dates, default=""),
        )
        rows.append(row)
    summary = {
        "totale": len(records),
        "pagine": len(pages),
        "metodo": Counter(r["metodo"] for r in records),
        "stato": Counter(r["stato"] for r in rows),
        "senza_date": sum(r["giorni"] == "" for r in records),
        "date_inverse": sum(isinstance(r["giorni"], int) and r["giorni"] < 0 for r in records),
    }
    write("out/pubblicazioni.csv", records)
    write("out/comuni.csv", rows)
    Path("out/controlli.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    fetch()
    summarize()
