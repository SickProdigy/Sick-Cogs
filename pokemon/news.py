"""Eastern-time shiny events and opt-in, restart-persistent announcements."""
import asyncio
import logging
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import discord
from discord.ext import tasks

log = logging.getLogger("red.sick-cogs.Pokemon.news")
SHINY_DEFAULTS = {"weekend": 8, "holiday": 32}
SHINY_MULTIPLIERS = (1, 2, 4, 8, 16, 32, 64)
RELEASE_NOTES = {"1.5.21": "Retro menus now follow your region. Battles default to full color with shiny markers. Try poke battlestyle preview ds or choose gb, gbc, gba or ds.", "1.5.20": "Shiny Weekend now defaults to 8× and Shiny Holiday to 32×. Bot owners can adjust both. Check poke events for current odds and poke spawnstats for server totals.", "1.5.3": "Earned Kanto badges now show color and unearned badges appear as silhouettes. Collection party management now stays in one panel. Party changes refresh in place with the same page and sort; Back, Keep and Release return to your collection.", "1.5.1": "Enable automatic annual U.S. Shiny Holiday weeks with 8× wild shiny odds (1/512), automatic start/end, and server announcement notices.", "1.5.0": "Shiny Weekend adds 4× shiny odds from Friday 5 PM through Sunday night (U.S. Eastern). Servers can subscribe to event and Pokémon update announcements."}


def event_odds(policy, event):
    multiplier = policy.get(f"shiny_{event}_multiplier")
    if type(multiplier) is not int or multiplier not in SHINY_MULTIPLIERS:
        multiplier = SHINY_DEFAULTS[event]
    return 4096 // multiplier


def describe_odds(odds):
    return f"{4096 // odds}× (1/{odds:,})"


def weekend_status(enabled=False, now=None, odds=4096 // SHINY_DEFAULTS["weekend"]):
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
            "odds": odds if active else 4096, "start": start, "end": end}


def nth_weekday(year, month, weekday, occurrence):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (occurrence - 1))


def easter_sunday(year):
    """Gregorian Easter using the Oudin algorithm published by USNO."""
    century = year // 100
    golden = year % 19
    correction = int((century - 17) / 25)
    epact = (century - century // 4 - (century - correction) // 3 + 19 * golden + 15) % 30
    epact -= (epact // 28) * (1 - (epact // 28) * (29 // (epact + 1)) * ((21 - golden) // 11))
    weekday = (year + year // 4 + epact + 2 - century + century // 4) % 7
    offset = epact - weekday
    month = 3 + (offset + 40) // 44
    return date(year, month, offset + 28 - 31 * (month // 4))


@lru_cache(maxsize=8)
def us_holidays(year):
    """Recurring federal holidays plus three popular U.S. celebrations.

    Use actual holiday dates, not substitute federal employee days off.
    Federal rules: https://www.opm.gov/frequently-asked-questions/pay-and-leave-faq/pay-administration/what-are-federal-holidays/
    Easter: https://aa.usno.navy.mil/faq/easter
    """
    last_may = date(year, 5, 31)
    return tuple(sorted((
        (date(year, 1, 1), "New Year's Day"),
        (nth_weekday(year, 1, 0, 3), "Martin Luther King Jr. Day"),
        (date(year, 2, 14), "Valentine's Day"),
        (nth_weekday(year, 2, 0, 3), "Presidents Day"),
        (easter_sunday(year), "Easter"),
        (last_may - timedelta(days=last_may.weekday()), "Memorial Day"),
        (date(year, 6, 19), "Juneteenth"),
        (date(year, 7, 4), "Independence Day"),
        (nth_weekday(year, 9, 0, 1), "Labor Day"),
        (nth_weekday(year, 10, 0, 2), "Columbus Day / Indigenous Peoples' Day"),
        (date(year, 10, 31), "Halloween"),
        (date(year, 11, 11), "Veterans Day"),
        (nth_weekday(year, 11, 3, 4), "Thanksgiving"),
        (date(year, 12, 25), "Christmas Day"),
    )))


def holiday_window(day):
    """Seven Eastern calendar days centered on a holiday."""
    zone = ZoneInfo("America/New_York")
    return (datetime.combine(day - timedelta(days=3), time(), zone),
            datetime.combine(day + timedelta(days=4), time(), zone))


@lru_cache(maxsize=8)
def holiday_periods(year):
    """Merge touching holiday weeks, including Christmas into New Year."""
    windows = sorted(((*holiday_window(day), name) for y in range(year - 1, year + 2)
                      for day, name in us_holidays(y)), key=lambda window: window[0])
    merged = []
    for start, end, name in windows:
        if merged and start <= merged[-1][1]:
            previous_start, previous_end, names = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end), names + (name,))
        else:
            merged.append((start, end, (name,)))
    return tuple(merged)


def shiny_status(policy, now=None):
    now = now or datetime.now(timezone.utc)
    holiday_enabled = policy.get("shiny_holiday_enabled", False)
    holiday_odds = event_odds(policy, "holiday")
    upcoming = None
    if holiday_enabled:
        local = now.astimezone(ZoneInfo("America/New_York"))
        for start, end, names in holiday_periods(local.year):
            if start <= now < end:
                return {"active": True, "event": "holiday:" + start.date().isoformat(), "odds": holiday_odds,
                        "holiday": ", ".join(names), "start": start, "end": end}
            if now < start:
                upcoming = (", ".join(names), start, end)
                break
    status = weekend_status(policy.get("shiny_weekend_enabled", False), now, event_odds(policy, "weekend"))
    status["holiday_enabled"] = holiday_enabled
    if upcoming:
        status["upcoming_holiday"] = upcoming
        status["holiday_odds"] = holiday_odds
    return status


def event_description(status):
    if status.get("holiday"):
        return (f"**Shiny Holiday is live: {status['holiday']}!** Shiny odds are **{describe_odds(status['odds'])}**. "
                f"Ends <t:{int(status['end'].timestamp())}:F>.\n"
                "Holiday and weekend bonuses do not stack. Holiday odds apply.")
    if "start" not in status:
        text = "Shiny Weekend is disabled. Normal shiny odds: **1/4,096**."
    else:
        boundary = status["end"] if status["active"] else status["start"]
        text = ((f"**Shiny Weekend is live!** Shiny odds are **{describe_odds(status['odds'])}**. Ends " if status["active"] else
                 "Normal shiny odds: **1/4,096**. Next Shiny Weekend starts ") +
                f"<t:{int(boundary.timestamp())}:F>.\nEvery Friday at 5 PM through Monday at midnight, U.S. Eastern (daylight saving observed).")
    if status.get("upcoming_holiday"):
        holiday, start, end = status["upcoming_holiday"]
        text += (f"\nNext automatic Shiny Holiday ({holiday}): **{describe_odds(status['holiday_odds'])}**, "
                 f"<t:{int(start.timestamp())}:F> to <t:{int(end.timestamp())}:F>.")
    if not status.get("holiday_enabled"):
        text += "\nAutomatic U.S. Shiny Holidays are disabled."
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
