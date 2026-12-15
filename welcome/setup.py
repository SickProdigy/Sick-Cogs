"""Draft-only guided setup with explicit, conflict-checked saving."""
from copy import deepcopy
from urllib.parse import urlsplit

import discord

from .cards import CARD_DEFAULTS, validate_background

SETUP_KEYS = ('CHANNEL', 'GREETING', 'EMBED', 'ON', 'CARD_ENABLED', 'CARD', 'EMBED_DATA', 'WHISPER')


def snapshot(settings):
    return {key: deepcopy(settings.get(key)) for key in SETUP_KEYS}


async def save_draft(group, base, draft, enable=False):
    async with group.all() as current:
        if snapshot(current) != base:
            raise ValueError('Welcome settings changed while this editor was open. Reopen setup to load the latest values.')
        for key in SETUP_KEYS:
            current[key] = deepcopy(draft[key])
        if enable:
            current['ON'] = True


class SetupTextModal(discord.ui.Modal, title='Welcome text'):
    def __init__(self, view):
        super().__init__(timeout=300)
        self.editor = view
        self.heading = discord.ui.TextInput(label='Heading', required=False, max_length=256,
            default=view.draft['EMBED_DATA'].get('title') or '', placeholder='Welcome!')
        self.greeting = discord.ui.TextInput(label='First greeting (other greetings stay saved)',
            style=discord.TextStyle.paragraph, max_length=4000,
            default=(view.draft['GREETING'] or ['Welcome {0.name} to {1.name}!'])[0],
            placeholder='Welcome {0.name} to {1.name}!')
        self.add_item(self.heading); self.add_item(self.greeting)

    async def on_submit(self, interaction):
        if not await self.editor.interaction_check(interaction):
            return
        if not self.greeting.value.strip():
            await interaction.response.send_message('Enter some welcome text.', ephemeral=True)
            return
        self.editor.draft['EMBED_DATA']['title'] = self.heading.value or None
        greetings = self.editor.draft['GREETING']
        self.editor.draft['GREETING'] = [self.greeting.value] + greetings[1:]
        await self.editor.refresh(interaction)


class SetupBackgroundModal(discord.ui.Modal, title='Welcome background'):
    def __init__(self, view):
        super().__init__(timeout=300)
        self.editor = view
        self.card = view.draft['CARD_ENABLED']
        value = view.draft['CARD'].get('background') if self.card else view.draft['EMBED_DATA'].get('image')
        self.url = discord.ui.TextInput(label='Image URL (blank resets image)',
            default=value or '', max_length=2000, required=False,
            placeholder='HTTPS image URL; card supports SickGaming and Discord images')
        self.add_item(self.url)

    async def on_submit(self, interaction):
        if not await self.editor.interaction_check(interaction):
            return
        try:
            value = self.url.value.strip() or None
            if self.card:
                value = validate_background(value)
            elif value and value not in ('avatar','guild','splash'):
                parsed = urlsplit(value)
                if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError('Use an HTTPS image URL, avatar, guild or splash.')
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        if self.card:
            self.editor.draft['CARD']['background'] = value
        else:
            self.editor.draft['EMBED_DATA']['image'] = value
        await self.editor.refresh(interaction)


class SetupChannel(discord.ui.ChannelSelect):
    def __init__(self):
        super().__init__(placeholder='Choose the welcome channel', min_values=1, max_values=1,
                         channel_types=[discord.ChannelType.text, discord.ChannelType.news], row=0)

    async def callback(self, interaction):
        self.view.draft['CHANNEL'] = self.values[0].id
        await self.view.refresh(interaction)


class SetupStyle(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder='Choose a presentation', row=1, options=[
            discord.SelectOption(label='Composed welcome card', value='card'),
            discord.SelectOption(label='Classic embed', value='embed'),
            discord.SelectOption(label='Text only', value='text')])

    async def callback(self, interaction):
        style = self.values[0]
        self.view.draft['CARD_ENABLED'] = style == 'card'
        self.view.draft['EMBED'] = style != 'text'
        await self.view.refresh(interaction)


class SetupPosition(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder='Avatar placement on the card', row=2, options=[
            discord.SelectOption(label='Avatar on the left', value='left'),
            discord.SelectOption(label='Avatar on the right', value='right')])

    async def callback(self, interaction):
        self.view.draft['CARD']['position'] = self.values[0]
        await self.view.refresh(interaction)


class WelcomeSetup(discord.ui.View):
    def __init__(self, cog, ctx, settings):
        super().__init__(timeout=600)
        self.cog, self.ctx = cog, ctx
        self.base = snapshot(settings)
        self.draft = deepcopy(settings)
        self.draft['GREETING'] = self.draft['GREETING'] or ['Welcome {0.name} to {1.name}!']
        self.draft['CARD'] = {**CARD_DEFAULTS, **(settings.get('CARD') or {})}
        self.message = None
        self.add_item(SetupChannel()); self.add_item(SetupStyle()); self.add_item(SetupPosition())
        self.sync_controls()

    def sync_controls(self):
        self.background.disabled = not self.draft['EMBED']
        for item in self.children:
            if isinstance(item, SetupPosition):
                item.disabled = not self.draft['CARD_ENABLED'] or not self.draft['EMBED']

    def summary(self):
        style = 'Composed card' if self.draft['CARD_ENABLED'] and self.draft['EMBED'] else ('Classic embed' if self.draft['EMBED'] else 'Text only')
        channel = self.ctx.guild.get_channel(self.draft['CHANNEL']) if self.draft['CHANNEL'] else None
        embed = discord.Embed(title='Welcome setup', color=discord.Color.blurple(),
            description='Choose a channel and presentation, edit the text, then preview. Changes stay in this editor until you save.')
        embed.add_field(name='Channel', value=channel.mention if channel else 'Not selected')
        embed.add_field(name='Presentation', value=style)
        embed.add_field(name='Currently enabled', value='Yes' if self.draft['ON'] else 'No')
        embed.add_field(name='Greeting variants', value=str(len(self.draft['GREETING'])))
        embed.add_field(name='First greeting', value=(self.draft['GREETING'] or ['Welcome {0.name} to {1.name}!'])[0][:1000], inline=False)
        if style == 'Composed card':
            embed.add_field(name='Card', value=f"Avatar: {self.draft['CARD']['position']} · Background: " + ('Custom image' if self.draft['CARD'].get('background') else 'Space'), inline=False)
        embed.set_footer(text='Save keeps current enablement. Save & enable starts greetings. Advanced controls: welcomeset greeting list.')
        return embed

    async def interaction_check(self, interaction):
        valid = (not self.is_finished() and interaction.guild is not None
                 and interaction.guild.id == self.ctx.guild.id and interaction.user.id == self.ctx.author.id)
        if valid:
            member = interaction.guild.get_member(interaction.user.id) or interaction.user
            valid = member is not None and (member.guild_permissions.manage_channels or
                await self.cog.bot.is_owner(member) or await self.cog.bot.is_admin(member))
        if not valid:
            await interaction.response.send_message('Only the manager who opened this active setup can use it.', ephemeral=True)
        return valid

    async def refresh(self, interaction):
        self.sync_controls()
        if interaction.response.is_done():
            await self.message.edit(embed=self.summary(), view=self)
        else:
            await interaction.response.edit_message(embed=self.summary(), view=self)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label='Edit text', row=3)
    async def text(self, interaction, button):
        await interaction.response.send_modal(SetupTextModal(self))

    @discord.ui.button(label='Background', row=3)
    async def background(self, interaction, button):
        await interaction.response.send_modal(SetupBackgroundModal(self))

    @discord.ui.button(label='Preview', row=3, style=discord.ButtonStyle.primary)
    async def preview(self, interaction, button):
        await interaction.response.defer(ephemeral=True)
        members = [interaction.user, interaction.guild.me] if self.draft['GROUPED'] else interaction.user
        payload = await self.cog.message_payload(members, interaction.guild,
            (self.draft['GREETING'] or ['Welcome {0.name} to {1.name}!'])[0], True,
            settings=self.draft, target=interaction.channel)
        if self.draft['CARD_ENABLED'] and self.draft['EMBED'] and 'file' not in payload:
            payload['content'] = 'Card preview unavailable; showing the classic embed fallback.'
        try:
            await interaction.followup.send(**payload, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            await interaction.followup.send('The preview could not be sent. Check Embed Links and Attach Files permissions in this channel.', ephemeral=True)

    async def save(self, interaction, enable):
        channel = self.ctx.guild.get_channel(self.draft['CHANNEL']) if self.draft['CHANNEL'] else None
        if (enable or self.draft['ON']) and self.draft['WHISPER'] is not True and channel is None:
            await interaction.response.send_message('Choose a welcome channel before enabling greetings.', ephemeral=True)
            return
        if channel:
            permissions = channel.permissions_for(self.ctx.guild.me)
            if (not permissions.view_channel or not permissions.send_messages or (self.draft['EMBED'] and not permissions.embed_links)
                    or (self.draft['CARD_ENABLED'] and self.draft['EMBED'] and not permissions.attach_files)):
                await interaction.response.send_message('I need View Channel and Send Messages, plus Embed Links for embeds and Attach Files for cards, in the selected channel.', ephemeral=True)
                return
        try:
            await save_draft(self.cog.config.guild(self.ctx.guild), self.base, self.draft, enable)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        self.stop()
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(content='Welcome settings saved.' + (' Greetings enabled.' if enable else ''), embed=None, view=self)

    @discord.ui.button(label='Save', row=4, style=discord.ButtonStyle.success)
    async def save_only(self, interaction, button):
        await self.save(interaction, False)

    @discord.ui.button(label='Save & enable', row=4, style=discord.ButtonStyle.success)
    async def save_enable(self, interaction, button):
        await self.save(interaction, True)

    @discord.ui.button(label='Cancel', row=4, style=discord.ButtonStyle.danger)
    async def cancel(self, interaction, button):
        self.stop()
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(content='Setup cancelled. Saved settings are unchanged.', embed=None, view=self)
