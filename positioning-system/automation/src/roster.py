"""
Finds real companies for the deal team.

Source: the Ohio State Fire Marshal's public roster of certified fire
protection companies (ORC 3737.65), offered for free download at
elicense7.com.ohio.gov. The licence lookup on the same site is behind a
CAPTCHA and is not used.

The roster covers anyone certified to touch fire equipment, and most are
electricians, plumbers and excavators. Only companies whose own name says fire
or sprinkler are taken. Branch offices belong to larger groups and are left out.
That misses fire companies with other names; the log says how many were passed
over, and any of them can be added to Deal Pipeline by hand.

The county comes from the Census geocoder, because the county code inside the
certificate number is often not where the company is now.

Rows are appended, never edited, and enter as UNVERIFIED: a certificate proves
who may do the work, not that the business is for sale or what it earns.
"""
from __future__ import annotations
import csv
import datetime as dt
import io
import re
import requests

from .sheets import DEALS

URL = "https://elicense7.com.ohio.gov/Lookup/GenerateRoster.aspx"
GEOCODER = "https://geocoding.geo.census.gov/geocoder/geographies/address"
LOCAL_ZIPS = ("410", "450", "451", "452")
FIRE = re.compile(r"\bfire\b|fireprotection|firex|sprinkler|life safety", re.I)
COUNTIES = {"OH": {"Hamilton", "Butler", "Warren", "Clermont"},
            "KY": {"Boone", "Kenton", "Campbell"}}
CERT_COUNTY = {"09": "Butler", "13": "Clermont", "31": "Hamilton", "83": "Warren"}
NEEDED = {"Name", "Address 1", "City", "State", "Zip Code", "Credential",
          "Licensee Type", "Expiration Date", "License Status"}


def download() -> list[dict]:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            pg = b.new_context(accept_downloads=True).new_page()
            pg.set_default_timeout(30000)
            pg.goto(URL, wait_until="domcontentloaded")
            # parse() rejects the file if the state ever reorders this list.
            pg.locator("input[name$='ckbRoster2']").check()
            pg.locator("input[name$='btnRosterContinue']").click()
            pg.locator("input[type=radio][value=Comma]").first.check()
            with pg.expect_download() as d:
                pg.locator("input[type=submit][value=Download]").first.click()
            with open(d.value.path(), encoding="utf-8-sig", errors="replace") as f:
                return parse(f.read())
        finally:
            b.close()


def parse(text: str) -> list[dict]:
    rows = list(csv.DictReader(io.StringIO(text)))
    if len(rows) < 500 or not NEEDED <= set(rows[0]):
        raise ValueError(f"roster looks wrong: {len(rows)} rows, columns "
                         f"{list(rows[0])[:6] if rows else 'none'}")
    if not any(r["Licensee Type"].startswith("Fire Protection Organization") for r in rows):
        raise ValueError("the download is not the fire protection company roster")
    return rows


def local(rows: list[dict]) -> tuple[list[dict], int]:
    """(fire companies near Cincinnati, other local holders passed over)."""
    near = [r for r in rows if r["Zip Code"].strip()[:3] in LOCAL_ZIPS
            and r["License Status"].strip().lower().startswith("active")
            and "Branch" not in r["Licensee Type"]]
    fire = [r for r in near if FIRE.search(r["Name"])]
    return fire, len(near) - len(fire)


def county(r: dict) -> str:
    """County name, or '' when the geocoder has no match. Raises when it is down."""
    res = requests.get(GEOCODER, timeout=20, params={
        "street": r["Address 1"], "city": r["City"], "state": r["State"],
        "zip": r["Zip Code"][:5], "benchmark": "Public_AR_Current",
        "vintage": "Current_Current", "layers": "Counties", "format": "json"})
    res.raise_for_status()
    hits = res.json()["result"]["addressMatches"]
    found = hits[0]["geographies"].get("Counties") if hits else None
    return found[0]["NAME"].replace(" County", "") if found else ""


def _iso(us_date: str) -> str:
    try:
        return dt.datetime.strptime(us_date.strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return ""


def to_row(r: dict, where: str, basis: str) -> list:
    today = dt.date.today().isoformat()
    cert = r["Credential"].strip()
    return [f"SFM-{cert}", r["Name"].strip(), r["City"].strip().title(), where,
            r["State"].strip(), "Fire protection", "", "", "", "UNKNOWN", "",
            cert, _iso(r["Expiration Date"]), "Ohio State Fire Marshal company roster",
            URL, "UNVERIFIED", today, "", "", "", "Identified",
            "Open the company's website; confirm services, independence and size.",
            f"Certified fire protection company, first issued {r.get('First Issued Date') or 'n/a'}. "
            f"County from {basis}. Services, revenue and ownership not known."]


def _key(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def collect(book, rows: list[dict] | None = None, locate=county) -> dict:
    """Appends companies not already in Deal Pipeline. The team reviews them from
    the next run, once they are really in the sheet."""
    out = {"on_roster": 0, "added": [], "passed_over": 0, "outside": 0, "gone": [], "errors": []}
    have = book.read(DEALS)
    rows = download() if rows is None else rows
    fire, out["passed_over"] = local(rows)
    certs = {str(h.get("Certificate No") or "").strip() for h in have}
    names = {_key(h.get("Name")) for h in have}
    active = {r["Credential"].strip() for r in rows
              if r["License Status"].strip().lower().startswith("active")}
    out["gone"] = [str(h["Name"]) for h in have if str(h.get("Target ID") or "").startswith("SFM-")
                   and str(h.get("Certificate No") or "").strip() not in active]

    for r in fire:
        cert, state = r["Credential"].strip(), r["State"].strip()
        if cert in certs or _key(r["Name"]) in names:
            out["on_roster"] += 1
            continue
        try:
            where, basis = locate(r), "the Census geocoder"
        except Exception as e:
            out["errors"].append(f"{r['Name'][:30]}: geocoder {type(e).__name__}")
            continue                                    # tried again tomorrow
        if not where:
            where = CERT_COUNTY.get(cert.split(".")[1], "") if state == "OH" else ""
            basis = "the certificate number" if where else "nothing yet: address not matched"
            if not where and state != "KY":
                out["outside"] += 1
                continue
        elif where not in COUNTIES.get(state, ()):
            out["outside"] += 1
            continue
        book.append(DEALS, [to_row(r, where, basis)])
        names.add(_key(r["Name"]))
        out["on_roster"] += 1
        out["added"].append(r["Name"].strip())
    return out
