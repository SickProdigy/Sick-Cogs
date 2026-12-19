"""Eastern-time shiny events and opt-in, restart-persistent announcements."""
import asyncio
import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import discord
from discord.ext import tasks

log = logging.getLogger("red.sick-cogs.Pokemon.news")
RELEASE_NOTES = {"1.5.1": "Schedule a seven-day Shiny Holiday centered on a chosen date with 8× wild shiny odds (1/512), automatic expiry, and server announcement notices.", "1.5.0": "Shiny Weekend adds 4× shiny odds from Friday 5 PM through Sunday night (U.S. Eastern). Servers can subscribe to event and Pokémon update announcements."}


def weekend_status(enabled=False, now=None):
    now = now or datetime.now(timezone.utc)
    if not enabled:
        return {"active": False, "event": None, "odds": 4096}
    local = now.astimezone(ZoneInfo("America/New_York"))
    friday = local.date() - timedelta(days=(local.weekday() - 4) % 7)
    start = datetime.combine(friday, time(17), local.tzinfo)
    end = datetime.combine(friday + timedelta(days=3), time(), local.tzinfo)
    if local >= end:
        start += timedelta(days=7)
        end += timedelta(days=7)
    active = start <= local < end
    return {"active": active, "event": start.date().isoformat() if active else None,
            "odds": 1024 if active else 4096, "start": start, "end": end}


def holiday_window(holiday_date):
    """Seven Eastern calendar days centered on an ISO holiday date."""
    day = date.fromisoformat(holiday_date)
    if day.isoformat() != holiday_date:
        raise ValueError("Use YYYY-MM-DD")
    zone = ZoneInfo("America/New_York")
    return (datetime.combine(day - timedelta(days=3), time(), zone),
            datetime.combine(day + timedelta(days=4), time(), zone))


def shiny_status(policy, now=None):
    now = now or datetime.now(timezone.utc)
    holiday = policy.get("shiny_holiday_date")
    if holiday:
        start, end = holiday_window(holiday)
        if start <= now < end:
            return {"active": True, "event": "holiday:" + holiday, "odds": 512,
                    "holiday": holiday, "start": start, "end": end}
    status = weekend_status(policy.get("shiny_weekend_enabled", False), now)
    if holiday and now < start:
        status["upcoming_holiday"] = (holiday, start, end)
    return status


def event_description(status):
    if status.get("holiday"):
        return ("**Shiny Holiday is live!** Shiny odds are **8× higher: 1/512**. "
                f"Ends <t:{int(status['end'].timestamp())}:F>.\n"
                "The holiday bonus replaces the weekend bonus; they do not stack.")
    if "start" not in status:
        text = "Shiny Weekend is disabled. Normal shiny odds: **1/4,096**."
    else:
        boundary = status["end"] if status["active"] else status["start"]
        text = (("**Shiny Weekend is live!** Shiny odds are **4× higher: 1/1,024**. Ends " if status["active"] else
                 "Normal shiny odds: **1/4,096**. Next Shiny Weekend starts ") +
                f"<t:{int(boundary.timestamp())}:F>.\nEvery Friday at 5 PM through Monday at midnight, U.S. Eastern (daylight saving observed).")
    if status.get("upcoming_holiday"):
        holiday, start, end = status["upcoming_holiday"]
        text += (f"\nScheduled Shiny Holiday ({holiday}): **8× odds, 1/512**, "
                 f"<t:{int(start.timestamp())}:F> to <t:{int(end.timestamp())}:F>.")
    return text


def initial_state(version, policy, now=None):
    return {"version": version, "event": shiny_status(policy, now)["event"],
            "cursor": max([policy.get("pokemon_news_sequence", 0)] + [post["id"] for post in policy.get("pokemon_news_queue", [])])}


class PokemonNews:
    async def deliver_pokemon_news(self, guild, policy, now=None):
        async with self.lock(("pokemon-news", guild.id)):
            section = self.config.guild(guild)
            conf = await section.all()
            if not conf.get("announcement_channel_id"):
                return
            channel = guild.get_channel(conf["announcement_channel_id"])
            if channel is None or channel.guild.id != guild.id:
                return
            permissions = channel.permissions_for(guild.me)
            if not (permissions.view_channel and permissions.send_messages and permissions.embed_links):
                return
            state = dict(conf.get("announcement_state") or {})
            if not state:
                await section.announcement_state.set(initial_state(self.__version__, policy, now))
                return
            status = shiny_status(policy, now)
            notices = []
            if state.get("event") != status["event"]:
                was_holiday = str(state.get("event") or "").startswith("holiday:")
                title = "Shiny Holiday" if status.get("holiday") or was_holiday else "Shiny Weekend"
                if status.get("holiday"):
                    text = event_description(status)
                elif was_holiday:
                    text = "Shiny Holiday has ended. " + event_description(status)
                elif status["active"]:
                    text = event_description(status)
                else:
                    text = "Shiny Weekend has ended. New wild encounters return to normal **1/4,096** shiny odds. Existing encounters keep their original shiny result."
                notices.append((title, text, "event", status["event"]))
            if state.get("version") != self.__version__:
                notices.append((f"Pokémon update · {self.__version__}", RELEASE_NOTES.get(self.__version__, "The Pokémon cog has been updated. Use the Pokémon help command to explore its commands."), "version", self.__version__))
            for post in [p for p in policy.get("pokemon_news_queue", []) if p["id"] > state.get("cursor", 0)][:3]:
                notices.append(("Pokémon news", post["message"], "cursor", post["id"]))
            for title, description, key, value in notices:
                await asyncio.wait_for(channel.send(embed=discord.Embed(title=title, description=description, color=0xF4CC42), allowed_mentions=discord.AllowedMentions.none()), timeout=15)
                state[key] = value
                await section.announcement_state.set(dict(state))

    @tasks.loop(seconds=60)
    async def pokemon_news_loop(self):
        policy = await self.config.all()
        for guild_id, conf in (await self.config.all_guilds()).items():
            if not conf.get("announcement_channel_id"):
                continue
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                continue
            try:
                if await self.bot.cog_disabled_in_guild(self, guild):
                    continue
                await self.deliver_pokemon_news(guild, policy)
            except Exception:
                # Isolate unavailable channels; retain markers for the next tick.
                log.debug("Pokémon announcement delivery failed for guild %s", guild_id, exc_info=True)

    @pokemon_news_loop.before_loop
    async def before_pokemon_news_loop(self):
        await self.bot.wait_until_red_ready()
