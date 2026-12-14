# My BTC Partner

Live Bitcoin decision desk + installable mobile app (PWA). It watches Delta Exchange India BTCUSD
24/7 on your own server, runs the Scalping / Swing checks (F26–F37), the Five Pillars, the confirmed
15‑minute direction, four/six‑factor models, validation, journal, news and events — and **never
places exchange orders**.

This is the independent version of the earlier *BTC Command Desk* built on Emergent. It needs **no
Emergent account, no paid AI API and no paid hosting**.

| What | How it is free |
|---|---|
| Server (runs 24/7, your PC can be off) | Oracle Cloud *Always Free* VM (or any Ubuntu VPS) |
| Database | MongoDB in Docker on the same server |
| HTTPS + domain | Caddy + Let's Encrypt; free address `<your-ip>.sslip.io` or your own domain |
| Email alerts | Gmail App Password (SMTP), or Resend / Brevo free tiers |
| Telegram, phone-call alerts | Telegram bot + CallMeBot (free) |
| Updates | Push to GitHub → tests + image build on GitHub (free minutes) → the server downloads and starts them within 10 minutes |
| "Desk Brief" summary | Rule-based, runs on the server — no AI service, no API bill |

---

## 1. Put it online

**Recommended: Hetzner, with no commands to type.** Follow [docs/HETZNER.md](docs/HETZNER.md). When you create the server, you paste
[`deploy/hetzner-cloud-config.yaml`](deploy/hetzner-cloud-config.yaml) and the site installs itself.

### Alternative: Oracle Cloud Always Free (about 30 minutes, one time)

### a) Create the free server
1. Sign up at **cloud.oracle.com** (Free Tier). Oracle asks for a card only to verify you; Always Free resources are not charged. Choose a home region close to you (e.g. *India West (Mumbai)* or *India South (Hyderabad)*) — it cannot be changed later.
2. **Compute → Instances → Create instance**
   - Image: **Ubuntu 24.04**
   - Shape: **VM.Standard.A1.Flex**, **1 OCPU, 4 GB RAM** (inside the free limit). If it says *Out of capacity*, try another availability domain or later; `VM.Standard.E2.1.Micro` (1 GB) also works — the installer adds swap.
   - Add your SSH key (download the generated one), then **Create**.
3. Open the website ports: instance → **Subnet → Security list → Add ingress rules**: source `0.0.0.0/0`, TCP, destination ports **80** and **443**.

> **Good to know about Oracle's free tier (2026):** the free Arm allowance is now 2 OCPU / 12 GB in total,
> free A1 capacity is sometimes sold out in busy regions, and Oracle may reclaim an Always Free VM that
> looks *idle* for 7 days (CPU, network **and** memory all under 20%). The 1 OCPU / 4 GB size above keeps
> memory use above that line because this app runs 24/7. Backups (section 4) let you rebuild on a new VM
> in minutes if anything happens. Any other Ubuntu VPS works with the same steps.

### b) Install the site
SSH in (`ssh -i your-key ubuntu@SERVER_IP`) and run:

```bash
sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/govind12368-sudo/btc-command-desk.git /opt/vantage
cd /opt/vantage && sudo bash deploy/install.sh
```

The installer asks for the web address (press Enter to use the free `xx-xx-xx-xx.sslip.io` address),
your admin email and password, then installs Docker, opens the firewall, creates `.env` with strong
secrets, starts everything, and schedules daily backups. Open the address it prints and sign in.

> Private repository? Clone with a GitHub personal access token:
> `sudo git clone https://<TOKEN>@github.com/govind12368-sudo/btc-command-desk.git /opt/vantage`

### c) Turn on two-factor login
After the first sign-in: **System Audit → Security → enable 2FA**, and change the admin password in **Account Settings**.

---

## 1b. Other hosting choices (same install command on all of them)

The installer works on **any Ubuntu 22.04/24.04 server** with a public IP. The app needs about
1 GB of memory; **2 GB is comfortable**. Open ports 80 and 443 in the provider's firewall, then run
the commands from step 1 (b).

| Option | Cost | Notes |
|---|---|---|
| **Hetzner Cloud** (Germany/Finland/USA) | about €4–6 / month for 2 vCPU · 4 GB | Best value. Server location does not matter for this app. |
| **Contabo / Hostinger VPS** | about $5–7 / month for 4–8 GB | Lots of memory for the price; slower disks. |
| **AWS Lightsail** (Mumbai available) | $12 / month for 2 GB | Simple fixed price. Firewall: instance → *Networking* → add HTTP and HTTPS. The $5 plan has only 512 MB — too small. Asia regions include half the data allowance (still far more than this app uses). |
| **AWS EC2** | new accounts: credits on the 6-month Free plan; afterwards ~$12–15 / month for t4g.small | The Free plan account closes when it ends unless you upgrade to the Paid plan. Firewall: *Security group* → allow 80 and 443. Pick an Arm (Graviton) Ubuntu image for t4g. |
| **Google Cloud e2-micro** | free forever (US regions only) | Only 1 GB memory and 1 GB free outbound data per month; the installer adds swap. Fine for one user, slow. |
| **Oracle Cloud Always Free** | free | Most memory for free; see the notes above about capacity and idle reclaim. |

Tip for every paid provider: set a monthly budget alert in the billing page.

## 2. Alerts — prepared, but OFF until you approve

All channels are built in. **Alert mode starts OFF**: when a signal passes every check, the desk
writes a *dry run* entry ("would have sent …") to the alert log instead of sending anything.

**Easiest:** Settings → Signal alerts → **Set up where alerts go** — enter your Gmail App Password and/or Telegram bot there (saved encrypted on your server). No server editing needed.

Or, on the server (any time):
1. Edit `/opt/vantage/.env` (`sudo nano /opt/vantage/.env`) and fill the channels you want:
   - **Email (Gmail, free):** turn on 2‑Step Verification → create an *App Password* → set
     `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER=you@gmail.com`, `SMTP_PASSWORD=<app password>`, `EMAIL_FROM=you@gmail.com`, `ALERT_EMAIL=where alerts go`.
   - **Telegram (free):** create a bot with *@BotFather* → `TELEGRAM_BOT_TOKEN=…` → send your bot a message → Settings → *Find my Telegram chat ID* → `TELEGRAM_CHAT_ID=…`.
   - **Phone call (free via Telegram):** send `/start` to *@CallMeBot_txtbot* → `CALLMEBOT_USER=@yourname`.
2. Apply: `cd /opt/vantage && sudo docker compose up -d`
3. In the site: **Settings → Signal alerts → Send test alert** (works while OFF).

**When you approve:** Settings → Signal alerts → type `ARM` → **Turn ON alerts**. You can switch
single channels on/off there, and turn everything OFF with one click.
Emergency stop from the server: set `ALERTS_KILL_SWITCH=true` in `.env` and run `sudo docker compose up -d`.

The 8 PM IST daily recap runs from a timer inside the server and follows the same ON/OFF switch.

---

## 3. Making changes later (no Emergent, no paid platform)

* Edit the code (GitHub website, VS Code, or Claude Code with your normal Claude plan) and push to `main`.
* GitHub Actions runs the tests on every push and then **builds the two Docker images on GitHub** and publishes them as the
  rolling release `images-latest` (the server is too small to build the frontend without swapping).
* Servers installed with the current installer **update themselves**: every 10 minutes they check GitHub and, once the tests
  have passed, download the built images and start them (`deploy/auto-update.sh` → `deploy/update.sh <file>`; log:
  `/var/log/vantage-update.log`). No build runs on the server; a local build is only the fallback an hour after a commit.
  Older servers: run `cd /opt/vantage && git pull && bash deploy/enable-auto-update.sh` once.
* Or deploy by hand: `cd /opt/vantage && sudo bash deploy/update.sh`
* Change the site name: `APP_NAME=` in `.env`, then `sudo docker compose up -d --build`.

## 4. Everyday commands (on the server)

| Task | Command |
|---|---|
| Status | `cd /opt/vantage && sudo docker compose ps` |
| Live logs | `sudo docker compose logs -f backend` |
| Restart | `sudo docker compose restart` |
| Backup now | `sudo bash deploy/backup.sh` (daily automatic at 02:30, 14 kept in `/opt/vantage-backups`) |
| Restore | `sudo bash deploy/restore.sh /opt/vantage-backups/<file>` |
| Health | `https://YOUR-ADDRESS/api/health` — add it to a free uptime monitor (e.g. UptimeRobot) to get an email if the server goes down |

Self-healing: containers restart automatically after crashes or a server reboot, and a watchdog
restarts the backend if its 2‑second calculation loop ever stalls.

---

## 5. Security built in
HTTPS only (HSTS), strict Content-Security-Policy, httpOnly + SameSite cookies, bcrypt passwords,
optional TOTP 2FA, login/IP rate limits, admin approval for new sign-ups, role-based access
(viewers never see P&L or limits), audit log of security events, database not exposed to the
internet, only ports 80/443 open, secrets only in `.env` (never in Git), automatic OS security updates.

## 6. Run on your own computer (developers)
```bash
docker run -d --name vantage-mongo -p 127.0.0.1:27017:27017 mongo:7
cd backend && pip install -r requirements-dev.txt
MONGO_URL=mongodb://localhost:27017 DB_NAME=dev JWT_SECRET=$(openssl rand -hex 32) \
ADMIN_EMAIL=admin@example.com ADMIN_PASSWORD='Choose-A-Strong-Pass1!' FRONTEND_URL=http://localhost:3000 \
uvicorn server:app --port 8001
cd ../frontend && yarn install && yarn start    # http://localhost:3000 (proxies /api to :8001)
cd ../backend && python -m pytest -q             # offline test suite
```

## Layout
- `backend/` FastAPI: `sources.py` data adapters + Delta WebSocket · `indicators.py` · `strategy.py` (F26–F37, rounding, costs, sizing) · `models_calc.py` (pillars, direction, four/six-factor, readiness) · `direction_state.py` · `journal.py` · `validation.py` (30‑day 5m history, backtest) · `engine.py` (2 s loop, swing lifecycle, auto-capture) · `recovery.py` · `planner.py` · `insights.py` (Desk Brief) · `alert_mode.py` + `alerts.py` + `messaging.py` + `daily_summary.py` (alerts) · `accounts.py` / `auth_core.py` / `security.py` · `server.py` (API).
- `frontend/` React PWA (12 pages + login/registration/recovery).
- `deploy/` installer, update, backup, restore, Caddy config. `docker-compose.yml` runs everything.
- `reference/` original Excel workbook (read-only archive shown in System Audit). `docs/PRD.md` product notes.

## Data sources
Delta India WebSocket + REST (execution market), OKX BTC-USDT-SWAP, Fed H.10 / H.15, EIA Brent,
Alternative.me Fear & Greed, Bitbo ETF flows, multi-exchange funding (OKX, Deribit, Bitget, Gate, Delta),
BLS/BEA/Fed calendars, Cointelegraph/Decrypt/Fed/BBC RSS. Optional: CoinGlass key, Delta read-only API key.

## License
MIT — © 2026 Govind Bhendegawe. Educational use; not financial advice. Verify every trade on the exchange yourself.

## Auto-trade (Plan A – 4C reverse 1:2 + 6-hour exit)

Admin page **Auto-Trade**. It reads this server's own scalp signals and trades the opposite direction on
Delta Exchange India BTCUSD, one trade at a time, with a daily loss limit and a daily profit target.

- **PAPER** (default): simulated fills from the live Delta price. No order endpoint is ever called.
- **TESTNET**: real orders on Delta's test exchange. Needs `DELTA_TESTNET_API_KEY` / `DELTA_TESTNET_API_SECRET` in `.env`.
- **LIVE**: real orders. Needs `DELTA_TRADE_API_KEY` / `DELTA_TRADE_API_SECRET` in `.env` (Trading permission only,
  server IP whitelisted on Delta), at least one completed TESTNET trade, and an admin typing `LIVE`.

After editing `.env` run `docker compose up -d` in `/opt/vantage`. Rules, sizing and limits are in
`backend/autotrade.py`; the exchange adapter is `backend/delta_broker.py`; the 12 acceptance tests are in
`backend/tests/test_autotrade.py` and run in CI on every change.

## Day type, strategy audit and BTC Scanner

- `backend/daytype.py` – range / trend / unclear from the last 12 hours of Delta 5-minute candles (five plain
  measures). It is a description, not a forecast; its 11-month test result ships in `backend/daytype_evidence.json`
  and is shown on the site. The study scripts that produced it are on the `study/follow-vs-reverse` branch.
- `backend/plan_a.py` – besides Plan A it now computes "follow the signal" and the day-type "switch" on the
  same signals with the same rules (`book()`), plus the Strategy audit (`audit()`, shown on System Audit).
- `backend/scanner.py` – BTC Scanner page (replaces Trade Planner): today and swing BUY / SELL / WAIT from
  transparent factor votes, with free data (Delta, the site's OKX/Fed pillars, Deribit options, CFTC) and a
  score card that checks every call later.
- Auto-Trade setting `direction_mode`: 0 = Plan A always, 1 = follow always, 2 = by day type (default).

## Market Intelligence (`/intel`)

Monitoring and decision support only; it places no orders.

- Phase 1 (`backend/intel.py`, `backend/ta.py`): technical engine on 7 timeframes, spot pressure, derivatives on 5 venues,
  exchange-reported liquidations, correlations and the calibrated forecast panel.
- Phase 2 (`backend/intel2.py`): US macro from FRED, US spot-ETF flows (Farside, cross-checked against Bitbo, which is also the backup), free on-chain
  data (blockchain.com, mempool.space, Coin Metrics community, DefiLlama) and sentiment (Fear & Greed, news tone).
  Paid-only metrics are listed as "Needs API key", never estimated. Phase 2 panels do not change the forecast.
- Phase 3 (`backend/intel3.py`): crash-risk and recovery scores (0-100) from 8 independent evidence groups with an
  agreement rule (above 40 needs 2 groups, above 60 needs 4, above 80 needs 5; chart signals are capped at 20 points),
  an estimated liquidation-zone model (always labelled as estimated) and a backtest that re-scores every past day with
  publication delays applied, split by time into training, validation and an untouched test period.
  Rules and weights are fixed in the code; only the top/bottom-fifth cut-offs are learned, from the training period.
- FRED key: Settings → "Market Intelligence: FRED key". The key is tested before it is stored (`db.intel_cfg`) and no route
  returns it. Without a key the macro panel falls back to FRED's public chart download.

## BTC Dashboard summary (`backend/desk.py`, `/api/desk-summary`)

The dashboard opens with a "Market read and weightage" card: BTC Scanner, Five Pillars, Market Intelligence and
News & Events each give a reading from -1 to +1, weighted 30/30/30/10 for the intraday read (scalping plan) and
25/25/40/10 for the swing read. The card shows how each read sits against the current scalp and swing signal and links
to every page. It is read-only: it never changes a signal, a check or a setting, and the total is not backtested.

Auto-Trade is held on the Day-type switch (`autotrade.DAY_TYPE_ONLY = True`, admin request 16 Nov 2026): range day -> Plan A,
trend day with the signal -> follow, anything else -> no trade. The dashboard leads with that plan's results and trade list;
the "follow" and "Plan A" books are shown for comparison only.

Support data for the Day-type switch (`backend/support.py`): five yes/no checks (clear day type, higher timeframes, market read,
order flow, no shock nearby) saved once in `db.switch_support` while a signal is fresh. Information only: neither the day-type
rule, the paper books nor Auto-Trade read it. The dashboard shows the support for a signal firing now and the results split
by support level (Strong 4-5, Medium 3, Weak 0-2); the split is marked "collecting" until 30 recorded trades.

Edge search of 16 Nov 2026 (`docs/research/edge_search_2026_11/`, results in `backend/daytype_evidence.json` under `edge_search`):
492 versions of 26 setups, selected on training data only; none reached a 50% win rate with a profit after fees.
The scripts use `lib.py` and the candle files on the `study/follow-vs-reverse` and `study-data` branches.

Delta API keys can be pasted on the Auto-Trade page ("Delta Exchange connection", `backend/broker_keys.py`): each key is
checked with Delta from the server, stored Fernet-encrypted in `db.broker_keys` (key derived from BROKER_KEYS_SECRET or
JWT_SECRET), never returned by any route, and locked while the bot trades in that mode. Keys in `.env` still take priority.
The LIVE gate is unchanged: Testnet key, one completed Testnet trade, Live key, then type LIVE.
Signal alerts (`alerts.SWITCH_ALERTS_ONLY = True`) go out only for Day-type switch trades, with the switch's own direction,
stop and target; swing signals and stand-aside (unclear) signals are logged as "not sent".
