import asyncio
import logging
import time

import aiohttp
import discord
from discord.ext import tasks
from redbot.core import Config, checks, commands
from redbot.core.data_manager import cog_data_path

from .tracking import observe, window_key, reset_text, answer_reset, reminder_due
from .manager import CodexManager, CodexManagerError
from .models import (
    iter_limit_windows,
    validate_alert_levels,
    available_resets,
)

log = logging.getLogger("red.sickcogs.codex")
CONFIG_IDENTIFIER = 620351947235
DEFAULT_GLOBAL = {"schema_version": 3}
DEFAULT_USER = {
    "connected": False,
    "enabled": True,
    "alert_levels": [50, 75, 95],
    "sent_alerts": [],
    "last_checked_at": 0,
    "reset_observation": {},
    "sent_reset_suggestions": [],
    "allowance_state": {},
    "reminders_enabled": False,
    "reminder_remaining": 10,
}


class CodexLinkView(discord.ui.View):
    def __init__(self, url):
        super().__init__(timeout=600)
        self.add_item(discord.ui.Button(
            label="Open ChatGPT authorization",
            style=discord.ButtonStyle.link,
            url=url,
        ))


class ResetConfirmationView(discord.ui.View):
    def __init__(self, cog, user_id, key, event_id):
        super().__init__(timeout=None)
        self.cog, self.user_id, self.key, self.event_id = cog, user_id, key, event_id
        if not hasattr(cog, '_confirmation_views'):
            cog._confirmation_views = {}
        old = cog._confirmation_views.get((user_id, key))
        if old:
            old.stop()
        cog._confirmation_views[(user_id, key)] = self
        for manual, label, style in ((True, "✅ Yes, manual reset", discord.ButtonStyle.success),
                                     (False, "No", discord.ButtonStyle.secondary)):
            button = discord.ui.Button(label=label, style=style,
                custom_id=f"codex-reset:{user_id}:{event_id}:{int(manual)}")
            async def callback(interaction, manual=manual):
                await self.answer(interaction, manual)
            button.callback = callback
            self.add_item(button)

    async def answer(self, interaction, manual):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Only the connected account owner can answer.", ephemeral=True)
            return
        async with self.cog.user_lock(self.user_id):
            group = self.cog.config.user_from_id(self.user_id)
            data = await group.all()
            state = data.get('allowance_state', {})
            if not data.get('connected') or not answer_reset(state, self.key, self.event_id, manual, int(time.time())):
                await interaction.response.send_message("This observation is already answered or superseded.", ephemeral=True)
                return
            await group.allowance_state.set(state)
        text = ("Recorded as a manual reset. A still-future previous date is retained as an unverified scheduled estimate. "
                "Missing or expired dates remain unknown." if manual else
                "Recorded: you did not manually reset. The provider's schedule remains unverified.")
        await interaction.response.send_message(text, ephemeral=True)
        for item in self.children:
            item.disabled = True
        if interaction.message:
            try:
                await interaction.message.edit(view=self)
            except discord.HTTPException:
                pass
        self.stop()


class Codex(commands.Cog):
    """Private live Codex allowance status and notifications."""

    __author__ = ["SickProdigy"]
    __version__ = "1.1.0"

    def __init__(self, bot):
        self.bot = bot
        self.config = Config.get_conf(
            self, identifier=CONFIG_IDENTIFIER, force_registration=True
        )
        self.config.register_global(**DEFAULT_GLOBAL)
        self.config.register_user(**DEFAULT_USER)
        self.session = None
        self.manager = CodexManager(
            cog_data_path(self),
            lambda: self.session,
            install_path=cog_data_path(raw_name="SickCogsShared") / "codex",
        )
        self._locks = {}
        self._linking = set()
        self._install_task = None

    async def cog_load(self):
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=30)
        )
        if not self.manager.executable():
            self._install_task = asyncio.create_task(self._install_shared_cli())
        for user_id, data in (await self.config.all_users()).items():
            for key, record in data.get("allowance_state", {}).items():
                event = record.get("event", {})
                if event and event.get("answer") is None:
                    self.bot.add_view(ResetConfirmationView(self, int(user_id), key, event["id"]))
        self.notification_loop.start()

    async def _install_shared_cli(self):
        try:
            version = await self.manager.install()
        except asyncio.CancelledError:
            raise
        except CodexManagerError as exc:
            log.warning("Automatic Codex CLI installation failed: %s", exc)
        else:
            log.info("Shared Codex CLI installed: %s", version or "version unavailable")

    def cog_unload(self):
        self.notification_loop.cancel()
        for view in getattr(self, "_confirmation_views", {}).values():
            view.stop()
        if self._install_task and not self._install_task.done():
            self._install_task.cancel()
        if self.session and not self.session.closed:
            asyncio.create_task(self.session.close())

    async def red_delete_data_for_user(self, *, requester, user_id: int):
        async with self.user_lock(user_id):
            try:
                await self.manager.logout(user_id)
            except CodexManagerError:
                pass
            await self.manager.remove_account(user_id)
            await self.config.user_from_id(user_id).clear()
            self.stop_confirmations(user_id)

    def stop_confirmations(self, user_id):
        for key, view in list(getattr(self, '_confirmation_views', {}).items()):
            if key[0] == user_id:
                view.stop()
                del self._confirmation_views[key]

    async def _user(self, user_id):
        user = self.bot.get_user(int(user_id))
        if user is None:
            try:
                user = await self.bot.fetch_user(int(user_id))
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                return None
        return user

    async def _send_user(self, user_id, content=None, embed=None, view=None):
        user = await self._user(user_id)
        if user is None:
            return None
        try:
            return await user.send(content=content, embed=embed, view=view)
        except (discord.Forbidden, discord.HTTPException):
            return None

    async def _private(self, ctx, content=None, embed=None, view=None):
        try:
            message = await ctx.author.send(
                content=content, embed=embed, view=view
            )
        except (discord.Forbidden, discord.HTTPException):
            await ctx.send(
                "I could not DM you. Enable direct messages and try again."
            )
            return None
        if ctx.guild:
            await ctx.tick()
        return message

    @staticmethod
    def _window_label(window):
        if window.duration_minutes:
            hours = window.duration_minutes / 60
            if hours >= 24 and hours % 24 == 0:
                return f"{hours / 24:g}-day {window.window_name}"
            return f"{hours:g}-hour {window.window_name}"
        return window.window_name.title()

    async def usage_embed(self, user_id, payload=None):
        async with self.user_lock(user_id):
            return await self._usage_embed(user_id, payload)

    async def _usage_embed(self, user_id, payload=None):
        if payload is None:
            payload = await self.manager.rate_limits(user_id)
        windows = list(iter_limit_windows(payload))
        if not windows:
            raise CodexManagerError(
                "The linked account did not return Codex rate-limit windows."
            )
        embed = discord.Embed(
            title="Codex account usage",
            description="Live allowance reported by Codex app-server. Window length is not time until reset; use the exact dates below.",
            color=discord.Color.blurple(),
        )
        data = await self.config.user_from_id(user_id).all()
        state = observe(payload, data.get('allowance_state'), int(time.time()),
                        data.get('reset_observation'), data.get('sent_alerts', []))
        await self.config.user_from_id(user_id).allowance_state.set(state)
        for window in windows[:10]:
            reset = reset_text(window, state.get(window_key(window), {}), int(time.time()))
            embed.add_field(
                name=f"{window.limit_name} - {self._window_label(window)}",
                value=(
                    f"**{window.remaining_percent}% remaining** "
                    f"({window.used_percent}% used)\nReset: {reset}"
                ),
                inline=False,
            )
        count = available_resets(payload)
        embed.add_field(
            name="Banked resets",
            value=(f"**{count} available**" if count is not None else "Not reported by this account/CLI")
            + "\nFuture reset-grant dates are not reported. No Monday schedule is assumed. Resets are never used automatically.",
            inline=False,
        )
        data = await self.config.user_from_id(user_id).all()
        state = "on" if data["enabled"] else "paused"
        levels = ", ".join(f"{level}%" for level in data["alert_levels"])
        embed.set_footer(
            text=f"Usage alerts: {state} at {levels} used · Daily reminders: "
                 + (f"on at {data.get('reminder_remaining', 10)}% remaining" if data.get("reminders_enabled") else "off")
        )
        return embed

    @staticmethod
    def _alert_advice(level):
        if level >= 95:
            return " Critical: consider pausing new work until the allowance resets."
        if level >= 75:
            return " Heads up: consider wrapping up long-running work."
        return ""

    def user_lock(self, user_id):
        if not hasattr(self, "_locks"):
            self._locks = {}
        return self._locks.setdefault(int(user_id), asyncio.Lock())

    async def process_user(self, user_id, data):
        async with self.user_lock(user_id):
            group = self.config.user_from_id(user_id)
            data = await group.all()
            if not data.get("connected") or not data.get("enabled"):
                return 0
            payload = await self.manager.rate_limits(user_id)
            now = int(time.time())
            state = observe(payload, data.get("allowance_state"), now,
                            data.get("reset_observation"), data.get("sent_alerts", []))
            # Persist event identity before sending, so buttons survive reloads.
            await group.allowance_state.set(state)
            delivered = 0
            for window in list(iter_limit_windows(payload))[:10]:
                key = window_key(window)
                record = state[key]
                low = window.remaining_percent <= data.get("reminder_remaining", 10)
                for level in data.get("alert_levels", [50, 75, 95]):
                    if window.used_percent < level or level in record['alerted']:
                        continue
                    message = (
                        f"Your **{window.limit_name}** {self._window_label(window)} allowance "
                        f"crossed your **{level}% used** alert ({window.used_percent}% used, "
                        f"{window.remaining_percent}% remaining). "
                        + reset_text(window, record, now) + self._alert_advice(level)
                    )
                    if await self._send_user(user_id, message):
                        record['alerted'].append(level)
                        if low:
                            record['last_low_delivery'] = now
                        delivered += 1
                        await group.allowance_state.set(state)
                if reminder_due(record, data.get('reminders_enabled', False),
                                data.get('reminder_remaining', 10), now):
                    message = (f"**Daily Codex low-allowance reminder** — {window.limit_name} "
                               f"{self._window_label(window)}: **{window.remaining_percent}% remaining** "
                               f"({window.used_percent}% used). " + reset_text(window, record, now))
                    if await self._send_user(user_id, message):
                        record['last_low_delivery'] = now
                        delivered += 1
                        await group.allowance_state.set(state)
                event = record.get('event', {})
                if event and event.get('answer') is None and not event.get('delivered'):
                    message = (
                        f"Observed allowance increase for **{window.limit_name} {window.window_name}**: "
                        f"{100-event['before_used']}% → **{100-event['after_used']}% remaining**. "
                        "This is not confirmation of a scheduled reset. Was this a manual reset? "
                        "Your answer only records the observation; it never uses a reset credit. "
                        + reset_text(window, record, now)
                    )
                    view = ResetConfirmationView(self, int(user_id), key, event['id'])
                    if await self._send_user(user_id, message, view=view):
                        event['delivered'] = True
                        delivered += 1
                        await group.allowance_state.set(state)
                count = available_resets(payload)
                estimate = record.get('estimated_reset')
                effective = estimate if estimate and estimate > now else window.resets_at
                if (window.limit_id == 'codex' and window.duration_minutes == 10080
                        and window.remaining_percent <= 5 and count is not None and count > 0
                        and effective and effective-now > 4*86400 and not record.get('suggested')):
                    message = (f"Your weekly Codex allowance has **{window.remaining_percent}% remaining**. "
                               + reset_text(window, record, now)
                               + f" You have **{count} banked reset(s)**; consider using one in Codex if needed. "
                               "This bot will not use it for you.")
                    if await self._send_user(user_id, message):
                        record['suggested'] = True
                        delivered += 1
                        await group.allowance_state.set(state)
            count = available_resets(payload)
            previous = data.get('reset_observation', {})
            prior_count = previous.get('available_resets')
            save_baseline = True
            if count is not None and type(prior_count) is int and count > prior_count:
                message = f"Banked Codex resets increased from **{prior_count}** to **{count}**."
                if await self._send_user(user_id, message):
                    delivered += 1
                else:
                    save_baseline = False
            if save_baseline:
                await group.reset_observation.set({
                    'available_resets': count if count is not None else prior_count,
                    'windows': {key: {'used_percent': r['used_percent'], 'resets_at': r['resets_at']}
                                for key, r in state.items()},
                })
            await group.last_checked_at.set(now)
            return delivered

    @tasks.loop(minutes=15)
    async def notification_loop(self):
        for user_id, data in (await self.config.all_users()).items():
            try:
                await self.process_user(user_id, data)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Codex usage polling failed for user %s", user_id)

    @notification_loop.before_loop
    async def before_notification_loop(self):
        await self.bot.wait_until_red_ready()

    @commands.group(name="codex", invoke_without_command=True)
    async def codex(self, ctx):
        """Show your private live Codex allowance."""
        if not await self.config.user(ctx.author).connected():
            await self._private(
                ctx,
                "Your Codex account is not connected. "
                f"Use {ctx.clean_prefix}codex connect.",
            )
            return
        try:
            embed = await self.usage_embed(ctx.author.id)
        except CodexManagerError as exc:
            await self._private(ctx, f"Codex usage is unavailable: {exc}")
            return
        await self._private(ctx, embed=embed)

    @codex.command(name="connect")
    async def connect(self, ctx):
        """Privately link your ChatGPT account with a device code."""
        user_id = ctx.author.id
        if user_id in self._linking:
            await ctx.send("A Codex connection is already waiting for you.")
            return
        self._linking.add(user_id)
        server = None
        message = None
        try:
            if self._install_task and not self._install_task.done():
                await self._private(
                    ctx, "Codex is finishing its automatic setup. Try again shortly."
                )
                return
            server, request = await self.manager.begin_device_login(user_id)
            message = await self._private(
                ctx,
                content=(
                    "**Connect your Codex account**\n"
                    "1. Open the authorization page.\n"
                    f"2. Enter this one-time code: {request['userCode']}\n"
                    "3. Approve access.\n\nWaiting for ChatGPT..."
                ),
                view=CodexLinkView(request["verificationUrl"]),
            )
            if message is None:
                return
            result = await server.wait_for_login(request["loginId"])
            if not result.get("success"):
                raise CodexManagerError(
                    result.get("error") or "ChatGPT did not approve the link."
                )
            async with self.user_lock(user_id):
                await self.config.user(ctx.author).allowance_state.set({})
                await self.config.user(ctx.author).connected.set(True)
                await self.config.user(ctx.author).sent_alerts.set([])
                await self.config.user(ctx.author).reset_observation.set({})
                await self.config.user(ctx.author).sent_reset_suggestions.set([])
                self.stop_confirmations(user_id)
            await message.edit(
                content=(
                    "**Codex connected**\n"
                    "Run codex here or in a shared server to see live usage."
                ),
                view=None,
            )
        except CodexManagerError as exc:
            target = message.edit if message else None
            if target:
                await target(content=f"Codex linking failed: {exc}", view=None)
            else:
                await self._private(ctx, f"Codex linking failed: {exc}")
        finally:
            self._linking.discard(user_id)
            if server:
                await server.close()

    async def clear_alert_receipts(self, group):
        await group.sent_alerts.set([])
        data = await group.all()
        state = data.get('allowance_state', {})
        for record in state.values():
            record['alerted'] = []
        await group.allowance_state.set(state)

    @codex.command(name="alerts")
    async def alerts(self, ctx, *percentages: int):
        """Set used-percentage alerts, such as 50 75 95."""
        if not percentages:
            levels = await self.config.user(ctx.author).alert_levels()
            await self._private(
                ctx,
                "Current Codex usage alerts: "
                + ", ".join(f"{level}% used" for level in levels),
            )
            return
        try:
            levels = validate_alert_levels(percentages)
        except ValueError as exc:
            await ctx.send(str(exc))
            return
        group = self.config.user(ctx.author)
        async with self.user_lock(ctx.author.id):
            await group.alert_levels.set(list(levels))
            await self.clear_alert_receipts(group)
        await self._private(
            ctx,
            "Codex usage alerts set for "
            + ", ".join(f"{level}% used" for level in levels)
            + ".",
        )

    @codex.command(name="threshold")
    async def threshold(self, ctx, percent_remaining: int):
        """Set one legacy remaining-percentage warning threshold."""
        try:
            remaining = validate_alert_levels([percent_remaining])[0]
        except ValueError as exc:
            await ctx.send(str(exc))
            return
        used = max(1, 100 - remaining)
        group = self.config.user(ctx.author)
        async with self.user_lock(ctx.author.id):
            await group.alert_levels.set([used])
            await self.clear_alert_receipts(group)
        await self._private(
            ctx,
            f"Alert set for {used}% used ({remaining}% remaining). "
            f"Use {ctx.clean_prefix}codex alerts 50 75 95 for milestones.",
        )

    @codex.command(name="reminders")
    async def reminders(self, ctx, enabled: bool = None, percent_remaining: int = None):
        """Toggle daily low-allowance DMs: reminders true 10 (10% remaining)."""
        async with self.user_lock(ctx.author.id):
            group = self.config.user(ctx.author)
            if percent_remaining is not None and not 0 <= percent_remaining <= 100:
                await self._private(ctx, "Choose a remaining percentage from 0 through 100.")
                return
            if enabled is not None:
                await group.reminders_enabled.set(enabled)
            if percent_remaining is not None:
                await group.reminder_remaining.set(percent_remaining)
            data = await group.all()
        state = 'on' if data['reminders_enabled'] else 'off'
        await self._private(ctx, f"Daily Codex reminders: **{state}**, at **{data['reminder_remaining']}% remaining or less**. "
                            "At most once per 24 hours per allowance window; a qualifying threshold alert counts. "
                            "Pause stops all automatic DMs.")

    @codex.command(name="pause")
    async def pause(self, ctx):
        """Pause automatic allowance notifications."""
        async with self.user_lock(ctx.author.id):
            await self.config.user(ctx.author).enabled.set(False)
        await self._private(ctx, "Codex allowance notifications are paused.")

    @codex.command(name="resume")
    async def resume(self, ctx):
        """Resume automatic allowance notifications."""
        if not await self.config.user(ctx.author).connected():
            await ctx.send("Connect your Codex account first.")
            return
        async with self.user_lock(ctx.author.id):
            await self.config.user(ctx.author).enabled.set(True)
        await self._private(ctx, "Codex allowance notifications are enabled.")

    @codex.command(name="disconnect")
    async def disconnect(self, ctx, confirm: bool = False):
        """Revoke and delete your Codex connection."""
        if not confirm:
            await ctx.send(
                "Run this command again with true to disconnect Codex "
                "and delete its local credentials."
            )
            return
        async with self.user_lock(ctx.author.id):
            warning = ""
            try:
                await self.manager.logout(ctx.author.id)
            except CodexManagerError:
                warning = (
                    " Remote revocation could not be confirmed; disconnect the "
                    "app in ChatGPT Settings if needed."
                )
            await self.manager.remove_account(ctx.author.id)
            await self.config.user(ctx.author).clear()
            self.stop_confirmations(ctx.author.id)
        await self._private(
            ctx,
            "Your Codex connection and local data were deleted." + warning,
        )

    @codex.command(name="about")
    async def about(self, ctx):
        """Explain the live Codex usage connection."""
        await self._private(
            ctx,
            "This cog uses the official Codex device-code login and "
            "account/rateLimits/read to show live allowance windows. "
            "It does not read conversations, prompts, or API keys.",
        )

    @commands.group(name="codexset", invoke_without_command=True)
    @checks.is_owner()
    async def codexset(self, ctx):
        """Manage the bot's private Codex CLI installation."""
        version = await self.manager.version()
        await ctx.send(
            f"Managed Codex CLI: {version}"
            if version
            else "Managed Codex CLI is not installed."
        )

    @codexset.command(name="install")
    async def codexset_install(self, ctx):
        """Install or update the official Codex CLI."""
        message = await ctx.send("Installing the official Codex CLI...")
        try:
            version = await self.manager.install()
        except CodexManagerError as exc:
            await message.edit(content=f"Codex installation failed: {exc}")
            return
        await message.edit(content=f"Codex is installed: {version}")
