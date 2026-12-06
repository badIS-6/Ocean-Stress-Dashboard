import csv, io, json, math, posixpath, re, zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
DATA, OUT = ROOT / "data", ROOT / "processed" / "dashboard_data.json"
WDPA, HEAT, FISH = "WDPA_WDOECM_Dec2026_Public_all_csv.zip", "oceanwarmingannualnoaa-copy.xlsx", "top_fishing_countries.csv"
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def key(v):
    return re.sub(r"[^a-z0-9]+", "", str(v or "").strip().lower())

def number(v):
    try:
        s = str(v).strip().replace(",", "")
        n = float(s)
        return n if s and math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def xlsx_rows(path, sheet_name="Derived Dataset"):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        strings = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            strings = ["".join(t.text or "" for t in si.iter(MAIN + "t")) for si in root.findall(MAIN + "si")]
        book = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rel_ns = "{http://schemas.openxmlformats.org/package/2006/relationships}"
        relmap = {r.get("Id"): r.get("Target") for r in rels.findall(rel_ns + "Relationship")}
        doc_rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        target = next((relmap[s.get(doc_rel)] for s in book.findall(f"{MAIN}sheets/{MAIN}sheet") if s.get("name") == sheet_name), None)
        if not target:
            raise ValueError(f"Worksheet '{sheet_name}' not found")
        sheet = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
        root = ET.fromstring(z.read(sheet)); rows = []
        for row in root.findall(f".//{MAIN}sheetData/{MAIN}row"):
            cells = {}
            for c in row.findall(MAIN + "c"):
                m = re.match(r"([A-Z]+)", c.get("r", "A1")); col = 0
                for ch in m.group(1): col = col * 26 + ord(ch) - 64
                col -= 1; v = c.find(MAIN + "v"); value = v.text if v is not None else None
                if c.get("t") == "s" and value is not None: value = strings[int(value)]
                elif c.get("t") == "inlineStr": value = "".join(t.text or "" for t in c.iter(MAIN + "t"))
                elif value is not None: value = number(value) if number(value) is not None else value
                cells[col] = value
            if cells: rows.append([cells.get(i) for i in range(max(cells) + 1)])
    while rows and not any(x not in (None, "") for x in rows[-1]): rows.pop()
    return rows


def load_heat(path):
    rows = xlsx_rows(path)
    if not rows: raise ValueError("Derived Dataset worksheet is empty")
    ix = {key(v): i for i, v in enumerate(rows[0])}
    fields = ("year", "wo", "wose", "nh", "nhse", "sh", "shse")
    missing = [f for f in fields if f not in ix]
    if missing: raise ValueError("Missing workbook columns: " + ", ".join(missing))
    result = []
    for row in rows[1:]:
        get = lambda f: number(row[ix[f]] if ix[f] < len(row) else None)
        year = get("year")
        if year is not None:
            result.append(dict(year=int(year), wo=get("wo"), wo_se=get("wose"), nh=get("nh"), nh_se=get("nhse"), sh=get("sh"), sh_se=get("shse")))
    result.sort(key=lambda r: r["year"])
    if not result: raise ValueError("No annual ocean heat records found")
    return {"rows": result, "source_sheet": "Derived Dataset", "unit": "ZJ", "baseline_year": result[0]["year"], "first_year": result[0]["year"], "last_year": result[-1]["year"], "latest_world_ocean_zj": result[-1]["wo"]}


def load_fishing(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096); f.seek(0)
        try: dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error: dialect = csv.excel
        result = []
        for raw in csv.DictReader(f, dialect=dialect):
            r = {key(k): v for k, v in raw.items() if k}
            code, name = str(r.get("country", "")).strip().upper(), str(r.get("countryname", "")).strip()
            if not code or not name: continue
            item = {"country_code": code, "country_name": name}
            for field in ("fishing_hours_2012", "fishing_hours_2016", "fishing_days_2012", "fishing_days_2016", "diff_12_16", "avg_tonnage", "fished_hours_2016", "fished_days_2016", "fished_avg_tonnage", "diff_in_out_16", "gdp"):
                item[field] = number(r.get(key(field)))
            item.update(direction=r.get("direction"), balance=r.get("balance"), list_status=r.get("liststatus"))
            result.append(item)
    return result


ALIASES = {"united states": "USA", "united states of america": "USA", "korea, rep.": "KOR", "republic of korea": "KOR", "south korea": "KOR", "russian federation": "RUS", "faroe islands": "FRO", "taiwan": "TWN", "netherlands": "NLD", "united kingdom": "GBR", "iran (islamic republic of)": "IRN", "viet nam": "VNM", "bolivia (plurinational state of)": "BOL", "venezuela (bolivarian republic of)": "VEN", "tanzania, united republic of": "TZA", "micronesia, fed. sts.": "FSM", "moldova, republic of": "MDA", "lao people's democratic republic": "LAO", "syrian arab republic": "SYR", "brunei darussalam": "BRN", "czechia": "CZE", "côte d'ivoire": "CIV", "ivory coast": "CIV", "guinea-bissau": "GNB"}


def wdpa_value(row, *names):
    return next((str(row.get(key(n), "")).strip() for n in names if str(row.get(key(n), "")).strip()), "")


def load_wdpa(path):
    totals = defaultdict(lambda: {"marine_sites": 0, "marine_area_km2": 0.0, "total_sites": 0})
    seen, files, total, marine = set(), [], 0, 0
    has_realm = has_codes = False; area_source = None
    with zipfile.ZipFile(path) as z:
        members = [n for n in z.namelist() if n.lower().endswith(".csv") and not n.startswith("__MACOSX/")]
        if not members: return {"available": True, "total_records": 0, "marine_records": 0, "countries": {}, "files_read": [], "warning": "The ZIP archive contains no CSV files."}
        for member in members:
            files.append(Path(member).name)
            with z.open(member) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="") as f:
                sample = f.read(8192); f.seek(0)
                try: dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
                except csv.Error: dialect = csv.excel
                for source in csv.DictReader(f, dialect=dialect):
                    row = {key(k): (v.strip() if isinstance(v, str) else "") for k, v in source.items() if k}
                    total += 1; has_realm |= "realm" in row or "marine" in row
                    raw_codes = wdpa_value(row, "ISO3", "PARENT_ISO3", "COUNTRY_ISO3", "ISO_A3")
                    codes = [c.upper() for c in re.split(r"[;,|]", raw_codes) if re.fullmatch(r"[A-Za-z]{3}", c.strip())]
                    if not codes:
                        name = wdpa_value(row, "COUNTRY", "COUNTRY_NAME", "PARENT_NAME").casefold()
                        if name in ALIASES: codes = [ALIASES[name]]
                    has_codes |= bool(codes)
                    site = wdpa_value(row, "SITE_ID", "WDPAID", "SITEID", "WDPA_PID")
                    uid = (site or f"{member}:{total}") + "|" + (codes[0] if codes else "")
                    if uid in seen: continue
                    seen.add(uid)
                    for c in codes: totals[c]["total_sites"] += 1
                    realm = wdpa_value(row, "REALM").casefold()
                    marine_flag = wdpa_value(row, "MARINE").casefold()
                    if not (("marine" in realm or "coast" in realm) if realm else marine_flag in {"1", "2", "yes", "true", "marine", "coastal"}): continue
                    marine += 1
                    gis, rep = number(wdpa_value(row, "GIS_M_AREA")), number(wdpa_value(row, "REP_M_AREA"))
                    area = gis if gis is not None else rep
                    source_name = "GIS_M_AREA" if gis is not None else "REP_M_AREA" if rep is not None else None
                    if source_name: area_source = source_name if area_source in (None, source_name) else "GIS_M_AREA / REP_M_AREA"
                    for c in codes:
                        totals[c]["marine_sites"] += 1
                        if area is not None: totals[c]["marine_area_km2"] += area
    warning = None
