import discord
from discord.ext import commands
import os
import asyncio
import signal
from dotenv import load_dotenv
from aiohttp import web
from database import Database

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

if not TOKEN:
    raise SystemExit("DISCORD_TOKEN is not set. Add it to your .env file or environment variables.")
if not DATABASE_URL:
    raise SystemExit("DATABASE_URL is not set. Add your PostgreSQL connection string to .env or environment variables.")


async def get_prefix(bot, message):
    if not message.guild:
        return "."
    try:
        prefix = await bot.db.get_prefix(message.guild.id)
        return commands.when_mentioned_or(prefix)(bot, message)
    except Exception:
        return commands.when_mentioned_or(".")(bot, message)


class CipherLabsBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        intents.guilds = True
        super().__init__(
            command_prefix=get_prefix,
            intents=intents,
            help_command=None
        )
        self.db = Database(DATABASE_URL)
        self._web_runner = None
        self._web_site = None

    async def setup_hook(self):
        await self.db.init()

        # Log database status
        db_status = self.db.get_status()
        if db_status['degraded']:
            print("[BOT] WARNING: Database running in degraded mode (in-memory)")
        else:
            print(f"[BOT] Database: PostgreSQL (pool: {db_status['pool_min']}-{db_status['pool_max']})")

        # Start web server
        await self._start_web_server()

        # Load cogs
        cog_list = [
            "cogs.tickets",
            "cogs.panel",
            "cogs.exchange",
            "cogs.done",
            "cogs.profile",
            "cogs.setup",
            "cogs.admin",
            "cogs.wallet",
        ]
        for cog in cog_list:
            try:
                await self.load_extension(cog)
                print(f"[COG] Loaded {cog}")
            except Exception as e:
                print(f"[COG] Failed to load {cog}: {e}")

    async def _start_web_server(self):
        app = web.Application()
        app['bot'] = self

        async def health_handler(request):
            bot = request.app['bot']
            db_status = await bot.db.health_check()
            return web.json_response({
                "status": "healthy",
                "database": db_status,
            })

        async def ready_handler(request):
            bot = request.app['bot']
            db_status = await bot.db.health_check()
            ready = bot.is_ready() and not db_status['degraded']
            status_code = 200 if ready else 503
            return web.json_response({
                "ready": ready,
                "database": db_status,
            }, status=status_code)

        async def root_handler(request):
            return web.json_response({
                "message": "Cipher Labs Bot Online",
                "version": "1.0.0",
            })

        app.router.add_get('/health', health_handler)
        app.router.add_get('/ready', ready_handler)
        app.router.add_get('/', root_handler)

        self._web_runner = web.AppRunner(app)
        await self._web_runner.setup()

        port = int(os.getenv('PORT', '8080'))
        host = os.getenv('WEB_HOST', '0.0.0.0')
        self._web_site = web.TCPSite(self._web_runner, host, port)

        try:
            await self._web_site.start()
            print(f"[WEB] Server running on {host}:{port}")
            print(f"[WEB] Health: http://{host}:{port}/health")
            print(f"[WEB] Ready:  http://{host}:{port}/ready")
        except OSError as e:
            print(f"[WEB] Failed to start on port {port}: {e}")

    async def on_ready(self):
        print(f"[BOT] Logged in as {self.user} (ID: {self.user.id})")
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="Cipher Labs"
        ))

    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.CommandNotFound):
            return
        elif isinstance(error, commands.MissingRequiredArgument):
            await ctx.send(f"Missing argument: `{error.param.name}`")
        elif isinstance(error, commands.MissingPermissions):
            await ctx.send("You don't have permission to use this command.")
        elif isinstance(error, commands.BadArgument):
            await ctx.send("Invalid argument. Please check your input.")
        elif isinstance(error, commands.MemberNotFound):
            await ctx.send("Member not found.")
        elif isinstance(error, commands.ChannelNotFound):
            await ctx.send("Channel not found.")
        else:
            print(f"[ERROR] {type(error).__name__}: {error}")

    async def shutdown(self, reason="UNKNOWN"):
        print(f"[BOT] Shutting down ({reason})...")

        # Stop web server
        if self._web_runner:
            await self._web_runner.cleanup()
            print("[WEB] Server stopped")

        # Close database
        await self.db.close()
        print("[DB] Connection closed")

        # Destroy Discord client
        if self.is_ready():
            self.destroy()
            print("[BOT] Discord client destroyed")

        print("[BOT] Shutdown complete")


async def main():
    bot = CipherLabsBot()

    loop = asyncio.get_running_loop()

    def handle_signal(sig):
        asyncio.create_task(bot.shutdown(sig.name))

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, handle_signal, sig)
        except NotImplementedError:
            pass  # Windows doesn't support add_signal_handler

    async with bot:
        await bot.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
