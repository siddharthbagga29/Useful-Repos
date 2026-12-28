# AI Private Equity Firm

Eight AI agents, one investment team. Built from the idea in seb.ai's "I built my own AI private equity firm" post, using only free, open-source tools.

| # | Agent | What it does |
|---|---|---|
| 01 | Deal Scout | Screens business listings: industry filters → revenue screen → cash-flow margin → asking multiple → shortlist |
| 02 | Financial Analyst | Revenue, expenses, gross and EBITDA margins, SDE, free cash flow, growth |
| 03 | Market Research | Market demand, growth potential, industry trends (free web search) |
| 04 | Competitor Analysis | Competitors, fragmentation, roll-up activity (free web search) |
| 05 | Valuation | Earnings multiples + comparable listings + cash-flow model (DCF) → the range this firm would pay vs. asking price |
| 06 | Due Diligence | Debt, customer concentration, financial inconsistencies, cash conversion, add-backs |
| 07 | Risk Review | Key person, lease, legal, supplier, staffing, regulation, size |
| 08 | Investment Director | Combines every report into a scored memo with a recommendation, then waits for a human decision |

**How it decides:** every number (margins, multiples, valuation, red flags, scores) is calculated in plain Python, so it's the same every run and can't be made up. The AI model only writes the narrative around those numbers. With no AI model at all, it still runs end to end in rules-only mode.

---

## How it runs inside Positioning OS

`automation/src/dealteam.py` runs this team every morning on the laptop. You do not have to start anything.

| Put a deal here | What the team can do with it |
|---|---|
| `Deal Pipeline` tab (Target ID, Name, County, Service Lines, Source URL) | IC screen and research. No score: there are no financials |
| `~/.positioning-os/listings.csv` | Buy-box screen, then a review of whatever fits |
| `~/.positioning-os/deals/<Target ID>/` with `profile.json` and `financials.csv` | The full review |

`Deal Pipeline` is filled every day by `automation/src/roster.py` from the Ohio State Fire Marshal's public roster of certified companies.

Each deal is reviewed when it is new or changed, at most five a run. Results go to the `Deal Team` tab, the daily email and Sunday's report. Full memos stay on the laptop in `~/.positioning-os/memos/`. Write `PASS` in **Your Decision** and that deal is never reviewed again.

### What was changed from the original

- **Buy box** is the one in `acquisition-research/01`: fire and life safety (pest control as alternate), Cincinnati, $3.5M-$8M revenue, 6.0x ceiling. `_sources` in `settings.json` says where each number comes from.
- **It never says "send an LOI".** The best outcome is "Advance", and the memo lists which of the six LOI gates are still open.
- **IC rules beat the score.** Asking above 6.0x, undocumented add-backs above 20% of EBITDA, or unresolved AFFF/PFAS is a Pass at any score.
- **No evidence means no score.** The original gave the research agents 5.0/10 for finding nothing.
- **Priced on EBITDA after a market-rate GM**, not SDE. Put `gm_replacement_cost` in `profile.json`; without it the memo flags the gap. `addbacks_documented: true` clears the add-back rule.
- **Rules-only by default.** Turn a model on in `settings.json` and the research agents can score.

---

## Setup on a Mac (about 10 minutes, all free)

1. **Python.** Open Terminal and type `python3 --version`. If it says 3.10 or newer you're set. If not, install it from python.org.
2. **Get the folder** `ai-pe-firm` onto your Mac (it comes with the repo) and open Terminal in it:
   ```
   cd ~/positioning-os/positioning-system/ai-pe-firm
   ```
3. **Install the free packages** (in a private environment so nothing else on your Mac changes):
   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
4. **Free AI model (optional but recommended).** Install Ollama from ollama.com, open it, then:
   ```
   ollama pull llama3.1:8b
   ```
   It runs on your Mac, costs nothing, and your deal data never leaves your computer. On an older Mac, use a smaller model like `llama3.2:3b` and change `"model"` in `settings.json`.
5. **Start the dashboard:**
   ```
   streamlit run app.py
   ```
   It opens at http://localhost:8501.

Next time, just: `cd` into the folder → `source .venv/bin/activate` → `streamlit run app.py`.

### Free cloud model instead of Ollama
If your Mac is slow, use a free-tier API that speaks the OpenAI format:
- **Groq:** make a free key at console.groq.com, then in Terminal `export GROQ_API_KEY=your_key`. In `settings.json` set `"provider": "openai_compatible"`, `"base_url": "https://api.groq.com/openai/v1"`, `"model": "llama-3.3-70b-versatile"`, `"api_key_env": "GROQ_API_KEY"`.
- **Google Gemini:** free key at aistudio.google.com, `"base_url": "https://generativelanguage.googleapis.com/v1beta/openai"`, `"model": "gemini-2.5-flash"`, `"api_key_env": "GEMINI_API_KEY"`.

Free tiers have rate limits; a full run makes 8 model calls.

---

## Using it

### Dashboard (`streamlit run app.py`)
- **① Find deals:** upload a listings CSV (or use the sample), see every business scored, pick from the shortlist, run all 8 agents.
- **② Evaluate a company:** sample deal, upload `profile.json` + `financials.csv`, type numbers into a grid, or load a public company from SEC filings.
- **③ Memos & decisions:** read past memos and record your decision (approve, more info, pass). Decisions are logged to `output/decisions.csv`.
- **Sidebar:** pick the AI model and set your buy box (industries, revenue band, minimum margin, max asking multiple).

### Command line
```
python3 run.py screen sample_data/listings.csv              # Deal Scout shortlist
python3 run.py screen sample_data/listings.csv --evaluate   # + full team on each pick
python3 run.py deal sample_data/deals/riverbend-hvac        # one company
python3 run.py ticker COST                                  # public company via SEC
```
Add `--no-ai` for rules-only mode. Memos land in `output/<company>/memo.html` (open in a browser, File → Print → Save as PDF), plus `memo.md` and `report.json`.

---

## Your own deals

**Listings CSV** (for the Deal Scout), one row per business:
`name, industry, location, revenue, cash_flow, asking_price, employees, years_in_business, description, url`
"cash_flow" is what listing sites show as cash flow or SDE. Copy listings from any business-for-sale site into these columns.

**Deal folder** (for a full review), like `sample_data/deals/riverbend-hvac`:
- `profile.json`: name, industry, location, description, asking_price, employees, years_in_business, notes, customers (name + share of revenue, 0 to 1)
- `financials.csv`: one row per year with `year, revenue, cogs, opex, depreciation, interest, taxes, owner_addbacks, capex, change_nwc, total_debt, cash, ar, inventory` (opex excludes depreciation; leave blanks for what you don't have)

**Public companies:** put your name and email in `"sec_user_agent"` in `settings.json` (SEC asks every tool to identify itself), then use `ticker`.

## Tuning the firm (`settings.json`)
- `screen`: target industries, revenue band, minimum cash-flow margin, max asking multiple, shortlist size
- `valuation.industry_multiples`: EBITDA multiple range per industry (SDE uses the range minus `sde_multiple_discount`); empty here, so everything uses `default_multiple_range`
- `valuation.discount_rate`, `terminal_growth`, `projection_years`: the cash-flow model
- `risk`: leverage limit, customer-concentration limits, years of financials required
- `prompts/`: the eight agent prompts. Edit them to change each agent's voice and focus. `00_shared_rules.md` is added to all of them.

## Project layout
```
app.py              dashboard
run.py              command line
settings.json       the firm's buy box and assumptions
prompts/            the 8 agent prompts
pe_firm/
  agents/           one file per agent (+ base.py)
  finance.py        all the math
  data.py           listings, deal folders, SEC EDGAR
  llm.py            Ollama / free-tier API / rules-only
  report.py         memo (HTML, Markdown, JSON)
  pipeline.py       runs the team in order
sample_data/        made-up listings and two deal folders
output/             memos and your decision log
```

*Educational research tool. Not investment advice. Every figure should be verified against source documents before any offer.*
