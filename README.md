# Stock valuation system

Values the stocks **you** choose with a discounted cash flow (DCF) model, and keeps those values up to date with Claude Code. No stock picks are included: the only company in here, Demo Widgets, is made up.

What you get per stock:
- an Excel model with live formulas and a Bear, Base and Bull value per share;
- a comparison with similar companies, and optionally a cross-check with other valuation methods;
- a price alert level, based on a rule you choose;
- a daily check on weekdays for price moves, new results and news, which refreshes the model when needed;
- a dashboard web page on your own computer.

This is a calculation tool, not investment advice. The values are only as good as the assumptions you put in.

## What you need

- Linux or macOS. On Windows, use WSL (Ubuntu).
- Python 3.12 or newer, and git
- LibreOffice, which calculates the Excel files (`sudo apt install libreoffice-calc`, or `brew install --cask libreoffice`)
- [Claude Code](https://claude.com/claude-code), signed in with your own account

Optional:
- the `financial-analysis` plugin, for the automatic second opinions. In Claude Code:
  `/plugin marketplace add anthropics/financial-services-plugins`, then `/plugin install financial-analysis@claude-for-financial-services`
  Without the plugin, add `"second_opinion_skip": true` to each stock in `valuation_job/watchlist.json` (or ask Claude to do it). Otherwise the daily job still tries a second opinion for every new stock.
- the Gmail connector in your claude.ai settings, for summary emails and price alerts

## Install

```bash
git clone https://github.com/andrew-dzak/stock-valuation-system.git
cd stock-valuation-system
./setup.sh you@example.com
```

Your email address is used for the summary emails and is sent to sec.gov, which requires a contact address for automated downloads. It is stored only in your own `watchlist.json`.

Check that everything works (about a minute):

```bash
source .venv/bin/activate
cd valuation_job
python3 -m pytest -q tests
cd builders && python3 run_all.py DEMO      # builds models/demo/DEMO_DCF_Model_<date>.xlsx
```

## Add your first stock

Start `claude` in the `stock-valuation-system` folder and say, for example:

> Add Coca-Cola (KO) to my watchlist

Claude reads `CLAUDE.md`, looks up the figures with their sources, builds the model, shows you the assumptions and adds the stock after you agree. Look at the assumptions critically; that is where the value comes from.

Before the first real model, let Claude set the current 10-year Treasury yield in `valuation_job/builders/market_inputs.py`. The starting value is a placeholder.

## Daily use

```bash
cd valuation_job
DRY_RUN=1 ./run_job.sh       # try it: sends no email, moves no alerts
./run_job.sh                 # the real run
python3 dashboard/build_page.py    # rebuild the dashboard, then open dashboard/stock_alerts.html
```

The job calls `claude` without asking you anything, and lets it run commands and edit files in this folder. Read `valuation_job/JOB.md` first if you want to know exactly what it is told to do. It uses your Claude plan; most days are cheap, because Python does the routine work and the larger model only starts for real news. A new watchlist starts with a full refresh of every stock, and so does the first Monday of each month.

To run it every weekday:
- Linux: `./install_timer.sh 07:30`
- macOS: `crontab -e` and add `30 7 * * 1-5 /full/path/to/stock-valuation-system/valuation_job/run_job.sh`

## Settings

| File in `valuation_job/` | What it holds |
|---|---|
| `watchlist.json` | Your stocks, their values and alert rules. `regime.trigger_multiplier` lowers all alerts at once (0.90 = 10% lower) |
| `config.env` | Switches: email (off at first), automatic alert moves (off), Google Drive upload (off) |
| `builders/market_inputs.py` | Treasury yield and equity risk premium, used by every model |
| `builders/cfg_<ticker>.py` | All inputs and assumptions for one stock |
| `builders/etf_configs.py` | Optional ETF models |
| `cycle_inputs.json` | Optional: chip stocks that get a warning when Base assumes boom-time margins |

Price alerts by email are separate cloud routines, one per stock. See `valuation_job/ALERTS.md`, or ask Claude to create one.

## Optional: the dashboard on your phone (claude.ai + Google Drive)

The normal dashboard is a page on your own computer. You can also have a private copy on claude.ai. After each run the job uploads the new figures to a folder in your Google Drive, and the page loads the newest file when you open it.

1. Connect **Google Drive** in your claude.ai settings, under Connectors.
2. Start `claude` in this folder and ask: *Create a folder "Stock alerts dashboard data" in my Google Drive and give me its id.* You can also make the folder yourself; the id is the last part of its web address.
3. Put the id in `valuation_job/config.env`:
   ```
   DRIVE_FOLDER_ID=<the folder id>
   ```
4. Rebuild the dashboard with that setting loaded, and upload the first file:
   ```bash
   source .venv/bin/activate
   cd valuation_job
   set -a; . ./config.env; set +a
   python3 dashboard/build_page.py
   ./upload_dashboard.sh          # should end with: UPLOADED ...
   ```
5. Publish the page once. In the same `claude` session, ask:
   > Publish `valuation_job/dashboard/out/stock_alerts_artifact.html` as a private artifact. It needs the Google Drive connector, read-only, with the tools `search_files` and `download_file_content`.
6. Open the link. If the page asks for it, allow it to read Google Drive. The line above the figures should mention Google Drive.

From then on the daily job uploads by itself; the page does not have to be published again unless its layout changes.

- The page and the uploaded files contain your watchlist. Keep both private.
- Every run adds one small file, and nothing is deleted. Clear out old files in the Drive folder now and then, but keep the newest.
- To stop the uploads, empty `DRIVE_FOLDER_ID` in `config.env`.

## Updating

```bash
git pull && ./setup.sh
```

Your own files (everything in the table above, plus models, logs and forecasts) are not part of the repository, so an update never changes them. That also means **git does not back them up**. Copy the folder somewhere safe now and then.

## If something goes wrong

| Problem | What to do |
|---|---|
| `soffice not found` | Install LibreOffice |
| `No module named market_inputs` | Run `./setup.sh` |
| `watchlist.json is missing or empty` | Add a stock first |
| The claude.ai dashboard shows old figures | Read the status line on the page, then look for `UPLOAD FAILED` or `NO_DRIVE` in the newest `valuation_job/logs/daily_*.log` |
| Yahoo errors | Yahoo's free data is unofficial and sometimes refuses. Try again later |
| No email arrives | Set `SEND_EMAIL=1`, connect Gmail in claude.ai, and look in `valuation_job/outbox/` and `logs/` |

More detail on the calculations and the config fields: `valuation_job/README.md`.

## License

MIT, see `LICENSE`. The Excel recalculation script in `valuation_job/builders/recalc/` comes from Anthropic's xlsx skill and keeps its own Apache 2.0 license (`LICENSE.txt` in that folder).
