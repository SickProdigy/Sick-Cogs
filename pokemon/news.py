"""Eastern-time shiny events and opt-in, restart-persistent announcements."""
import asyncio
import logging
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import discord
from discord.ext import tasks

log = logging.getLogger("red.sick-cogs.Pokemon.news")
RELEASE_NOTES = {"1.5.0": "Shiny Weekend adds 4× shiny odds from Friday 5 PM through Sunday night (U.S. Eastern). Servers can subscribe to event and Pokémon update announcements."}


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


def event_description(status):
    if "start" not in status:
        return "Shiny Weekend is disabled. Normal shiny odds: **1/4,096**."
    boundary = status["end"] if status["active"] else status["start"]
    return ("**Shiny Weekend is live!** Shiny odds are **4× higher: 1/1,024**. Ends " if status["active"] else
            "Normal shiny odds: **1/4,096**. Next Shiny Weekend starts ") + f"<t:{int(boundary.timestamp())}:F>.\nEvery Friday at 5 PM through Monday at midnight, U.S. Eastern (daylight saving observed)."


def initial_state(version, policy, now=None):
    return {"version": version, "event": weekend_status(policy.get("shiny_weekend_enabled", False), now)["event"],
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
            status = weekend_status(policy.get("shiny_weekend_enabled", False), now)
            notices = []
            if state.get("event") != status["event"]:
                text = event_description(status) if status["active"] else "Shiny Weekend has ended. New wild encounters return to normal **1/4,096** shiny odds. Existing encounters keep their original shiny result."
                notices.append(("Shiny Weekend", text, "event", status["event"]))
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
