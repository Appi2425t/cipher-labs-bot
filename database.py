import asyncpg
import asyncio
import json
import os
import time


# --- In-Memory Fallback Storage ---

class MemoryStorage:
    """Minimal in-memory fallback when PostgreSQL is unavailable."""

    def __init__(self):
        self._data = {}
        self._counter = 0

    async def fetchval(self, query, *args):
        return None

    async def fetchrow(self, query, *args):
        return None

    async def fetch(self, query, *args):
        return []

    async def execute(self, query, *args):
        return "OK"


# --- Main Database Class ---

class Database:
    def __init__(self, database_url: str = None):
        self.database_url = database_url or os.getenv("DATABASE_URL")
        self.pool = None
        self.is_connected = False
        self._degraded = False
        self._fallback = None
        self.last_failure = None
        self._web_runner = None

        # Pool settings from env
        self._pool_min = int(os.getenv("DB_POOL_MIN", "2"))
        self._pool_max = int(os.getenv("DB_POOL_MAX", "10"))
        self._command_timeout = int(os.getenv("DB_COMMAND_TIMEOUT", "30"))
        self._idle_timeout = int(os.getenv("DB_IDLE_TIMEOUT", "300"))

        # Retry settings
        self._retries = int(os.getenv("DB_RETRIES", "3"))
        self._backoff_base = float(os.getenv("DB_BACKOFF_BASE", "1.0"))
        self._backoff_multiplier = float(os.getenv("DB_BACKOFF_MULTIPLIER", "2.0"))

        # Migration settings
        self._expected_version = int(os.getenv("SCHEMA_VERSION", "1"))
        self._auto_migrate = os.getenv("AUTO_MIGRATE", "true").lower() == "true"

    @property
    def _conn(self):
        """Return the active connection handle (pool or fallback)."""
        return self.pool if self.pool else self._fallback

    async def init(self):
        await self._connect_with_retry()
        if self._degraded:
            print("[DB] Running in degraded mode (in-memory storage)")
            return

        await self._create_tables()
        await self._ensure_migration_table()
        await self._verify_schema_version()
        await self._run_migrations()

    async def _connect_with_retry(self):
        if not self.database_url:
            print("[DB] No DATABASE_URL set — running in degraded mode (in-memory storage)")
            self._fallback = MemoryStorage()
            self._degraded = True
            return

        for attempt in range(self._retries + 1):
            try:
                self.pool = await asyncpg.create_pool(
                    self.database_url,
                    min_size=self._pool_min,
                    max_size=self._pool_max,
                    command_timeout=self._command_timeout,
                    max_inactive_connection_lifetime=self._idle_timeout,
                )
                await self.pool.fetchval("SELECT 1")
                self.is_connected = True
                self._degraded = False
                self.last_failure = None
                print(f"[DB] Connected to PostgreSQL (pool: {self._pool_min}-{self._pool_max} connections)")
                return
            except Exception as e:
                self.last_failure = str(e)
                if attempt < self._retries:
                    delay = self._backoff_base * (self._backoff_multiplier ** attempt)
                    print(f"[DB] Connection attempt {attempt + 1} failed: {e}. Retrying in {delay:.1f}s...")
                    await asyncio.sleep(delay)
                else:
                    print(f"[DB] All {self._retries + 1} connection attempts failed: {e}")
                    print("[DB] Falling back to in-memory storage (data will NOT persist)")
                    self.pool = None
                    self._fallback = MemoryStorage()
                    self._degraded = True

    # --- Health Check ---

    async def health_check(self) -> dict:
        if self._degraded:
            return {"connected": False, "degraded": True, "type": "memory", "last_failure": self.last_failure}
        try:
            await self.pool.fetchval("SELECT 1")
            return {"connected": True, "degraded": False, "type": "postgresql"}
        except Exception as e:
            return {"connected": False, "degraded": True, "type": "none", "last_failure": str(e)}

    def get_status(self) -> dict:
        return {
            "connected": self.is_connected,
            "degraded": self._degraded,
            "type": "memory" if self._degraded else ("postgresql" if self.is_connected else "none"),
            "pool_min": self._pool_min,
            "pool_max": self._pool_max,
        }

    # --- Graceful Shutdown ---

    async def close(self):
        if self.pool:
            await self.pool.close()
            self.is_connected = False

    # --- Schema Versioning ---

    async def _ensure_migration_table(self):
        async with self.pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    label VARCHAR(255),
                    applied_at TIMESTAMP DEFAULT NOW()
                )
            """)

    async def _verify_schema_version(self):
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT version, label FROM schema_migrations ORDER BY version DESC LIMIT 1"
            )
            if row is None:
                if self._auto_migrate:
                    await self._bootstrap_schema_version(conn)
                else:
                    print(f"[DB] No schema version found. Run migrations manually or set AUTO_MIGRATE=true")
                return

            current = row['version']
            if current < self._expected_version:
                if self._auto_migrate:
                    print(f"[DB] Schema version {current} < expected {self._expected_version}. Running migrations...")
                else:
                    print(f"[DB] Schema version mismatch: {current} != {self._expected_version}. Set AUTO_MIGRATE=true or run migrations.")
            elif current == self._expected_version:
                print(f"[DB] Schema version OK: {current} ({row['label']})")
            else:
                print(f"[DB] Schema version {current} is ahead of expected {self._expected_version}")

    async def _bootstrap_schema_version(self, conn):
        label = f"baseline-v{self._expected_version}"
        await conn.execute(
            "INSERT INTO schema_migrations (version, label) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            self._expected_version, label
        )
        print(f"[DB] Bootstrapped schema version {self._expected_version} ({label})")

    async def record_migration(self, version: int, label: str):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO schema_migrations (version, label) VALUES ($1, $2) ON CONFLICT (version) DO UPDATE SET label = $2, applied_at = NOW()",
                version, label
            )

    # --- Table Creation ---

    async def _create_tables(self):
        async with self.pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS guild_config (
                    guild_id BIGINT PRIMARY KEY,
                    prefix TEXT DEFAULT '.',
                    log_channel BIGINT,
                    transcript_channel BIGINT,
                    ticket_category BIGINT,
                    ticket_category_upi BIGINT,
                    ticket_category_cash BIGINT,
                    ticket_category_c2i BIGINT,
                    ticket_category_support BIGINT,
                    admin_roles TEXT DEFAULT '[]',
                    mod_roles TEXT DEFAULT '[]',
                    staff_roles TEXT DEFAULT '[]',
                    dealer_roles TEXT DEFAULT '[]',
                    ticket_counter INTEGER DEFAULT 0,
                    vouch_channel BIGINT,
                    rate_override DOUBLE PRECISION,
                    rate_i2c DOUBLE PRECISION DEFAULT 101,
                    rate_c2i_below DOUBLE PRECISION DEFAULT 97.5,
                    rate_c2i_above DOUBLE PRECISION DEFAULT 98.5,
                    rate_c2c DOUBLE PRECISION DEFAULT 100
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS panels (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    message_id BIGINT NOT NULL,
                    title TEXT,
                    description TEXT,
                    color INTEGER DEFAULT 3447003,
                    footer TEXT,
                    thumbnail TEXT,
                    panel_type TEXT DEFAULT 'exchange',
                    created_at TIMESTAMP DEFAULT NOW()
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS tickets (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    category TEXT,
                    status TEXT DEFAULT 'open',
                    ticket_number INTEGER,
                    claimed_by BIGINT,
                    deal_amount_usd DOUBLE PRECISION,
                    deal_amount_inr DOUBLE PRECISION,
                    opened_at TIMESTAMP DEFAULT NOW(),
                    closed_at TIMESTAMP
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS ticket_messages (
                    id SERIAL PRIMARY KEY,
                    ticket_id INTEGER NOT NULL,
                    author_id BIGINT NOT NULL,
                    author_name TEXT,
                    content TEXT,
                    timestamp TIMESTAMP DEFAULT NOW()
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS exchanger_limits (
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    limit_usd DOUBLE PRECISION DEFAULT 0,
                    used_usd DOUBLE PRECISION DEFAULT 0,
                    PRIMARY KEY (guild_id, user_id)
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS deals (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    ticket_id INTEGER NOT NULL,
                    exchanger_id BIGINT NOT NULL,
                    client_id BIGINT NOT NULL,
                    pair TEXT,
                    amount_usd DOUBLE PRECISION,
                    amount_inr DOUBLE PRECISION,
                    rate_used DOUBLE PRECISION,
                    completed_at TIMESTAMP DEFAULT NOW()
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS user_stats (
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    role TEXT NOT NULL,
                    total_deals INTEGER DEFAULT 0,
                    total_usd DOUBLE PRECISION DEFAULT 0,
                    total_inr DOUBLE PRECISION DEFAULT 0,
                    PRIMARY KEY (guild_id, user_id, role)
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS user_wallets (
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    usdt1 TEXT,
                    usdt2 TEXT,
                    usdt3 TEXT,
                    upi1 TEXT,
                    upi2 TEXT,
                    upi3 TEXT,
                    binance_id TEXT,
                    cwallet_id TEXT,
                    PRIMARY KEY (guild_id, user_id)
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS exchanger_details (
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    real_name TEXT,
                    address TEXT,
                    aadhar_front_url TEXT,
                    aadhar_back_url TEXT,
                    pan_front_url TEXT,
                    pan_back_url TEXT,
                    verified_by BIGINT,
                    verified_at TIMESTAMP DEFAULT NOW(),
                    PRIMARY KEY (guild_id, user_id)
                )
            """)

    # --- Migrations ---

    async def _run_migrations(self):
        async with self.pool.acquire() as conn:
            columns = await conn.fetch(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'user_wallets'"
            )
            col_names = {row['column_name'] for row in columns}

            if "binance_id" not in col_names:
                await conn.execute("ALTER TABLE user_wallets ADD COLUMN binance_id TEXT")
            if "cwallet_id" not in col_names:
                await conn.execute("ALTER TABLE user_wallets ADD COLUMN cwallet_id TEXT")

            columns = await conn.fetch(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'exchanger_details'"
            )
            col_names = {row['column_name'] for row in columns}

            if "aadhar_front_url" not in col_names:
                await conn.execute("ALTER TABLE exchanger_details ADD COLUMN aadhar_front_url TEXT")
            if "aadhar_back_url" not in col_names:
                await conn.execute("ALTER TABLE exchanger_details ADD COLUMN aadhar_back_url TEXT")
            if "pan_front_url" not in col_names:
                await conn.execute("ALTER TABLE exchanger_details ADD COLUMN pan_front_url TEXT")
            if "pan_back_url" not in col_names:
                await conn.execute("ALTER TABLE exchanger_details ADD COLUMN pan_back_url TEXT")

            if "aadhar_url" in col_names:
                await conn.execute(
                    "UPDATE exchanger_details SET aadhar_front_url = aadhar_url WHERE aadhar_front_url IS NULL AND aadhar_url IS NOT NULL"
                )
            if "pan_url" in col_names:
                await conn.execute(
                    "UPDATE exchanger_details SET pan_front_url = pan_url WHERE pan_front_url IS NULL AND pan_url IS NOT NULL"
                )

            # Add per-type ticket categories
            columns = await conn.fetch(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'guild_config'"
            )
            col_names = {row['column_name'] for row in columns}

            if "ticket_category_upi" not in col_names:
                await conn.execute("ALTER TABLE guild_config ADD COLUMN ticket_category_upi BIGINT")
            if "ticket_category_cash" not in col_names:
                await conn.execute("ALTER TABLE guild_config ADD COLUMN ticket_category_cash BIGINT")
            if "ticket_category_c2i" not in col_names:
                await conn.execute("ALTER TABLE guild_config ADD COLUMN ticket_category_c2i BIGINT")
            if "ticket_category_support" not in col_names:
                await conn.execute("ALTER TABLE guild_config ADD COLUMN ticket_category_support BIGINT")

    # --- Guild Config ---
    async def get_config(self, guild_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM guild_config WHERE guild_id = $1", guild_id)
            if row:
                return dict(row)
            await conn.execute(
                "INSERT INTO guild_config (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", guild_id
            )
            row = await conn.fetchrow("SELECT * FROM guild_config WHERE guild_id = $1", guild_id)
            return dict(row)

    async def update_config(self, guild_id: int, **kwargs):
        async with self._conn.acquire() as conn:
            await conn.execute(
                "INSERT INTO guild_config (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", guild_id
            )
            for key, value in kwargs.items():
                if key in ("admin_roles", "mod_roles", "staff_roles", "dealer_roles"):
                    if isinstance(value, (list, dict)):
                        value = json.dumps(value)
                await conn.execute(
                    f'UPDATE guild_config SET {key} = $1 WHERE guild_id = $2', value, guild_id
                )

    async def get_prefix(self, guild_id: int) -> str:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT prefix FROM guild_config WHERE guild_id = $1", guild_id
            )
            return row[0] if row else "."

    async def increment_ticket_counter(self, guild_id: int) -> int:
        async with self._conn.acquire() as conn:
            await conn.execute(
                "INSERT INTO guild_config (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", guild_id
            )
            await conn.execute(
                "UPDATE guild_config SET ticket_counter = ticket_counter + 1 WHERE guild_id = $1",
                guild_id,
            )
            row = await conn.fetchrow(
                "SELECT ticket_counter FROM guild_config WHERE guild_id = $1", guild_id
            )
            return row[0]

    async def reset_ticket_counter(self, guild_id: int):
        async with self._conn.acquire() as conn:
            await conn.execute(
                "UPDATE guild_config SET ticket_counter = 0 WHERE guild_id = $1", guild_id
            )

    # --- Panels ---
    async def create_panel(self, guild_id: int, channel_id: int, message_id: int, title: str, description: str, color: int, footer: str, thumbnail: str, panel_type: str) -> int:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO panels (guild_id, channel_id, message_id, title, description, color, footer, thumbnail, panel_type)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) RETURNING id""",
                guild_id, channel_id, message_id, title, description, color, footer, thumbnail, panel_type
            )
            return row[0]

    async def get_panels(self, guild_id: int) -> list:
        async with self._conn.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM panels WHERE guild_id = $1", guild_id)
            return [dict(r) for r in rows]

    async def get_panel(self, panel_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM panels WHERE id = $1", panel_id)
            return dict(row) if row else None

    async def delete_panel(self, panel_id: int):
        async with self._conn.acquire() as conn:
            await conn.execute("DELETE FROM panels WHERE id = $1", panel_id)

    async def update_panel(self, panel_id: int, **kwargs):
        async with self._conn.acquire() as conn:
            for key, value in kwargs.items():
                await conn.execute(
                    f"UPDATE panels SET {key} = $1 WHERE id = $2", value, panel_id
                )

    # --- Tickets ---
    async def create_ticket(self, guild_id: int, channel_id: int, user_id: int, category: str, ticket_number: int, deal_amount_usd: float = None, deal_amount_inr: float = None) -> int:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO tickets (guild_id, channel_id, user_id, category, ticket_number, deal_amount_usd, deal_amount_inr)
                   VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id""",
                guild_id, channel_id, user_id, category, ticket_number, deal_amount_usd, deal_amount_inr
            )
            return row[0]

    async def get_open_ticket(self, guild_id: int, user_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM tickets WHERE guild_id = $1 AND user_id = $2 AND status = 'open'",
                guild_id, user_id
            )
            return dict(row) if row else None

    async def get_ticket_by_channel(self, channel_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM tickets WHERE channel_id = $1", channel_id)
            return dict(row) if row else None

    async def update_ticket(self, ticket_id: int, **kwargs):
        async with self._conn.acquire() as conn:
            for key, value in kwargs.items():
                await conn.execute(
                    f"UPDATE tickets SET {key} = $1 WHERE id = $2", value, ticket_id
                )

    async def close_ticket(self, ticket_id: int):
        async with self._conn.acquire() as conn:
            await conn.execute(
                "UPDATE tickets SET status = 'closed', closed_at = NOW() WHERE id = $1", ticket_id
            )

    async def get_open_tickets_by_category(self, guild_id: int) -> dict:
        async with self._conn.acquire() as conn:
            rows = await conn.fetch(
                "SELECT category, COUNT(*) as cnt FROM tickets WHERE guild_id = $1 AND status = 'open' GROUP BY category",
                guild_id
            )
            return {row['category']: row['cnt'] for row in rows}

    # --- Ticket Messages ---
    async def log_message(self, ticket_id: int, author_id: int, author_name: str, content: str):
        async with self._conn.acquire() as conn:
            await conn.execute(
                "INSERT INTO ticket_messages (ticket_id, author_id, author_name, content) VALUES ($1, $2, $3, $4)",
                ticket_id, author_id, author_name, content
            )

    async def get_ticket_messages(self, ticket_id: int) -> list:
        async with self._conn.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM ticket_messages WHERE ticket_id = $1 ORDER BY timestamp ASC",
                ticket_id
            )
            return [dict(r) for r in rows]

    # --- Exchanger Limits ---
    async def get_limit(self, guild_id: int, user_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM exchanger_limits WHERE guild_id = $1 AND user_id = $2",
                guild_id, user_id
            )
            if row:
                return dict(row)
            return {"guild_id": guild_id, "user_id": user_id, "limit_usd": 0, "used_usd": 0}

    async def set_limit(self, guild_id: int, user_id: int, limit_usd: float):
        async with self._conn.acquire() as conn:
            await conn.execute(
                """INSERT INTO exchanger_limits (guild_id, user_id, limit_usd) VALUES ($1, $2, $3)
                   ON CONFLICT (guild_id, user_id) DO UPDATE SET limit_usd = $3""",
                guild_id, user_id, limit_usd
            )

    async def add_used(self, guild_id: int, user_id: int, amount: float):
        async with self._conn.acquire() as conn:
            await conn.execute(
                "UPDATE exchanger_limits SET used_usd = used_usd + $1 WHERE guild_id = $2 AND user_id = $3",
                amount, guild_id, user_id
            )

    async def free_used(self, guild_id: int, user_id: int, amount: float):
        async with self._conn.acquire() as conn:
            await conn.execute(
                "UPDATE exchanger_limits SET used_usd = GREATEST(0, used_usd - $1) WHERE guild_id = $2 AND user_id = $3",
                amount, guild_id, user_id
            )

    # --- Deals ---
    async def create_deal(self, guild_id: int, ticket_id: int, exchanger_id: int, client_id: int, pair: str, amount_usd: float, amount_inr: float, rate_used: float) -> int:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO deals (guild_id, ticket_id, exchanger_id, client_id, pair, amount_usd, amount_inr, rate_used)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8) RETURNING id""",
                guild_id, ticket_id, exchanger_id, client_id, pair, amount_usd, amount_inr, rate_used
            )
            return row[0]

    # --- User Stats ---
    async def get_user_stats(self, guild_id: int, user_id: int) -> list:
        async with self._conn.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM user_stats WHERE guild_id = $1 AND user_id = $2",
                guild_id, user_id
            )
            return [dict(r) for r in rows]

    async def get_last_deal(self, guild_id: int, user_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                """SELECT d.*, t.ticket_number FROM deals d
                   LEFT JOIN tickets t ON d.ticket_id = t.id
                   WHERE d.guild_id = $1 AND (d.exchanger_id = $2 OR d.client_id = $2)
                   ORDER BY d.completed_at DESC LIMIT 1""",
                guild_id, user_id
            )
            return dict(row) if row else None

    async def get_deal_count(self, guild_id: int, user_id: int) -> int:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT COUNT(*) FROM deals WHERE guild_id = $1 AND (exchanger_id = $2 OR client_id = $2)",
                guild_id, user_id
            )
            return row[0]

    async def update_user_stats(self, guild_id: int, user_id: int, role: str, amount_usd: float, amount_inr: float):
        async with self._conn.acquire() as conn:
            await conn.execute(
                """INSERT INTO user_stats (guild_id, user_id, role, total_deals, total_usd, total_inr)
                   VALUES ($1, $2, $3, 1, $4, $5)
                   ON CONFLICT (guild_id, user_id, role) DO UPDATE SET
                   total_deals = user_stats.total_deals + 1,
                   total_usd = user_stats.total_usd + $4,
                   total_inr = user_stats.total_inr + $5""",
                guild_id, user_id, role, amount_usd, amount_inr
            )

    # --- Wallets ---
    async def get_wallet(self, guild_id: int, user_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM user_wallets WHERE guild_id = $1 AND user_id = $2",
                guild_id, user_id
            )
            if row:
                return dict(row)
            return {"guild_id": guild_id, "user_id": user_id, "usdt1": None, "usdt2": None, "usdt3": None, "upi1": None, "upi2": None, "upi3": None, "binance_id": None, "cwallet_id": None}

    async def set_wallet_field(self, guild_id: int, user_id: int, field: str, value: str):
        valid_fields = ("usdt1", "usdt2", "usdt3", "upi1", "upi2", "upi3", "binance_id", "cwallet_id")
        if field not in valid_fields:
            raise ValueError(f"Invalid wallet field: {field}")
        async with self._conn.acquire() as conn:
            await conn.execute(
                f"""INSERT INTO user_wallets (guild_id, user_id, {field})
                    VALUES ($1, $2, $3)
                    ON CONFLICT (guild_id, user_id) DO UPDATE SET {field} = $3""",
                guild_id, user_id, value
            )

    # --- Exchanger Details ---
    async def get_exchanger_details(self, guild_id: int, user_id: int) -> dict:
        async with self._conn.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM exchanger_details WHERE guild_id = $1 AND user_id = $2",
                guild_id, user_id
            )
            if row:
                return dict(row)
            return None

    async def set_exchanger_details(self, guild_id: int, user_id: int, real_name: str, address: str, aadhar_front_url: str, aadhar_back_url: str, pan_front_url: str, pan_back_url: str, verified_by: int):
        async with self._conn.acquire() as conn:
            await conn.execute(
                """INSERT INTO exchanger_details (guild_id, user_id, real_name, address, aadhar_front_url, aadhar_back_url, pan_front_url, pan_back_url, verified_by)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                   ON CONFLICT (guild_id, user_id) DO UPDATE SET
                   real_name = $3, address = $4, aadhar_front_url = $5, aadhar_back_url = $6, pan_front_url = $7, pan_back_url = $8, verified_by = $9, verified_at = NOW()""",
                guild_id, user_id, real_name, address, aadhar_front_url, aadhar_back_url, pan_front_url, pan_back_url, verified_by
            )
