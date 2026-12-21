"""Stratified 2026 pilot. Only use the published PIAO search results."""

import csv, json, hashlib, subprocess, re, time, io, zipfile, concurrent.futures
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from collections import defaultdict, Counter

ROOT = "https://piao.dfp.gov.it/opencms/system/modules/it.portale.components.filters.piao/elements/"
POSAS = "https://demo.istat.it/data/posas/POSAS_2026_it_Comuni.zip"


def download(url, path):
    if path.exists():
        return
    for wait in (1, 4, 10):
        time.sleep(wait)
        tmp = path.with_suffix(".part")
        r = subprocess.run(
            [
                "curl",
                "-fsSL",
                "--max-time",
                "120",
                "--max-filesize",
                "80000000",
                url,
                "-o",
                str(tmp),
            ],
            check=False,
        )
        if r.returncode == 0 and tmp.stat().st_size:
            tmp.replace(path)
            return
    raise RuntimeError(path)


def population(reg):
    download(POSAS, Path("pop.zip"))
    with zipfile.ZipFile("pop.zip") as z, z.open("POSAS_2026_it_Comuni.csv") as f:
        rows = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"), delimiter=";")
        totals = {r[0]: (r[1], int(r[-1])) for r in rows if len(r) > 2 and r[2] == "999"}
    old = defaultdict(list)
    for code, (name, n) in totals.items():
        if code[:3] in ("090", "091", "092", "095", "111"):
            old[name].append(code)
    used = []
    for x in reg:
        k = x["istat_code"]
        ids = [k]
        if x["region_code"] == "20" and k not in totals:
            ids = old[x["name"]]
        if k == "024129":
            ids = ["024027", "024071"]
        if k == "018094":
            ids = ["018094", "018082"]
        if not ids or (len(ids) > 1 and k not in ("024129", "018094")):
            raise ValueError(k)
        used.extend(ids)
        n = sum(totals[i][1] for i in ids)
        x["pop_2026"] = n
        x["posas_ids"] = "|".join(ids)
        x["area"] = (
            "NO"
            if x["region_code"] == "07"
            else next(
                v
                for lim, v in [(3, "NO"), (8, "NE"), (12, "Centro"), (18, "Sud"), (20, "Isole")]
                if int(x["region_code"]) <= lim
            )
        )
        x["classe"] = next(
            v
            for lim, v in [
                (5000, "0-4999"),
                (15000, "5000-14999"),
                (50000, "15000-49999"),
                (10**8, "50000+"),
            ]
            if n < lim
        )
    if set(used) != set(totals) or len(used) != len(totals):
        raise ValueError("POSAS non riconciliato")


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def choose(reg, items):
    groups = defaultdict(list)
    for r in reg:
        x = items.get(r["ipa_code"].lower())
        if x:
            groups[r["area"], r["classe"]].append((r, x))
    sample = []
    for k, g in sorted(groups.items()):
        g.sort(
            key=lambda t: hashlib.sha256(
                ("piao-20261221-" + t[0]["istat_code"]).encode()
            ).hexdigest()
        )
        if len(g) < 5:
            raise ValueError(k)
        for r, x in g[:5]:
            row = {
                i: r[i]
                for i in (
                    "istat_code",
                    "name",
                    "ipa_code",
                    "region_name",
                    "pop_2026",
                    "area",
                    "classe",
                )
            }
            row.update(
                id=x["id"],
                version=x["versione"],
                date=x["dataPubblicazione"],
                allegati=len(x["allegati"]),
                key=x["documentoPrincipale"]["s3Key"],
            )
            sample.append(row)
    if len(sample) != 100:
        raise ValueError("Strati mancanti")
    return sample


START = re.compile(
    r"^(?:sez\.\s*|(?:sotto\s*)?sezione\s*)?(?:2\s*[.,_]\s*[234](?![.]?\d)\b.{0,58}(?:rischi?o?\s+corrutt|corruzione|anticorruzione)|(?:[“]?rischi corruttivi e trasparenza[”]?|prevenzione della corruzione)\s*$|rischi corruttivi e trasparenza\s*[-–:])",
    re.IGNORECASE,
)
END = re.compile(
    r"^(?:organizzazione e capitale(?: umano)?$|sottosezione a .{0,6}struttura organizzativa|PIAO sotto sezione 3\.1$|sezione 3\s*[-–:]\s*sottosezione 3\.1$|sezione 3$|(?:(?:sotto\s*)?sezione\s*(?:n\.\s*)?)?3(?:\s*\.\s*1(?!\d).{0,26}struttura organizzativa|\b.{0,26}organizzazione\s+(?:(?:e|del)\s+)?(?:del\s+)?capitale))",
    re.IGNORECASE,
)


def section(t):
    pages = t.split("\f")
    if not pages[-1].strip():
        pages.pop()
    result = {
        "pages": len(pages),
        "chars": len(t.strip()),
        "status": "testo_scarso" if len(t.strip()) < 500 else "da_verificare",
        "start": "",
        "end": "",
        "titolo": "",
        "confine": "",
        "caratteri_23": "",
        "hash_testo": "",
        "rinvio": "",
        "misure": "",
        "monitoraggio": "",
    }
    starts = []
    ends = []
    offset = 0
    for i, page in enumerate(pages, 1):
        for line in page.splitlines(keepends=True):
            s = " ".join(line.split())
            if not (re.search(r"\.{3}|…|\s\d{1,3}$", s) or len(s) > 135):
                if START.search(s):
                    starts.append((offset, i, s))
                if END.search(s):
                    ends.append((offset, i, s))
            offset += len(line)
        offset += 1
    for pos, i, title in starts:
        if i <= 6 and len(pages) > 15 and any(j > 6 for _, j, _ in starts):
            continue
        if len(pages) > 15 and any(j == i for _, j, _ in ends):
            continue
        result.update(status="inizio_candidato", start=i, titolo=title)
        for stop, j, bound in ends:
            if stop <= pos:
                continue
            block = t[pos:stop].strip()
            normalized = " ".join(block.split())
            result.update(
                status="intervallo_candidato" if len(normalized) >= 300 else "testo_breve",
                end=j,
                confine=bound,
                caratteri_23=len(normalized),
                hash_testo=hashlib.sha256(normalized.encode()).hexdigest(),
                rinvio=bool(re.search("rinvia|rimanda|conferma", normalized, re.IGNORECASE)),
                misure="misur" in normalized.lower(),
                monitoraggio="monitoraggio" in normalized.lower(),
            )
            return result, block
        break
    return result, ""


def scan(row):
    if not str(row["id"]).isdigit():
        raise ValueError("ID non numerico")
    p = Path("pilot", row["id"] + ".pdf")
    result = dict(row, sha256="", error="")
    result.update(section("")[0])
    result["status"] = "errore"
    try:
        download(ROOT + "s3-download-piao.jsp?key=" + quote(row["key"], safe="()!'*"), p)
        result["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
        txt = p.with_suffix(".full")
        if not txt.exists():
            t = subprocess.check_output(
                ["pdftotext", "-layout", str(p), "-"], timeout=90, stderr=subprocess.DEVNULL
            ).decode()
            txt.write_text(t)
        info, block = section(txt.read_text())
        result.update(info)
        p.with_suffix(".txt").write_text(block)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        result["error"] = type(exc).__name__
    Path("pilot", row["id"] + ".result").write_text(json.dumps(result))
    return result


def run(sample):
    Path("pilot").mkdir(exist_ok=True)
    write("out/campione.csv", sample)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        results = list(pool.map(scan, sample))
    write("out/pilota.csv", results)
    print(Counter(r["status"] for r in results))


if __name__ == "__main__":
    reg = list(csv.DictReader(Path("data/processed/municipalities.csv").read_text().splitlines()))
    population(reg)
    en = defaultdict(list)
    for x in json.loads(Path("enti.json").read_bytes()):
        if x["tipologia"] == "Comuni e loro Consorzi e Associazioni":
            en[x["nome"]].append(x["codiceIpa"].lower())
    items = {}
    for i in range(1, 1 + len(list(Path("pages").iterdir()))):
        for x in json.loads(Path(f"pages/{i}").read_bytes())["items"]:
            codes = en[x["amministrazione"]]
            if len(codes) != 1 or x["piaoCode"] != "PIAO 26-28":
                continue
            if datetime.strptime(x["dataPubblicazione"], "%d/%m/%Y").year != 2026:
                continue
            code = codes[0]
            if code not in items or int(x["versione"]) > int(items[code]["versione"]):
                items[code] = x
    items = {
        c: x
        for c, x in items.items()
        if ((x.get("documentoPrincipale") or {}).get("s3Key") or "").lower().endswith(".pdf")
    }
    run(choose(reg, items))
