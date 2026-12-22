"""Public start.gg Rocket League registration listings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import discord

from .api import RLCSTournament, RLCSEvent

PAGE_SIZE = 5
REGIONS = {
    "na": "US CA MX",
    "eu": "AL AD AT BE BA BG HR CY CZ DK EE FI FR DE GR HU IS IE IT LV LI LT LU MT MD MC ME NL MK NO PL PT RO RS SK SI ES SE CH UA GB",
    "sam": "AR BO BR CL CO EC GY PY PE SR UY VE",
    "oce": "AU NZ FJ PG",
    "mena": "AE BH DZ EG IL IQ IR JO KW LB LY MA OM QA SA TN TR YE",
    "apac": "BD BN BT CN HK ID IN JP KH KR LA LK MM MN MO MY NP PH PK SG TH TW VN",
    "ssa": "AO BW CM ET GH KE MG MZ NA NG RW SN TZ UG ZA ZM ZW",
}
REGION_NAMES = {
    "na": "north america", "eu": "europe", "sam": "south america",
    "oce": "oceania", "apac": "asia pacific", "ssa": "sub saharan africa",
    "mena": "middle east and north africa",
}
FORMATS = {"all", "1v1", "2v2", "3v3", "4v4"}
REGION_HELP = "all, online, lan, na, eu, sam, oce, mena, apac, ssa, or a country like US"


def filters(region: str, team_format: str) -> tuple[str, str]:
    region = region.lower()
    team_format = team_format.lower()
    if region not in {"all", "online", "lan", *REGIONS} and not re.fullmatch("[a-z]{2}", region):
        raise ValueError(f"Choose a region: {REGION_HELP}.")
    if team_format not in FORMATS:
        raise ValueError("Choose all, 1v1, 2v2, 3v3 or 4v4.")
    return region, team_format


@dataclass(frozen=True)
class Signup:
    tournament: RLCSTournament
    event: RLCSEvent
    start: int
    capacity: Optional[int]

    @property
    def key(self) -> str:
        return str(self.event.id)

    @property
    def online(self) -> bool:
        return self.tournament.is_online if self.event.is_online is None else self.event.is_online

    @property
    def region_tag(self) -> str:
        # Many online tournaments only identify their region in the title.
        for title in (self.event.name, self.tournament.name):
            words = re.sub("[^a-z]+", " ", title.casefold().replace("&", " and ")).split()
            for code, name in REGION_NAMES.items():
                if code in words or f" {name} " in f" {' '.join(words)} ":
                    return code
        return ""

    def matches(self, region: str, team_format: str) -> bool:
        if team_format != "all" and self.event.entrant_size_min != int(team_format[0]):
            return False
        if region == "all":
            return True
        if region in {"online", "lan"}:
            return self.online == (region == "online")
        if region in REGIONS and self.region_tag:
            return region == self.region_tag
        country = (self.tournament.country or "").upper()
        return country in REGIONS.get(region, region.upper()).split()


def open_signups(tournaments, *, now, region="all", team_format="all", capacities=None):
    matches = {}
    for tournament in tournaments:
        if tournament.registration_open is not True or tournament.tournament_state == 3:
            continue
        if not re.fullmatch(r"tournament/[A-Za-z0-9_-]{1,200}", tournament.slug):
            continue
        if any(date and date <= now for date in (tournament.end_at, tournament.registration_closes_at)):
            continue
        for event in tournament.events:
            start = event.start_at or tournament.start_at
            if not start or start <= now or event.state in (2, 3):
                continue
            capacity = (capacities or {}).get(str(event.id))
            if capacity and event.entrants is not None and event.entrants >= capacity:
                continue
            signup = Signup(tournament, event, start, capacity)
            if signup.matches(region, team_format):
                matches[signup.key] = signup
    return sorted(matches.values(), key=lambda item: (item.start, item.key))


def signup_embed(items, *, page=1, announcement=False):
    title = "New Rocket League signups" if announcement else "Open Rocket League signups"
    embed = discord.Embed(title=title, color=discord.Color.blue())
    start = (page - 1) * PAGE_SIZE
    for item in items[start:start + PAGE_SIZE]:
        event, tournament = item.event, item.tournament
        name = tournament.name
        if event.name.casefold() != name.casefold():
            name += f" · {event.name}"
        size = event.entrant_size_min
        facts = ["Online" if item.online else "LAN"]
        if item.region_tag:
            facts.append(item.region_tag.upper())
        elif tournament.country:
            facts.append(tournament.country)
        if size:
            facts.append(f"{size}v{size}")
        if event.entrants is not None:
            facts.append(f"{event.entrants} registered")
            if item.capacity:
                facts.append(f"{item.capacity - event.entrants} slots left (server cap)")
        deadline = tournament.registration_closes_at
        timing = f"Starts <t:{item.start}:f>"
        if deadline:
            timing += f" · Registration closes <t:{deadline}:R>"
        lines = [
            " · ".join(facts), timing,
            f"[Register on start.gg]({tournament.url}/register) · [Details]({tournament.url}) · ID {event.id}",
        ]
        embed.add_field(name=discord.utils.escape_markdown(name)[:256], value="\n".join(lines), inline=False)
    if announcement and len(items) > PAGE_SIZE:
        embed.description = f"{len(items)} open events. Browse the full list with `rl tournaments open`."
    footer = "start.gg • Check organizer eligibility and availability before entering"
    if not announcement:
        footer += f" • Page {page}/{(len(items) + PAGE_SIZE - 1) // PAGE_SIZE}"
    embed.set_footer(text=footer)
    return embed
