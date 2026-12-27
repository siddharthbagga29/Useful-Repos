"""Loading deals: business listings, full deal folders, and SEC EDGAR filings."""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import requests

NUM_FIELDS = [
    "revenue", "cogs", "opex", "depreciation", "interest", "taxes",
    "owner_addbacks", "capex", "change_nwc", "total_debt", "cash",
    "ar", "inventory",
]


def _num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("$", "")
    if s == "" or s.lower() in {"na", "n/a", "none", "-"}:
        return None
    mult = 1.0
    if s[-1:].lower() == "k":
        mult, s = 1e3, s[:-1]
    elif s[-1:].lower() == "m":
        mult, s = 1e6, s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "deal"


@dataclass
class Deal:
    name: str
    industry: str = ""
    location: str = ""
    description: str = ""
    asking_price: float | None = None
    employees: int | None = None
    years_in_business: int | None = None
    customers: list[dict] = field(default_factory=list)   # [{"name":..., "share": 0.18}]
    financials: list[dict] = field(default_factory=list)  # one dict per year, oldest first
    notes: str = ""
    source: str = "manual"
    listing: dict = field(default_factory=dict)
    gm_replacement_cost: float | None = None   # market-rate GM salary (IC rule 2)
    addbacks_documented: bool = False          # IC rule 9

    @property
    def slug(self) -> str:
        return slugify(self.name)

    @property
    def latest(self) -> dict:
        return self.financials[-1] if self.financials else {}

    def to_dict(self) -> dict:
        return {
            "name": self.name, "industry": self.industry, "location": self.location,
            "description": self.description, "asking_price": self.asking_price,
            "employees": self.employees, "years_in_business": self.years_in_business,
            "customers": self.customers, "financials": self.financials,
            "notes": self.notes, "source": self.source,
            "gm_replacement_cost": self.gm_replacement_cost,
            "addbacks_documented": self.addbacks_documented,
        }


# ---------------------------------------------------------------------- #
# Business listings (CSV) — what the Deal Scout screens
# ---------------------------------------------------------------------- #
LISTING_COLS = ["name", "industry", "location", "revenue", "cash_flow", "asking_price",
                "employees", "years_in_business", "description", "url"]


def load_listings(path: str | Path) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            for k in ("revenue", "cash_flow", "asking_price"):
                r[k] = _num(r.get(k))
            for k in ("employees", "years_in_business"):
                n = _num(r.get(k))
                r[k] = int(n) if n is not None else None
            if r.get("name"):
                rows.append(r)
    return rows


def deal_from_listing(row: dict) -> Deal:
    """A listing only gives one year of headline numbers. 'cash_flow' on
    listing sites is usually seller's discretionary earnings (SDE)."""
    fin = {"year": "Latest (listing)", "revenue": row.get("revenue")}
    if row.get("cash_flow") is not None:
        fin["sde_reported"] = row["cash_flow"]
    return Deal(
        name=row["name"], industry=row.get("industry", ""), location=row.get("location", ""),
        description=row.get("description", ""), asking_price=row.get("asking_price"),
        employees=row.get("employees"), years_in_business=row.get("years_in_business"),
        financials=[fin], source="listing", listing=row,
    )


# ---------------------------------------------------------------------- #
# Full deal folder: profile.json + financials.csv (+ optional customers.csv)
# ---------------------------------------------------------------------- #
def load_deal_folder(folder: str | Path) -> Deal:
    folder = Path(folder)
    profile = json.loads((folder / "profile.json").read_text(encoding="utf-8"))
    fins = []
    fp = folder / "financials.csv"
    if fp.exists():
        with open(fp, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                row = {"year": (r.get("year") or "").strip()}
                for k in NUM_FIELDS:
                    if k in r:
                        row[k] = _num(r[k])
                fins.append(row)
    fins.sort(key=lambda x: str(x["year"]))
    customers = profile.get("customers", [])
    cp = folder / "customers.csv"
    if cp.exists():
        with open(cp, newline="", encoding="utf-8-sig") as f:
            customers = [{"name": r["name"], "share": _num(r["share"])} for r in csv.DictReader(f)]
    for c in customers:
        if c.get("share") and c["share"] > 1:
            c["share"] = c["share"] / 100.0
    return Deal(
        name=profile["name"], industry=profile.get("industry", ""),
        location=profile.get("location", ""), description=profile.get("description", ""),
        asking_price=_num(profile.get("asking_price")), employees=profile.get("employees"),
        years_in_business=profile.get("years_in_business"), customers=customers,
        financials=fins, notes=profile.get("notes", ""), source=f"folder:{folder.name}",
        gm_replacement_cost=_num(profile.get("gm_replacement_cost")),
        addbacks_documented=profile.get("addbacks_documented") is True,
    )


# ---------------------------------------------------------------------- #
# SEC EDGAR (free, no key; needs a User-Agent with your name and email)
# ---------------------------------------------------------------------- #
_TAGS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "cogs": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
    "operating_income": ["OperatingIncomeLoss"],
    "depreciation": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "Depreciation"],
    "interest": ["InterestExpense", "InterestExpenseNonoperating"],
    "taxes": ["IncomeTaxExpenseBenefit"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "total_debt": ["LongTermDebt", "LongTermDebtNoncurrent", "DebtCurrent"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "ar": ["AccountsReceivableNetCurrent"],
    "inventory": ["InventoryNet"],
}


def deal_from_sec(ticker: str, user_agent: str, years: int = 5) -> Deal:
    if not user_agent or "@" not in user_agent:
        raise ValueError('SEC asks for a User-Agent with your name and email. '
                         'Set "sec_user_agent" in settings.json, e.g. "Jane Doe jane@example.com".')
    h = {"User-Agent": user_agent}
    tickers = requests.get("https://www.sec.gov/files/company_tickers.json", headers=h, timeout=30).json()
    match = next((v for v in tickers.values() if v["ticker"].upper() == ticker.upper()), None)
    if not match:
        raise ValueError(f"Ticker {ticker} not found at SEC.")
    cik = f"{int(match['cik_str']):010d}"
    facts = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                         headers=h, timeout=60).json()
    gaap = facts.get("facts", {}).get("us-gaap", {})

    by_year: dict[int, dict] = {}
    for field_name, tags in _TAGS.items():
        for tag in tags:
            units = gaap.get(tag, {}).get("units", {}).get("USD")
            if not units:
                continue
            for u in units:
                if u.get("form") != "10-K" or u.get("fp") != "FY":
                    continue
                if "frame" in u and not re.fullmatch(r"CY\d{4}I?", u["frame"]):
                    continue
                fy = int(u["end"][:4])
                by_year.setdefault(fy, {}).setdefault(field_name, float(u["val"]))
            break
    yrs = sorted(by_year)[-years:]
    fins = []
    for y in yrs:
        d = by_year[y]
        row = {"year": str(y)}
        row.update({k: d.get(k) for k in ("revenue", "cogs", "depreciation", "interest",
                                           "taxes", "capex", "total_debt", "cash", "ar", "inventory")})
        if d.get("revenue") is not None and d.get("operating_income") is not None:
            gp = d["revenue"] - (d.get("cogs") or 0)
            # opex here excludes depreciation, to match the deal-folder format
            row["opex"] = gp - d["operating_income"] - (d.get("depreciation") or 0)
        if row.get("capex") is not None:
            row["capex"] = abs(row["capex"])
        fins.append(row)
    return Deal(name=facts.get("entityName", ticker.upper()), industry="Public company",
                description=f"SEC filer {ticker.upper()} (CIK {cik}). Figures from 10-K XBRL data.",
                financials=fins, source=f"sec:{ticker.upper()}")
