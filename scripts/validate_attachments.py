"""Read documents as data. Never execute embedded content."""

import csv, io, json, zipfile, hashlib, subprocess, concurrent.futures
from pathlib import Path
from xml.etree import ElementTree
import openpyxl
import xlrd
from asn1crypto import cms


def extract(data, label, depth=0):
    if depth > 4:
        raise ValueError("nesting")
    if data.lstrip().startswith(b"Errore"):
        return [("errore_fonte", label, "")]
    if data.startswith(b"0"):
        content = cms.ContentInfo.load(data)["content"]["encap_content_info"]["content"].native
        return [(kind + "-cms", name, t) for kind, name, t in extract(content, label, depth + 1)]
    if b"%PDF" in data[:512]:
        out = subprocess.run(
            ["pdftotext", "-layout", "-", "-"],
            input=data,
            capture_output=True,
            timeout=120,
            check=True,
        )
        return [("pdf", label, out.stdout.decode(errors="replace"))]
    buf = io.BytesIO(data)
    if data.startswith(b"PK") and zipfile.is_zipfile(buf):
        with zipfile.ZipFile(buf) as z:
            if sum(i.file_size for i in z.infolist()) > 300000000:
                raise ValueError("archive size")
            if "word/document.xml" in z.namelist():
                xml = ElementTree.fromstring(z.read("word/document.xml"))
                return [("docx", label, " ".join(xml.itertext()))]
            if "xl/workbook.xml" in z.namelist():
                w = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                res = []
                for s in w.worksheets:
                    res.append(
                        (
                            "xlsx",
                            label + " / " + s.title,
                            "\n".join(
                                " ".join(str(v) for v in row if v is not None) for row in s.values
                            ),
                        )
                    )
                w.close()
                return res
            res = []
            for i in z.infolist():
                if not i.is_dir():
                    try:
                        res.extend(extract(z.read(i), i.filename, depth + 1))
                    except (
                        ValueError,
                        KeyError,
                        OSError,
                        subprocess.SubprocessError,
                        xlrd.XLRDError,
                    ):
                        res.append(("errore_interno", i.filename, ""))
            return res
    if data.startswith(b"\xd0\xcf"):
        try:
            w = xlrd.open_workbook(file_contents=data)
        except (AssertionError, xlrd.XLRDError):
            from python_calamine import CalamineWorkbook

            wb = CalamineWorkbook.from_filelike(io.BytesIO(data))
            return [
                (
                    "xls",
                    label + " / " + name,
                    "\n".join(
                        " ".join(map(str, row)) for row in wb.get_sheet_by_name(name).to_python()
                    ),
                )
                for name in wb.sheet_names
            ]
        return [
            (
                "xls",
                label + " / " + s.name,
                "\n".join(
                    " ".join(str(v) for v in s.row_values(i) if v != "") for i in range(s.nrows)
                ),
            )
            for s in w.sheets()
        ]
    return [("ignoto", label, "")]


def process(i):
    f = Path("att", str(i))
    alt = sorted(Path("retries").glob(str(i) + "-*.url"))
    if alt:
        f = alt[0].with_suffix("")
    data = f.read_bytes()
    parts = extract(data, "")
    rows = []
    for j, (kind, label, t) in enumerate(parts):
        key = f"{i}_{j}"
        Path("texts", key + ".txt").write_text(t)
        rows.append(
            {
                "key": key,
                "tipo": kind,
                "parte": label,
                "caratteri": len(t.strip()),
                "pagine": t.count("\f") if kind.startswith("pdf") else 0,
            }
        )
    Path("texts", str(i) + ".json").write_text(
        json.dumps(
            {
                "sha256": hashlib.sha256(data).hexdigest(),
                "url_recupero": alt[0].read_text() if alt else "",
                "parti": rows,
            }
        )
    )


if __name__ == "__main__":
    Path("texts").mkdir(exist_ok=True)
    links = list(
        csv.DictReader(Path("out/allegati_pilota.csv").read_text(encoding="utf-8-sig").splitlines())
    )
    with concurrent.futures.ProcessPoolExecutor(4) as pool:
        futures = {
            pool.submit(process, i): i
            for i in range(len(links))
            if not Path("texts", str(i) + ".json").exists()
        }
        for future in concurrent.futures.as_completed(futures):
            if future.exception():
                print(futures[future], str(future.exception())[:250], flush=True)
