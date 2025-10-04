import discord
from discord.ext import commands
from discord import app_commands
import config
from commands import start  # start_command + handle_message live here

# --- Intents ---
intents = discord.Intents.default()
intents.messages = True
intents.guilds = True
intents.members = True
intents.dm_messages = True
intents.message_content = True  # REQUIRED for reading message text

bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    # Register /start command
    bot.tree.add_command(app_commands.Command(
        name="start",
        description="Start your QuickEats order",
        callback=start.start_command
    ))
    await bot.tree.sync()
    print(f"✅ Logged in as {bot.user}!")


# --- Relay chat between DMs and tickets ---
@bot.event
async def on_message(message: discord.Message):
    await start.handle_message(message)  # <- use relay function from start.py
    await bot.process_commands(message)


bot.run(config.BOT_TOKEN)
