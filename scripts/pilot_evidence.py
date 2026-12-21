"""Reconcile the selected versions, scan attachments and isolate documents for review."""

import csv
import hashlib
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
import fitz
from asn1crypto import cms
from piao_pilot import ROOT, download, write
from validate_attachments import process


def read(name):
    with Path("out", name + ".csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def inventory():
    rows = read("pilota")
    wanted = {x["id"] for x in rows}
    if len(wanted) != 100:
        raise ValueError("pilot")
    entries = []
    for f in sorted(Path("pages").iterdir(), key=lambda f: int(f.name)):
        for x in json.loads(f.read_bytes())["items"]:
            if x["id"] not in wanted:
                continue
            for doc in x["allegati"]:
                key = doc["s3Key"]
                name = key.split("/")[-1]
                flag = bool(
                    re.search(
                        r"2[\s._-]3\b|2[\s._-]3_|risch|corr[u]|traspar|misur|processi|ptpct|ptpc|obbligh|mappatur",
                        name,
                        re.IGNORECASE,
                    )
                )
                entries.append(
                    {
                        "id": x["id"],
                        "comune": x["amministrazione"],
                        "estensione": name.rsplit(".", 1)[-1].lower(),
                        "candidato": flag,
                        "url": ROOT + "s3-download-piao.jsp?key=" + quote(key, safe=""),
                    }
                )
    if len(entries) != sum(int(r["allegati"]) for r in rows):
        raise ValueError("attachment count")
    write("out/allegati_pilota.csv", entries)


def fetch_entry(item):
    i, r = item
    f = Path("att", str(i))
    url = r["url"]
    if not url.startswith(ROOT + "s3-download-piao.jsp?key="):
        raise ValueError("source")
    download(url, f)
    if f.read_bytes()[:120].strip().startswith(b"Errore") and "%2B" in url:
        u = url.replace("%2B", "%252B")
        p = Path("retries", str(i) + "-2")
        download(u, p)
        if p.read_bytes().startswith((b"%PDF", b"0", b"PK")):
            p.with_suffix(".url").write_text(u)
    process(i)


def ocr(data, prefix):
    pages = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for i, page in enumerate(doc):
            dest = Path("ocr", prefix + "_" + str(i) + ".txt")
            if not dest.exists():
                scale = min(1050 / page.rect.width, 2400 / page.rect.height)
                raw = page.get_pixmap(
                    matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY
                ).tobytes("png")
                cmd = ["tesseract", "stdin", "stdout", "-l", "ita", "--psm", "6"]
                if Path("ita.traineddata").exists():
                    cmd.extend(["--tessdata-dir", "."])
                res = subprocess.run(cmd, input=raw, capture_output=True, timeout=90, check=True)
                dest.write_bytes(res.stdout)
            pages.append(dest.read_text())
    if pages and not any(t.strip() for t in pages):
        for i in range(len(pages)):
            raw = subprocess.run(
                [
                    "pdftoppm",
                    "-f",
                    str(i + 1),
                    "-l",
                    str(i + 1),
                    "-singlefile",
                    "-scale-to",
                    "1550",
                    "-gray",
                    "-",
                ],
                input=data,
                capture_output=True,
                timeout=90,
                check=True,
            )
            cmd = ["tesseract", "stdin", "stdout", "-l", "ita"]
            if Path("ita.traineddata").exists():
                cmd.extend(["--tessdata-dir", "."])
            pages[i] = subprocess.run(
                cmd, input=raw.stdout, capture_output=True, timeout=90, check=True
            ).stdout.decode()
    return "\f".join(pages)


patterns = {
    "rischi": r"rischi[o]? corrutt|evento rischioso|eventi rischiosi|rischio di corruzione|rischi di corruzione",
    "processi": r"mappatura (?:dei |di )?processi|area di rischio|aree di rischio",
    "misure": r"misure (?:di prevenzione|generali|specifiche|di trattamento|anticorruzione)|trattamento del rischio",
    "trasparenza": r"obblighi di pubblicazione|amministrazione trasparente|obblighi di trasparenza",
    "governo": r"\brpct\b|piano triennale di prevenzione|\bptpct\b|responsabile della prevenzione della corruzione",
}


def signals(t):
    norm = " ".join(t.lower().split())
    hits = [k for k, p in patterns.items() if re.search(p, norm)]
    strong = ("rischi" in hits or "processi" in hits or "misure" in hits) and len(hits) >= 2
    return "|".join(hits), strong


def analyse():
    owners = {}
    results = []
    detail = []
    for x in read("pilota"):
        src = Path("pilot", x["id"] + ".pdf")
        if not src.is_file():
            raise ValueError(x["id"])
        b = src.read_bytes()
        if hashlib.sha256(b).hexdigest() != x["sha256"]:
            raise ValueError("changed document")
        t = src.with_suffix(".full").read_text()
        if len(t.strip()) < 500 or sum(c.isalpha() for c in t) < len(t) * 0.15:
            owners[x["sha256"]] = x["id"]
            t = ocr(b, x["id"])
            Path("ocr", x["id"] + ".full").write_text(t)
        section = src.with_suffix(".txt")
        block = section.read_text() if section.exists() else ""
        hits, signal = signals(block)
        results.append(
            {
                "id": x["id"],
                "comune": x["name"],
                "originale": x["status"],
                "ocr": x["sha256"] in owners,
                "temi_intervallo": hits,
                "segnale_intervallo": signal,
                "temi_documento": signals(t)[0],
            }
        )
    for i, r in enumerate(read("allegati_pilota")):
        d = json.loads(Path("texts", str(i) + ".json").read_bytes())
        parts = []
        pages = 0
        method = "testo"
        for v in d["parti"]:
            t = Path("texts", v["key"] + ".txt").read_text()
            pages += v["pagine"]
            if v["tipo"].startswith("pdf") and len(t.strip()) < 200:
                method = "OCR"
                if d["sha256"] in owners:
                    t = Path("ocr", owners[d["sha256"]] + ".full").read_text()
                    method = "OCR duplicato"
                else:
                    b = (
                        Path("retries", str(i) + "-2") if d["url_recupero"] else Path("att", str(i))
                    ).read_bytes()
                    if b.startswith(b"PK"):
                        import io

                        with zipfile.ZipFile(io.BytesIO(b)) as z:
                            b = z.read(v["parte"])
                    while b.startswith(b"0"):
                        b = cms.ContentInfo.load(b)["content"]["encap_content_info"][
                            "content"
                        ].native
                    t = ocr(b, "a" + v["key"])
            parts.append(t)
        hits, signal = signals(" ".join(parts))
        detail.append(
            {
                **r,
                "indice": i,
                "sha256": d["sha256"],
                "url_recupero": d["url_recupero"],
                "formati": "|".join(sorted({v["tipo"] for v in d["parti"]})),
                "parti": len(parts),
                "pagine_pdf": pages,
                "lettura": method if any(t.strip() for t in parts) else "non_letto",
                "temi": hits,
                "segnale": signal,
            }
        )
    write("out/verifica_allegati.csv", detail)
    write("out/verifica_principali.csv", results)


if __name__ == "__main__":
    os.environ["OMP_THREAD_LIMIT"] = "1"
    for folder in ("att", "retries", "texts", "ocr"):
        Path(folder).mkdir(exist_ok=True)
    inventory()
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch_entry, enumerate(read("allegati_pilota"))))
    analyse()
