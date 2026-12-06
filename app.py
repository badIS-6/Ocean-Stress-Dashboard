#!/usr/bin/env python3

from __future__ import annotations

import csv
import io
import json
import math
import posixpath
import re
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "processed"
OUTPUT_JSON = OUTPUT_DIR / "dashboard_data.json"

WDPA_FILE = "WDPA_WDOECM_Dec2026_Public_all_csv.zip"
WARMING_FILE = "oceanwarmingannualnoaa-copy.xlsx"
FISHING_FILE = "top_fishing_countries.csv"


def norm_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def as_number(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text or text.lower() in {"na", "n/a", "null", "none", "nan", "not reported", "not applicable"}:
        return None
    try:
        number = float(text)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def excel_col_index(cell_ref: str) -> int:
    letters = re.match(r"([A-Z]+)", cell_ref.upper())
    if not letters:
        return 0
    result = 0
    for char in letters.group(1):
        result = result * 26 + ord(char) - 64
    return result - 1


def read_xlsx_sheet(path: Path, wanted_sheet: str) -> list[list[Any]]:
    """Read a simple value-only worksheet from XLSX using the stdlib XML parser."""
    ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    ns_rel_doc = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    ns_rel_pkg = "{http://schemas.openxmlformats.org/package/2006/relationships}"

    with zipfile.ZipFile(path) as book:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in book.namelist():
            root = ET.fromstring(book.read("xl/sharedStrings.xml"))
            for si in root.findall(f"{ns_main}si"):
                shared_strings.append("".join(t.text or "" for t in si.iter(f"{ns_main}t")))

        wb_root = ET.fromstring(book.read("xl/workbook.xml"))
        rel_root = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        rels = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rel_root.findall(f"{ns_rel_pkg}Relationship")}
        sheet_path = None
        for sheet in wb_root.findall(f"{ns_main}sheets/{ns_main}sheet"):
            if sheet.attrib.get("name", "").strip() == wanted_sheet:
                rid = sheet.attrib.get(ns_rel_doc + "id")
                target = rels.get(rid)
                if target:
                    sheet_path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
                break
        if not sheet_path or sheet_path not in book.namelist():
            raise ValueError(f"Worksheet '{wanted_sheet}' was not found in {path.name}.")

        root = ET.fromstring(book.read(sheet_path))
        rows: list[list[Any]] = []
        for row_el in root.findall(f".//{ns_main}sheetData/{ns_main}row"):
            cells: dict[int, Any] = {}
            max_col = -1
            for cell in row_el.findall(f"{ns_main}c"):
                col = excel_col_index(cell.attrib.get("r", "A1"))
                max_col = max(max_col, col)
                cell_type = cell.attrib.get("t")
                value_el = cell.find(f"{ns_main}v")
                value: Any = value_el.text if value_el is not None else None
                if cell_type == "s" and value is not None:
                    try:
                        value = shared_strings[int(value)]
                    except (ValueError, IndexError):
                        value = ""
                elif cell_type == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iter(f"{ns_main}t"))
                elif value is not None:
                    parsed = as_number(value)
                    value = parsed if parsed is not None else value
                cells[col] = value
            if max_col >= 0:
                rows.append([cells.get(i) for i in range(max_col + 1)])

    # Drop trailing fully empty rows.
    while rows and not any(v not in (None, "") for v in rows[-1]):
        rows.pop()
    return rows


def load_warming(path: Path) -> dict[str, Any]:
    rows = read_xlsx_sheet(path, "Derived Dataset")
    if not rows:
        raise ValueError("The 'Derived Dataset' worksheet is empty.")
    headers = [str(x or "").strip() for x in rows[0]]
    index = {norm_key(h): i for i, h in enumerate(headers)}
    required = ["year", "wo", "wose", "nh", "nhse", "sh", "shse"]
    missing = [h for h in required if h not in index]
    if missing:
        raise ValueError("Missing expected columns in 'Derived Dataset': " + ", ".join(missing))

    output = []
    for row in rows[1:]:
        def val(key: str) -> float | None:
            i = index[key]
            return as_number(row[i] if i < len(row) else None)
        year = val("year")
        if year is None:
            continue
        output.append({
            "year": int(year), "wo": val("wo"), "wo_se": val("wose"),
            "nh": val("nh"), "nh_se": val("nhse"),
            "sh": val("sh"), "sh_se": val("shse"),
        })
    output.sort(key=lambda item: item["year"])
    if not output:
        raise ValueError("No annual ocean heat rows could be read from the workbook.")
    return {
        "rows": output,
        "source_sheet": "Derived Dataset",
        "unit": "ZJ",
        "baseline_year": output[0]["year"],
        "first_year": output[0]["year"],
        "last_year": output[-1]["year"],
        "latest_world_ocean_zj": output[-1]["wo"],
    }


def load_fishing(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(handle, dialect=dialect)
        rows = []
        for raw in reader:
            row = {norm_key(k): v for k, v in raw.items() if k is not None}
            code = str(row.get("country", "")).strip().upper()
            name = str(row.get("countryname", "")).strip()
            if not code or not name:
                continue
            item: dict[str, Any] = {"country_code": code, "country_name": name}
            for field in (
                "fishing_hours_2012", "fishing_hours_2016", "fishing_days_2012", "fishing_days_2016",
                "diff_12_16", "avg_tonnage", "fished_hours_2016", "fished_days_2016",
                "fished_avg_tonnage", "diff_in_out_16", "gdp"
            ):
                item[field] = as_number(row.get(norm_key(field)))
            item["direction"] = row.get("direction")
            item["balance"] = row.get("balance")
            item["list_status"] = row.get("liststatus")
            rows.append(item)
    return rows


COUNTRY_ALIASES = {
    "united states": "USA", "united states of america": "USA", "korea, rep.": "KOR",
    "republic of korea": "KOR", "south korea": "KOR", "russian federation": "RUS",
    "faroe islands": "FRO", "taiwan": "TWN", "netherlands": "NLD", "united kingdom": "GBR",
    "iran (islamic republic of)": "IRN", "viet nam": "VNM", "bolivia (plurinational state of)": "BOL",
    "venezuela (bolivarian republic of)": "VEN", "tanzania, united republic of": "TZA",
    "micronesia, fed. sts.": "FSM", "moldova, republic of": "MDA", "lao people's democratic republic": "LAO",
    "syrian arab republic": "SYR", "brunei darussalam": "BRN", "czechia": "CZE",
    "côte d'ivoire": "CIV", "ivory coast": "CIV", "viet nam": "VNM", "guinea-bissau": "GNB",
}


def get_first(row: dict[str, str], *keys: str) -> str:
    for key in keys:
        value = row.get(norm_key(key))
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def country_codes(row: dict[str, str]) -> list[str]:
    raw = get_first(row, "ISO3", "PARENT_ISO3", "COUNTRY_ISO3", "ISO_A3")
    if raw:
        codes = [x.strip().upper() for x in re.split(r"[;,|]", raw) if x.strip()]
        return [x for x in codes if re.fullmatch(r"[A-Z]{3}", x)]
    name = get_first(row, "COUNTRY", "COUNTRY_NAME", "PARENT_NAME")
    code = COUNTRY_ALIASES.get(name.casefold())
    return [code] if code else []


def is_marine_or_coastal(row: dict[str, str]) -> bool:
    realm = get_first(row, "REALM")
    if realm:
        realm_l = realm.casefold()
        return "marine" in realm_l or "coast" in realm_l
    marine = get_first(row, "MARINE")
    if marine:
        return marine.casefold() in {"1", "2", "yes", "true", "marine", "coastal"}
    return False


def load_wdpa(path: Path) -> dict[str, Any]:
    summary: dict[str, dict[str, Any]] = defaultdict(lambda: {"marine_sites": 0, "marine_area_km2": 0.0, "total_sites": 0})
    seen_sites: set[str] = set()
    total_records = 0
    marine_records = 0
    files_read: list[str] = []
    has_realm = False
    has_country_code = False
    area_field_used: str | None = None

    with zipfile.ZipFile(path) as archive:
        csv_members = [name for name in archive.namelist() if name.lower().endswith(".csv") and not name.startswith("__MACOSX/")]
        if not csv_members:
            return {"available": True, "total_records": 0, "marine_records": 0, "countries": {}, "files_read": [],
                    "warning": "The ZIP archive contains no CSV files."}
        for member in csv_members:
            files_read.append(Path(member).name)
            with archive.open(member, "r") as binary:
                text = io.TextIOWrapper(binary, encoding="utf-8-sig", errors="replace", newline="")
                sample = text.read(8192)
                text.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
                except csv.Error:
                    dialect = csv.excel
                reader = csv.DictReader(text, dialect=dialect)
                for raw in reader:
                    row = {norm_key(k): (v.strip() if isinstance(v, str) else "") for k, v in raw.items() if k is not None}
                    total_records += 1
                    has_realm = has_realm or "realm" in row or "marine" in row
                    codes = country_codes(row)
                    has_country_code = has_country_code or bool(codes)
                    site_id = get_first(row, "SITE_ID", "WDPAID", "SITEID", "WDPA_PID")
                    unique_id = (site_id or f"{member}:{total_records}") + "|" + (codes[0] if codes else "")
                    if unique_id in seen_sites:
                        continue
                    seen_sites.add(unique_id)
                    for code in codes:
                        summary[code]["total_sites"] += 1
                    if not is_marine_or_coastal(row):
                        continue
                    marine_records += 1
                    # Prefer GIS_M_AREA; use REP_M_AREA only when GIS_M_AREA is empty.
                    gis_area = as_number(get_first(row, "GIS_M_AREA"))
                    rep_area = as_number(get_first(row, "REP_M_AREA"))
                    area = gis_area if gis_area is not None else rep_area
                    field = "GIS_M_AREA" if gis_area is not None else ("REP_M_AREA" if rep_area is not None else None)
                    if field:
                        area_field_used = field if area_field_used in (None, field) else "GIS_M_AREA / REP_M_AREA"
                    for code in codes:
                        summary[code]["marine_sites"] += 1
                        if area is not None:
                            summary[code]["marine_area_km2"] += area

    # Round output for compact JSON and avoid NaN values.
    clean_summary = {
        code: {
            "marine_sites": values["marine_sites"],
            "marine_area_km2": round(values["marine_area_km2"], 3),
            "total_sites": values["total_sites"],
        }
        for code, values in summary.items()
    }
    warning = None
    if not has_country_code:
        warning = "The WDPA CSV files were read, but no ISO3 or recognizable country field was found; site totals cannot be joined to the country map."
    elif not has_realm:
        warning = "The WDPA files were read, but neither REALM nor MARINE was found; marine/coastal filtering could not be confirmed."
    return {
        "available": True,
        "total_records": total_records,
        "marine_records": marine_records,
        "countries": clean_summary,
        "files_read": files_read,
        "area_field_used": area_field_used,
        "warning": warning,
    }


def prepare_dashboard_data() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    warming_path = DATA_DIR / WARMING_FILE
    fishing_path = DATA_DIR / FISHING_FILE
    wdpa_path = DATA_DIR / WDPA_FILE

    missing_required = [name for name, path in ((WARMING_FILE, warming_path), (FISHING_FILE, fishing_path)) if not path.exists()]
    if missing_required:
        raise FileNotFoundError("Required input file(s) missing from data/: " + ", ".join(missing_required))

    warming = load_warming(warming_path)
    fishing = load_fishing(fishing_path)
    if wdpa_path.exists():
        wdpa = load_wdpa(wdpa_path)
    else:
        wdpa = {
            "available": False, "total_records": 0, "marine_records": 0, "countries": {}, "files_read": [],
            "warning": f"{WDPA_FILE} was not found in data/. Add it and restart the app to load protected-area statistics."
        }

    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "warming": warming,
        "fishing": fishing,
        "wdpa": wdpa,
        "notes": {
            "warming": "The workbook's Derived Dataset sheet contains annual WO, NH and SH ocean heat series in ZJ, constructed relative to the first year (1957). This is an ocean heat-content series, not a gridded sea-surface-temperature layer.",
            "fishing": "Country-level summary with fishing_hours_2012/2016, fished_hours_2016 and related fields. It is not a vessel-track or fishing-footprint layer.",
            "wdpa": "The screenshot shows WDPA attribute fields such as REALM, GIS_M_AREA and REP_M_AREA. This app summarizes marine/coastal records by country; it does not draw site boundaries unless a spatial dataset is separately supplied.",
        },
    }
    OUTPUT_JSON.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return data


def main() -> None:
    try:
        result = prepare_dashboard_data()
        print("Dashboard data created successfully:")
        print(f"  Output: {OUTPUT_JSON}")
        print(f"  Annual ocean heat records: {len(result['warming']['rows'])}")
        print(f"  Fishing-country records: {len(result['fishing'])}")
        print(f"  Marine/coastal WDPA records: {result['wdpa']['marine_records']}")
        if result["wdpa"].get("warning"):
            print(f"  WDPA note: {result['wdpa']['warning']}")
    except Exception as exc:
        print(f"\nCould not prepare dashboard data: {exc}")
        print("Check that the required input files are present in ./data/ and have the expected filenames.")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
