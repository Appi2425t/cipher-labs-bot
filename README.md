# 🤖 Cipher Labs Bot

A fully-featured Discord bot for crypto-to-INR exchange servers. Built with Python and discord.py.

---

## ✨ Features

- **Ticket System** — Automated ticket creation with categories (I2C, C2I, C2C, Support, Dispute)
- **Exchange Panels** — Interactive dropdown panels that open modals for ticket creation
- **Rate Calculator** — Live USD/INR rate fetching with configurable exchange rates
- **Deal Completion** — Staff can mark deals as done, auto-generate transcripts, DM summaries
- **Profile & Stats** — Track exchanger/client stats, deal history, and limits
- **Wallet Address Book** — Save up to 3 USDT and 3 UPI addresses per user
- **Exchanger Limit System** — Set and track deal limits for exchangers
- **HTML Transcripts** — Dark-themed Discord-style transcripts for closed tickets
- **Role-Based Permissions** — Admin, Mod, Staff, and Dealer role groups
- **Per-Server Config** — Every setting is guild-specific

---

## 📁 File Structure

```
cipher-labs-ex-bot/
├── bot.py              # Main entry point with web server
├── database.py         # PostgreSQL database with pool, health, fallback
├── utils.py            # Shared helpers & utilities
├── requirements.txt    # Python dependencies
├── railway.toml        # Railway deployment config
├── .env.example        # Environment variable template
├── README.md           # This file
├── scripts/
│   ├── backup.py       # Database backup script (pg_dump)
│   └── restore.py      # Database restore script (pg_restore)
└── cogs/
    ├── __init__.py
    ├── tickets.py      # Ticket system (open/close/claim)
    ├── panel.py        # Interactive exchange & support panels
    ├── exchange.py     # Rate calculator (.i2c, .c2i, .rate)
    ├── done.py         # Deal completion workflow
    ├── profile.py      # User profiles & limits
    ├── setup.py        # Server configuration
    ├── admin.py        # Admin utilities & help command
    └── wallet.py       # USDT & UPI address book
```

---

## 🛠️ Tech Stack

| Package | Version | Purpose |
|---------|---------|---------|
| Python | 3.11+ | Runtime |
| discord.py | 2.3.2 | Discord API wrapper |
| asyncpg | 0.29.0 | Async PostgreSQL database with connection pooling |
| python-dotenv | 1.0.0 | Environment variable loading |
| aiohttp | 3.9.1 | HTTP client for live rates + web server for health checks |

---

## 🚀 Local Setup

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd stake-store-bot
```

### 2. Create a virtual environment (recommended)

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and add your Discord bot token and PostgreSQL connection string:

```env
DISCORD_TOKEN=your_bot_token_here
PREFIX=.
DATABASE_URL=postgresql://user:password@localhost:5432/cipherlabs
```

For local development, you can use a local PostgreSQL instance or a free service like [Neon](https://neon.tech) or [Supabase](https://supabase.com).

Edit `.env` and add your Discord bot token:

```env
DISCORD_TOKEN=your_bot_token_here
PREFIX=.
DATABASE_URL=postgresql://user:password@host:port/dbname
```

### 5. Run the bot

```bash
python bot.py
```

The bot will automatically create all database tables on first run.

---

## 🌐 Deploy to Railway

### 1. Push to GitHub

```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin <your-github-repo-url>
git push -u origin main
```

### 2. Create a Railway project

1. Go to [railway.app](https://railway.app)
2. Click **"New Project"** → **"Deploy from GitHub Repo"**
3. Select your repository
4. Railway will auto-detect the `railway.toml` config

### 3. Set environment variables on Railway

In your Railway project dashboard, go to **Variables** and add:

| Variable | Value |
|----------|-------|
| `DISCORD_TOKEN` | Your bot token from [Discord Developer Portal](https://discord.com/developers/applications) |
| `PREFIX` | `.` |

Then add a **PostgreSQL database** to your Railway project:

1. Go to your Railway project dashboard
2. Click **"+ New"** → **"Database"** → **"PostgreSQL"**
3. Railway will auto-inject a `DATABASE_URL` variable into your service

### 4. Deploy

Railway will automatically build and deploy. The bot starts with:

```
python bot.py
```

The `railway.toml` is pre-configured:

```toml
[build]
builder = "NIXPACKS"

[deploy]
startCommand = "python bot.py"
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 5
```

---

## 🗄️ Database Features

### Connection Pooling

The bot uses asyncpg connection pooling for optimal performance:

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| Min connections | `DB_POOL_MIN` | 2 | Minimum idle connections |
| Max connections | `DB_POOL_MAX` | 10 | Maximum total connections |
| Command timeout | `DB_COMMAND_TIMEOUT` | 30s | Query execution timeout |
| Idle timeout | `DB_IDLE_TIMEOUT` | 300s | Close idle connections after |

### Retry with Exponential Backoff

If PostgreSQL is unavailable at startup, the bot retries with exponential backoff:

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| Max retries | `DB_RETRIES` | 3 | Number of retry attempts |
| Backoff base | `DB_BACKOFF_BASE` | 1.0s | Initial delay |
| Backoff multiplier | `DB_BACKOFF_MULTIPLIER` | 2.0 | Delay multiplier per attempt |

### Graceful Degradation

If PostgreSQL is unavailable after all retries, the bot falls back to **in-memory storage**:
- Bot continues running and responding to commands
- Data is **NOT persisted** — lost on restart
- Health endpoints report degraded status
- Logs a warning on startup

### Health & Readiness Endpoints

The bot runs a web server with health check endpoints:

| Endpoint | Description |
|----------|-------------|
| `GET /health` | Liveness probe — always returns 200 with DB status |
| `GET /ready` | Readiness probe — returns 200 when bot + DB ready, 503 if degraded |
| `GET /` | Bot status and version |

Configure via env vars:
```
PORT=8080
WEB_HOST=0.0.0.0
```

### Schema Versioning

The bot tracks schema versions in a `schema_migrations` table:

| Setting | Env Var | Default | Description |
|---------|---------|---------|-------------|
| Auto migrate | `AUTO_MIGRATE` | true | Run migrations automatically |
| Schema version | `SCHEMA_VERSION` | 1 | Expected schema version |

---

## 💾 Backup & Restore

### Backup

```bash
python scripts/backup.py
```

Requires `pg_dump` in PATH. Creates timestamped `.dump` files in `./backups/`.

Configure retention:
```
BACKUP_DIR=./backups
BACKUP_RETENTION_DAYS=14
```

### Restore

```bash
python scripts/restore.py --confirm
```

Requires `pg_restore` in PATH. Restores from the latest backup. The `--confirm` flag is mandatory.

---

## 🔑 Discord Bot Setup

### Create the bot application

1. Go to [Discord Developer Portal](https://discord.com/developers/applications)
2. Click **"New Application"** → Name it **"Cipher Labs"**
3. Go to **Bot** tab → Click **"Add Bot"**
4. Copy the **Token** → paste into your `.env` file

### Enable required intents

In the **Bot** tab, enable:

- ✅ **Presence Intent**
- ✅ **Server Members Intent**
- ✅ **Message Content Intent**

### Generate invite link

Go to **OAuth2** → **URL Generator**:

- Scopes: `bot`
- Bot Permissions:
  - Manage Channels
  - Manage Messages
  - Read Messages/View Channels
  - Send Messages
  - Embed Links
  - Attach Files
  - Read Message History
  - Manage Roles

Use the generated URL to invite the bot to your server.

---

## ⚙️ First-Time Server Configuration

After inviting the bot, run these commands in your server:

```
.setup addrole admin @AdminRole
.setup addrole mod @ModRole
.setup addrole staff @StaffRole
.setup addrole dealer @DealerRole
.setup logs #log-channel
.setup transcript #transcript-channel
.setup vouchchannel #vouch-channel
.setup category Tickets
.setlimit @exchanger 500
```

Then create panels:

```
.panel create-exchange
.panel create-support
```

---

## 📋 Command Reference

### Exchange Commands

| Command | Description |
|---------|-------------|
| `.i2c <INR>` | Calculate INR → USD at I2C rate |
| `.c2i <USD>` | Calculate USD → INR at C2I rate |
| `.rate` | View all current exchange rates |

### Ticket Commands

| Command | Description |
|---------|-------------|
| `.close` | Close current ticket (Admin/Mod) |
| `.add @user` | Add user to ticket channel |
| `.remove @user` | Remove user from ticket channel |
| `.done` | Complete a deal (Staff only, in ticket) |

### Profile Commands

| Command | Description |
|---------|-------------|
| `.profile [@user]` | View profile & stats |
| `.mylimit` | View your exchanger limit |

### Wallet Commands

| Command | Description |
|---------|-------------|
| `.setusdt <address>` | Save USDT address slot 1 |
| `.setusdt2 <address>` | Save USDT address slot 2 |
| `.setusdt3 <address>` | Save USDT address slot 3 |
| `.usdt [@user]` | View USDT addresses |
| `.usdt2 [@user]` | View USDT slot 2 |
| `.usdt3 [@user]` | View USDT slot 3 |
| `.setupi <upi_id>` | Save UPI address slot 1 |
| `.setupi2 <upi_id>` | Save UPI address slot 2 |
| `.setupi3 <upi_id>` | Save UPI address slot 3 |
| `.upi [@user]` | View UPI addresses |
| `.upi2 [@user]` | View UPI slot 2 |
| `.upi3 [@user]` | View UPI slot 3 |
| `.wallet [@user]` | View all saved addresses |

### Setup Commands (Admin)

| Command | Description |
|---------|-------------|
| `.setup` | View current server config |
| `.setup transcript #channel` | Set transcript channel |
| `.setup logs #channel` | Set log channel |
| `.setup vouchchannel #channel` | Set vouch channel |
| `.setup category <name>` | Set ticket category |
| `.setup addrole <group> @role` | Add role to group (admin/mod/staff/dealer) |
| `.setup removerole <group> @role` | Remove role from group |
| `.setup prefix <prefix>` | Change command prefix |
| `.setrate <rate>` | Override USD/INR rate (0 = auto) |
| `.setexchangerate <type> <rate>` | Set exchange rate (i2c/c2i_below/c2i_above) |
| `.setlimit @user <USD>` | Set exchanger deal limit |

### Admin Commands

| Command | Description |
|---------|-------------|
| `.help` | Show full command list |
| `.admin tickets` | Show open ticket count by category |
| `.admin resetcounter` | Reset ticket counter to 0 |
| `.admin forceclose #channel` | Force close any ticket |

### Panel Commands (Admin)

| Command | Description |
|---------|-------------|
| `.panel create-exchange` | Create exchange panel |
| `.panel create-support` | Create support panel |
| `.panel list` | List all panels |
| `.panel delete <id>` | Delete a panel |
| `.panel send <id> #channel` | Re-send panel to channel |

---

## 🗄️ Database

The bot uses PostgreSQL accessed via `asyncpg` with connection pooling. The database connection string is provided via the `DATABASE_URL` environment variable.

On Railway, add a PostgreSQL database to your project and `DATABASE_URL` is automatically injected.

### Tables

- `guild_config` — Per-server settings (prefix, channels, roles, rates)
- `panels` — Stored panel messages for persistence
- `tickets` — Active and closed tickets
- `ticket_messages` — Message log for transcripts
- `exchanger_limits` — Deal limits per exchanger
- `deals` — Completed deal records
- `user_stats` — Aggregated stats per user per role
- `user_wallets` — USDT and UPI addresses (3 slots each)

---

## 🔄 How the Exchange Flow Works

1. **User** clicks a panel dropdown → selects exchange type → fills modal
2. **Bot** creates a private ticket channel with deal details
3. **Staff/Dealer** clicks "Claim" → limit is checked and reserved
4. Exchange happens in the ticket channel
5. **Staff** runs `.done` → fills completion modal
6. **Bot** records the deal, updates stats, frees limit, generates transcript
7. **Bot** DMs both parties with deal summary + transcript file
8. Vouch instructions are posted in the ticket

---

## 📝 Notes

- The bot uses **dot prefix only** (`.`) — no slash commands
- All views (buttons, dropdowns) are **persistent** and survive bot restarts
- Transcripts use **Discord dark-theme** HTML styling
- Rate fetching has **dual fallback**: open.er-api.com → frankfurter.app → 84.0
- Permission checks use the **role group system**, not raw Discord permissions (server admin is always a fallback)

---

## 📄 License

This project is private. All rights reserved.
