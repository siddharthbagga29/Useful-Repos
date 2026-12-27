# Mac task: verify and fix the laptop side

For Claude Code running on the MacBook in `~/positioning-os`. The owner says the
pull, the install and the Apps Script redeploy are done. Verify that; do not
assume it.

**Rules**
- Never print, commit or paste the ingest token, Census key or `/exec` URL. Lengths only.
- Do not discard local changes. If a pull conflicts, stop and report.
- Scraped people stay UNVERIFIED. Do not invent deals or put sample data in the live sheet.
- No sudo. Do not touch other launchd jobs or folders.

**Steps**
1. `git status`, then `git pull --ff-only`. Confirm `positioning-system/automation/src/dealteam.py` exists.
2. With `~/.positioning-os/venv/bin/python`: `-m pip install -r positioning-system/automation/requirements.txt`,
   then `-m unittest discover -s positioning-system/automation/tests`.
   Create `~/.positioning-os/deals` and `~/.positioning-os/memos` if missing.
3. Run `positioning-system/automation/src/selftest.py`. If Chromium is missing, install it with the
   venv's `python -m playwright install chromium`.
4. Run `positioning-system/automation/src/run_daily.py` **once**. It writes to the live sheet; that is intended.
   Read the Agent Log tail with `Book.read("Agent Log", 60)` and confirm this run has a `dealteam` row.
   `EMPTY` is expected: Deal Pipeline has no deals.
5. The daily job (`com.positioningos.daily`, 07:15) did not run on 20, 21 and 24 December 2026. Find out why
   from `launchctl print`, the installed plist, `~/.positioning-os/logs/daily.*`, and `pmset -g log` around
   07:15 on those dates. State a cause only if the evidence shows it. Fix it if the fix is confined to our own
   plist or scripts. If it needs a system setting or sudo, write down the exact step for the owner instead.
6. Five watch sources are retired: Silverstone, REAG, ACG Cincinnati, CFA Society Cincinnati, UC Goering Center.
   Open each. If the page moved, update `config.json` and `config.example.json` with a URL you loaded
   successfully. Leave the ones you cannot confirm.

**Finish**
Append a dated section to `DEPLOY-LOG.md`: for each step, what ran, the actual result, what changed, what is
still open. No secrets or personal details. Commit that file and any repo files you deliberately fixed, and
push to the same branch without force.
