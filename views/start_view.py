import discord
from discord.ui import View, Select, Button, Modal, TextInput
import config
import asyncio

# In-memory order storage
orders = {}
# Track active tickets per user (to prevent duplicates + for chat sync)
active_tickets = {}

GUILD_ID = 1421735290745126952
CATEGORY_ID = 1421735290745126956
SUPPORT_ROLE_ID = 1421754474480930836


# ---------------- ORDER DETAILS MODAL (DOORDASH) ----------------
class OrderDetailsModal(Modal, title="Enter DoorDash Details"):
    name = TextInput(label="Full Name", placeholder="John Doe")
    phone = TextInput(label="Phone Number", placeholder="(123) 456-7890")
    address = TextInput(label="Full Address", style=discord.TextStyle.paragraph, placeholder="123 Main St, Apt 4B, New York, NY")

    def __init__(self, parent_interaction: discord.Interaction):
        super().__init__()
        self.parent_interaction = parent_interaction

    async def on_submit(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        orders[user_id] = {
            "name": self.name.value,
            "phone": self.phone.value,
            "address": self.address.value
        }

        # Move to payment step
        embed = discord.Embed(
            title="Select Payment Method",
            description="Choose your preferred payment method below:",
            color=config.EMBED_COLOR
        )
        embed.set_footer(text=config.FOOTER_TEXT)

        await interaction.response.edit_message(embed=embed, view=PaymentView(user_id, self.parent_interaction))


# ---------------- PAYMENT DROPDOWN (DOORDASH) ----------------
class PaymentSelect(Select):
    def __init__(self, user_id: str, parent_interaction: discord.Interaction):
        self.user_id = user_id
        self.parent_interaction = parent_interaction
        options = [
            discord.SelectOption(label="Cash App", emoji="💵"),
            discord.SelectOption(label="PayPal", emoji="💳"),
            discord.SelectOption(label="Crypto", emoji="🪙"),
            discord.SelectOption(label="Chime", emoji="🏦")
        ]
        super().__init__(placeholder="Choose payment method...", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        orders[self.user_id]["payment"] = self.values[0]

        embed = discord.Embed(
            title="📸 Upload Photos",
            description="Please upload your photos for the order.\n"
                        "If you don't have any, press **Skip Upload Photos**.",
            color=config.EMBED_COLOR
        )
        embed.set_footer(text=config.FOOTER_TEXT)

        await interaction.response.edit_message(embed=embed, view=PhotoView(self.user_id, self.parent_interaction))


class PaymentView(View):
    def __init__(self, user_id: str, parent_interaction: discord.Interaction):
        super().__init__()
        self.add_item(PaymentSelect(user_id, parent_interaction))


# ---------------- PHOTO VIEW (DOORDASH) ----------------
class PhotoView(View):
    def __init__(self, user_id: str, parent_interaction: discord.Interaction):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.parent_interaction = parent_interaction
        self.photo_task = self.parent_interaction.client.loop.create_task(self.wait_for_photos())

        skip_btn = Button(label="Skip Upload Photos", style=discord.ButtonStyle.gray)
        skip_btn.callback = self.skip_callback
        self.add_item(skip_btn)

    async def skip_callback(self, interaction: discord.Interaction):
        orders[self.user_id]["photos"] = []
        # cancel background photo listener so it won’t trigger another ticket
        if self.photo_task and not self.photo_task.done():
            self.photo_task.cancel()
        await create_ticket_doordash(self.parent_interaction)
        await interaction.response.edit_message(view=None)

    async def wait_for_photos(self):
        def check(m: discord.Message):
            return m.author.id == int(self.user_id) and isinstance(m.channel, discord.DMChannel)

        try:
            msg = await self.parent_interaction.client.wait_for("message", check=check, timeout=300)
            if msg.attachments:
                orders[self.user_id]["photos"] = [a.url for a in msg.attachments]
                await create_ticket_doordash(self.parent_interaction)
                msg_obj = await self.parent_interaction.original_response()
                await msg_obj.edit(view=None)
        except asyncio.TimeoutError:
            pass
        except asyncio.CancelledError:
            # Skip was pressed, stop waiting
            return


# ---------------- CREATE DOORDASH TICKET ----------------
async def create_ticket_doordash(interaction: discord.Interaction):
    user = interaction.user
    user_id = str(user.id)
    order_info = orders[user_id]
    ticket_number = user.id % 10000
    bot = interaction.client

    guild = bot.get_guild(GUILD_ID)
    category = guild.get_channel(CATEGORY_ID)

    # Prevent duplicate tickets
    if user.id in active_tickets:
        dm_channel = await user.create_dm()
        await dm_channel.send("⚠️ You already have an active ticket open!")
        return

    channel_name = f"ticket-{ticket_number}"

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        guild.get_role(SUPPORT_ROLE_ID): discord.PermissionOverwrite(read_messages=True, send_messages=True),
        user: discord.PermissionOverwrite(read_messages=True, send_messages=True)
    }

    ticket_channel = await category.create_text_channel(
        name=channel_name,
        topic=f"DoorDash order from {user} | {user.id}",
        overwrites=overwrites
    )

    await ticket_channel.send(f"<@&{SUPPORT_ROLE_ID}> New DoorDash order ticket created!")

    staff_embed = discord.Embed(
        title=f"DoorDash Order Ticket #{ticket_number}",
        description=(
            f"**User:** ```{user} ({user.id})```\n"
            f"**Name:** ```{order_info['name']}```\n"
            f"**Phone:** ```{order_info['phone']}```\n"
            f"**Address:** ```{order_info['address']}```\n"
            f"**Payment:** ```{order_info['payment']}```"
        ),
        color=0x3498DB
    )
    staff_embed.set_thumbnail(url=user.display_avatar.url)
    staff_embed.set_footer(text=config.FOOTER_TEXT)

    photos = order_info.get('photos', [])
    for idx, photo_url in enumerate(photos, start=1):
        staff_embed.add_field(name=f"Screenshot {idx}", value=f"[View]({photo_url})", inline=False)

    await ticket_channel.send(embed=staff_embed)

    dm_channel = user.dm_channel or await user.create_dm()
    final_dm_embed = discord.Embed(
        title=f"✅ DoorDash Ticket #{ticket_number} Created",
        description="You're now connected with our workers!",
        color=0x2ECC71
    )
    await dm_channel.send(embed=final_dm_embed)

    # Register active ticket
    active_tickets[user.id] = {"channel": ticket_channel, "dm": dm_channel}

    await start_inactivity_monitor(bot, ticket_channel, user, dm_channel)


# ---------------- UBER EATS MODAL ----------------
class UberEatsModal(Modal, title="Enter Uber Eats Details"):
    group_link = TextInput(label="🔗 Group Order Link", placeholder="Paste your Uber Eats group order link")
    apt_codes = TextInput(label="Apt/Gate Codes", placeholder="Optional", required=False)
    instructions = TextInput(label="Special Instructions", style=discord.TextStyle.paragraph, required=False)
    payment = TextInput(label="Payment Method", placeholder="Cash App / PayPal / Crypto / Chime")

    def __init__(self, parent_interaction: discord.Interaction):
        super().__init__()
        self.parent_interaction = parent_interaction

    async def on_submit(self, interaction: discord.Interaction):
        user_id = str(interaction.user.id)
        orders[user_id] = {
            "group_link": self.group_link.value,
            "apt_codes": self.apt_codes.value,
            "instructions": self.instructions.value,
            "payment": self.payment.value
        }
        await create_ticket_ubereats(self.parent_interaction)
        await interaction.response.edit_message(view=None)


# ---------------- CREATE UBER EATS TICKET ----------------
async def create_ticket_ubereats(interaction: discord.Interaction):
    user = interaction.user
    user_id = str(user.id)
    order_info = orders[user_id]
    ticket_number = user.id % 10000
    bot = interaction.client

    guild = bot.get_guild(GUILD_ID)
    category = guild.get_channel(CATEGORY_ID)

    # Prevent duplicate tickets
    if user.id in active_tickets:
        dm_channel = await user.create_dm()
        await dm_channel.send("⚠️ You already have an active ticket open!")
        return

    channel_name = f"ticket-{ticket_number}"

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        guild.get_role(SUPPORT_ROLE_ID): discord.PermissionOverwrite(read_messages=True, send_messages=True),
        user: discord.PermissionOverwrite(read_messages=True, send_messages=True)
    }

    ticket_channel = await category.create_text_channel(
        name=channel_name,
        topic=f"Uber Eats order from {user} | {user.id}",
        overwrites=overwrites
    )

    await ticket_channel.send(f"<@&{SUPPORT_ROLE_ID}> New Uber Eats order ticket created!")

    staff_embed = discord.Embed(
        title=f"Uber Eats Order Ticket #{ticket_number}",
        description=(
            f"**User:** ```{user} ({user.id})```\n"
            f"**Group Link:** ```{order_info['group_link']}```\n"
            f"**Apt/Gate Codes:** ```{order_info['apt_codes'] or 'N/A'}```\n"
            f"**Instructions:** ```{order_info['instructions'] or 'None'}```\n"
            f"**Payment:** ```{order_info['payment']}```"
        ),
        color=0x9B59B6
    )
    staff_embed.set_thumbnail(url=user.display_avatar.url)
    staff_embed.set_footer(text=config.FOOTER_TEXT)

    await ticket_channel.send(embed=staff_embed)

    dm_channel = user.dm_channel or await user.create_dm()
    final_dm_embed = discord.Embed(
        title=f"✅ Uber Eats Ticket #{ticket_number} Created",
        description="You're now connected with our workers!",
        color=0x2ECC71
    )
    await dm_channel.send(embed=final_dm_embed)

    # Register active ticket
    active_tickets[user.id] = {"channel": ticket_channel, "dm": dm_channel}

    await start_inactivity_monitor(bot, ticket_channel, user, dm_channel)


# ---------------- INACTIVITY MONITOR ----------------
async def start_inactivity_monitor(bot, ticket_channel, user, dm_channel):
    INACTIVITY_TIMEOUT = 25 * 60
    last_activity = asyncio.get_event_loop().time()

    async def monitor_inactivity():
        nonlocal last_activity
        while True:
            await asyncio.sleep(10)
            if asyncio.get_event_loop().time() - last_activity > INACTIVITY_TIMEOUT:
                inactive_embed = discord.Embed(
                    title="Ticket Closed due to Inactivity",
                    description="This ticket was closed because it was inactive for 25 minutes.",
                    color=0xE74C3C
                )
                await ticket_channel.send(embed=inactive_embed)
                await dm_channel.send(embed=inactive_embed)

                # Lock only user, keep staff access
                overwrites = ticket_channel.overwrites
                overwrites[user] = discord.PermissionOverwrite(read_messages=False, send_messages=False)
                await ticket_channel.edit(overwrites=overwrites)

                # Remove active ticket entry
                if user.id in active_tickets:
                    del active_tickets[user.id]
                break

    bot.loop.create_task(monitor_inactivity())


# ---------------- CHAT SYNC (GLOBAL) ----------------
async def handle_message(message: discord.Message):
    if message.author.bot:
        return

    # USER → Ticket
    if isinstance(message.channel, discord.DMChannel):
        ctx = active_tickets.get(message.author.id)
        if ctx:
            ticket_channel = ctx["channel"]
            await ticket_channel.send(f"**{message.author.display_name} (User):** {message.content}")
            for attach in message.attachments:
                await ticket_channel.send(attach.url)

    # STAFF → User
    else:
        for uid, ctx in active_tickets.items():
            if message.channel.id == ctx["channel"].id:
                support_role = message.guild.get_role(SUPPORT_ROLE_ID)
                if support_role in message.author.roles:
                    dm_channel = ctx["dm"]
                    if message.content:
                        await dm_channel.send(f"**{message.author.display_name} (Chef):** {message.content}")
                    for attach in message.attachments:
                        await dm_channel.send(attach.url)


# ---------------- START ORDER VIEW ----------------
class StartOrderView(View):
    def __init__(self, doordash_emoji: str, ubereats_emoji: str):
        super().__init__()
        self.select = ServiceSelect(self, doordash_emoji, ubereats_emoji)
        self.add_item(self.select)

        self.start_button = Button(label="Start Order", style=discord.ButtonStyle.green, disabled=True)
        self.start_button.callback = self.start_order_callback
        self.add_item(self.start_button)

    async def start_order_callback(self, interaction: discord.Interaction):
        selected_service = self.select.values[0] if self.select.values else None
        if selected_service == "DoorDash":
            await self.show_doordash_disclaimer(interaction)
        elif selected_service == "Uber Eats":
            await interaction.response.send_modal(UberEatsModal(interaction))

    async def show_doordash_disclaimer(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="📌 DoorDash Disclaimer",
            description="To proceed:\n- Minimum cart $15 subtotal\n- Subtotal = food only (no fees/taxes)",
            color=config.EMBED_COLOR
        )
        class DoorDashButtons(View):
            def __init__(self):
                super().__init__()
                understood_btn = Button(label="Proceed", style=discord.ButtonStyle.green)
                cancel_btn = Button(label="Cancel", style=discord.ButtonStyle.red)

                async def understood_callback(i: discord.Interaction):
                    await i.response.send_modal(OrderDetailsModal(interaction))

                async def cancel_callback(i: discord.Interaction):
                    cancel_embed = discord.Embed(title="Order Canceled", color=0xFF0000)
                    await i.response.edit_message(embed=cancel_embed, view=None)

                understood_btn.callback = understood_callback
                cancel_btn.callback = cancel_callback
                self.add_item(understood_btn)
                self.add_item(cancel_btn)

        await interaction.response.edit_message(embed=embed, view=DoorDashButtons())


# ---------------- SERVICE SELECT ----------------
class ServiceSelect(Select):
    def __init__(self, parent_view: View, doordash_emoji: str, ubereats_emoji: str):
        self.parent_view = parent_view
        options = [
            discord.SelectOption(label="DoorDash", emoji=doordash_emoji, description="$15–$20 subtotal, $10 default"),
            discord.SelectOption(label="Uber Eats", emoji=ubereats_emoji, description="50% off $25 subtotal & fees, max $30")
        ]
        super().__init__(placeholder="Choose a service...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        self.parent_view.start_button.disabled = False
        await interaction.response.edit_message(view=self.parent_view)
