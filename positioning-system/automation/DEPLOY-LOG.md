# Deploy log — MacBook, 2026-10-30

Secrets (ingest URL, ingest token, Census key) live only in the git-ignored
`automation/config.json` (mode 600). None appear in this file or any commit.

## What works — verified on this Mac

**Install.** `install.sh` builds `~/.positioning-os/venv`, installs Playwright and
Chromium, and loads both launchd jobs (`com.positioningos.daily` 07:15 daily,
`com.positioningos.weekly` Sun 17:00). Both show in `launchctl list`.

**Endpoint.** A read-only GET to the Web App returned `200 application/json`,
`ok: true`. It is a JSON endpoint, not an HTML page or a 404.

**Self-test** (`src/selftest.py`): ALL GREEN.

```
config ...................... OK
apps script endpoint ........ OK (wrote 1 row)
census api key .............. OK
census api .................. OK (NAICS 5616, 95 establishments)
playwright .................. OK
watch sources ............... OK (all 8 reachable)
```

**Real daily run** `20261030-1604`: exit 0, `wrote 35 rows, 1 escalations`.
Every row below was read back from the sheet through the endpoint:

| Tab | Rows from this run | Content |
|---|---|---|
| Agent Log | 23 | census, edgar, 8 scrape results, person candidates marked UNVERIFIED with page URL and pairing direction |
| Investment Research | 1 | NAICS 5619 Other support services: 110 establishments (Hamilton 71, Butler 19, Warren 12, Clermont 8), CBP 2022, source URL included |
| Opportunities | 2 | Form D: Bruin Fund LP (Cincinnati, OH); FXPLM MARKETS LTD (Louisville, KY). Both SEC links return 200 and their indexes contain the Form D documents |
| Escalations | 1 | MEDIUM, New fund close |
| Agent Memory | 8 | One per source; all 0 failures; content hashes stored for change detection |

## What I fixed on this Mac (already merged upstream)

1. **Installer.** Playwright 1.48 pins greenlet 3.1.1, which fails to compile on
   Python 3.14 (`member access into incomplete type '_PyInterpreterFrame'`).
   Moved the pin to `playwright==1.58.0`. Also removed the stale
   "service-account key" message from `install.sh`.
2. **EDGAR filtered on nothing.** `locationCode=OH` is silently ignored: the API
   returned all 1,301 Form Ds nationally, and the code labelled them OH/KY/IN.
   The plural `locationCodes=` actually filters (12 for OH that week). Each hit's
   `biz_locations` is now also re-checked against the state, and hits are
   deduped by accession number.
3. **Census requires a key.** Keyless calls now 302 to `missing_key.html`, and
   bad or unactivated keys go to `invalid_key.html`. Added `census_api_key`:
   `config.load()` refuses to run without it, and `selftest.py` reports the key
   on its own line.
4. **Wrong titles at REAG.** REAG prints each title above the name. The scraper
   assumed below, so every person was given the next person's title (for
   example "Scott Mashuda — CO-FOUNDER AND COO", which is Torquato's). The
   extractor now works out each page's direction and returns nothing if the
   page is ambiguous. Title words match on whole words only ("Partnerships" no
   longer counts as "partner"). Title-shaped lines such as "Managing Director"
   and "VICE PRESIDENT" are no longer treated as names. All-caps names
   (Silverstone) are accepted and kept as printed.
5. **404s counted as OK.** An HTTP status of 400 or above now fails the source
   instead of hashing the error page.
6. **Image-only team pages.** River Cities shows names only in profile-link
   URLs. On team pages, the content hash now covers the page's links as well as
   its text, so a hire or departure there still registers.
7. **Moved URLs.** Northcreek → `/meet-the-team/`. REAG → `/about-us/`. The old
   `/team/` URL returns 404. CFA → `/society-events/upcoming-events`. Goering →
   `goeringcenter.com/calendar/`. "RC Capital" renamed to River Cities Capital,
   as the site's own footer gives it.

## Still open / not verified by me

- **Daily email not confirmed from this session.** `emailDailyWorkReport` has
  to be run from the Apps Script editor, which I cannot reach. Commit `38bb8fa`
  suggests an email has already gone out, but I have not seen one.
- **Weekly job not run.** `run_weekly.py` has not been executed on this Mac.
  launchd will first run it on Sunday at 17:00.
- **Zero candidates by design** at River Cities (names only in image links) and
  Northcreek (names printed with no titles). Change detection still covers both
  through the content hash. Joshua C. Irons at REAG is skipped because his
  printed title ("Marketing & Business Development") contains no title word.
  These are misses, not guesses.
- **Mac asleep at 07:15 means the run is skipped** until the Mac wakes. See the
  README options (`pmset repeat wakeorpoweron`).
- **The self-test advances the Census NAICS rotation** by one step each time it
  runs. This is harmless, but repeated self-tests skip sectors.

No unresolved errors.

---

# Mac verification — 2026-12-27

Job: `MAC-TASK.md`. No secrets below.

**1. Pull.** Already up to date at `c6b71e9`; `src/dealteam.py` present. Untracked
`.DS_Store` files and `freefall/` left alone.

**2. Install.** Requirements satisfied. `~/.positioning-os/deals` and `memos` were
missing, and the installed plist dated from 29 October, so the current
`install.sh` had not been run. Created both folders. Tests: 19 passed at the
start, 24 after the changes below; the two Apps Script test files also pass (20 and 8).

**3. Self-test.** Config, endpoint, Census key, Census API and Playwright OK.
Watch sources 3/8 at first, 7/8 when re-run after the fixes in step 6. It still
exits with 1 failed check because of Silverstone, so it is not all green.

**4. Daily run** `20261227-1759`, run by hand once, after the fixes: exit 0, 27
rows. Read back from Agent Log: `dealteam / eight-agent review / EMPTY`, as
expected. Census OK (NAICS 5617, 1,074 establishments), Form D EMPTY, 7 sources
OK. `Book.read("Agent Log", 60)` returned exactly 60 rows, so the deployed script
honours `limit`; whether it is the very latest version was not checked.

**5. Missed days.** Two of the three did start:

| Date | What the evidence shows |
|---|---|
| 20 Dec | Ran as `20261220-0716`, write failed: could not resolve script.google.com, 21 rows lost. System log: lid closed, DarkWake at 07:16:24. |
| 21 Dec | Ran as `20261221-0726`, same DNS failure, 16 rows lost. Power log: on battery, asleep from 07:10:09, DarkWake at 07:26:32 for 2 s, then repeated sleep; the error was written at 08:26. |
| 24 Dec | Never started. Kernel panic on the evening of 23 Dec, reboot at 22:07, no login until 11:18 on the 24th. FileVault is on and this is a LaunchAgent, so it needs a login. |

The cause of the panics was not investigated.

Fixed in our plist and scripts:
- The job also starts at login and at 10:05, 13:05 and 18:05. `--scheduled` makes
  it exit if a run already succeeded today, or before 07:15. It waits up to a
  minute for DNS, then leaves the day to the next slot.
- Installed and loaded. The start at load exited 0 and wrote nothing, as intended.
  The later slots have not yet fired for real.
- Form D filings are now marked seen only after the sheet write succeeds. Before,
  a failed write lost them for good.

**6. Watch sources.** The main fault was ours. All sources shared one browser tab,
so Silverstone's certificate error interrupted REAG, which interrupted ACG, and
so on. Each source now gets its own tab.

| Source | Result |
|---|---|
| REAG | Moved to `https://reag.com/about/`; updated in both config files. OK, 3 candidates (UNVERIFIED) |
| ACG Cincinnati, CFA Society Cincinnati, UC Goering Center | URLs were right all along; unchanged. OK |
| Silverstone | Not confirmed, left as is and still retired. Self-signed certificate for an unrelated host; plain HTTP is a blank page. No official replacement found |

Correcting a URL now brings a retired source back; before, it stayed retired.

**Also found: credentials in the sheet.** Network error text quoted full request
URLs, and the notes columns stored it. Now redacted at source for the ingest token,
`/exec` URL and Census key. Existing cells were not touched (see below).

## Still open

1. **Owner:** clear the notes in Escalations row `ESC-20261225-0813-01-Agentmemory`
   (token and `/exec` URL). One Escalations row and two Agent Log rows also contain
   the Census key. If anyone else can open the sheet, replace the token and the key.
2. 30 Form D filings are marked seen but have no row in Opportunities. Failed
   writes and the 10-per-run cap can both cause this; not split out or recovered.
3. The git-ignored `config.json` still has the older Census setup: four Ohio
   counties and the broad NAICS list, where `config.example.json` has seven
   counties and the fire/pest focus codes. Left for the owner to decide.
4. The Mac still has to be awake, logged in and online at one of the slots. A
   repeating wake at 09:58 already exists, just ahead of the 10:05 slot. No
   `sudo` step is needed; a new `pmset repeat` would replace that wake.
5. The weekly job was not run or changed. It has the same exposure to sleep.

## 27 Dec 2026, evening: catch-up for both jobs, and real companies for the deal team

- `src/guard.py`: both jobs tick every half hour and at login, and act only when due.
  Adds a lock between them, sleep prevention, a 25-minute limit and four attempts a day.
- `src/roster.py`: daily intake from the Ohio State Fire Marshal roster into Deal
  Pipeline. First load: 33 companies, UNVERIFIED, no financials. Three Kentucky
  addresses could not be matched to a county and are left blank.
- `config.json` now uses the example's seven counties and fire/pest codes. The old
  file is kept outside the repo in `~/.positioning-os/`.
- This closes open items 3 and 5 above. Items 1, 2 and 4 remain; for item 4, any
  half hour from 07:15 when the Mac is awake, logged in and online is now enough.
