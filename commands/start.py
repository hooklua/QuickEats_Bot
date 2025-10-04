import discord
from discord import app_commands
from views.start_view import StartOrderView
import config

async def start_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title=f"{config.EMOJI_PEPECHEF} Welcome to QuickEats {config.EMOJI_PEPECHEF}",
        description=(
            f"**Choose a service:**\n\n"
            f"**{config.EMOJI_DOORDASH} - DoorDash**\n * $15–$20 subtotal\n * $10 default orders\n\n"
            f"**{config.EMOJI_UBEREATS} - Uber Eats**\n"
            "* Delivery: 50% off $25 subtotal & fees, max $30, always charged $25 if under\n"
            "* Pickup FL: min $25, max $30, 50% off subtotal & fees\n"
            "* Pickup Other States: no min, max $30, 50% off subtotal & fees\n\n"
            "*Rates may vary by chef*\n\n"
            "**Ready to order?  Get started below.**"
        ),
        color=config.EMBED_COLOR
    )
    embed.set_image(url=config.BANNER_URL)
    embed.set_footer(text=config.FOOTER_TEXT)

    await interaction.response.send_message(
        embed=embed, view=StartOrderView(config.EMOJI_DOORDASH, config.EMOJI_UBEREATS)
    )

