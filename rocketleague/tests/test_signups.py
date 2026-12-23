import asyncio
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from rocketleague.api import StartGGClient, StartGGError
from rocketleague.rocketleague import RocketLeague
from rocketleague.signups import filters, open_signups, signup_embed


def tournament(**overrides):
    return StartGGClient._parse_tournament({
        "id": 1, "name": "Community Cup", "slug": "tournament/community-cup",
        "isRegistrationOpen": True, "countryCode": "US", "isOnline": True,
        "startAt": 300, "registrationClosesAt": 250,
        "events": [
            {"id": 11, "name": "Doubles", "state": "CREATED", "numEntrants": 5,
             "teamRosterSize": {"minPlayers": 2}},
            {"id": 12, "name": "Standard", "state": "CREATED", "entrantSizeMin": 3},
        ],
        **overrides,
    })


class SignupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = dict(signup_channel=10, signup_region="all", signup_format="all",
                             signup_posted={}, signup_last_sent=None, signup_capacities={})
        self.channel = SimpleNamespace(send=AsyncMock(), id=10, mention="#test",
                                       permissions_for=lambda _: SimpleNamespace(send_messages=True, embed_links=True))
        self.guild = SimpleNamespace(id=42, me=object(), get_channel=lambda _: self.channel)
        self.cog = RocketLeague.__new__(RocketLeague)
        self.cog._signup_guild_locks = {}
        self.cog._signup_lock = asyncio.Lock()
        self.cog._signup_refresh_at = 0
        class Settings:
            def __await__(inner):
                return inner.__aenter__().__await__()

            async def __aenter__(inner):
                return self.settings

            async def __aexit__(inner, *args):
                pass

        self.section = SimpleNamespace(
            all=Settings,
            signup_posted=SimpleNamespace(set=AsyncMock(side_effect=lambda value: self.settings.update(signup_posted=value))),
        )
        self.cog.config = SimpleNamespace(guild=lambda _: self.section)

    async def test_paginated_discovery_deduplicates_community_tournaments(self):
        client = StartGGClient(None, "synthetic")
        client._rocket_league_game_id = 10
        node = {"id": 3, "name": "Community Cup", "events": [{"id": 42}]}
        client._query = AsyncMock(side_effect=[
            {"tournaments": {"nodes": nodes, "pageInfo": {"totalPages": 2}}}
            for nodes in ([node], [node, dict(node, id=4), dict(node, id=5, events=[])])
        ])
        self.assertEqual([t.id for t in await client.discover_tournaments()], [3, 4])
        self.assertEqual(client._query.await_args.args[1], {"games": [10], "page": 2})

    def test_filter_by_event_and_capacity(self):
        sample = tournament()
        items = open_signups([sample], now=100, region="na", team_format="2v2", capacities={"11": 8})
        self.assertEqual(len(items), 1)
        details = signup_embed(items).fields[0].value
        for text in ("2v2", "5 registered", "3 slots left", "closes <t:250:R>", "/community-cup/register"):
            self.assertIn(text, details)
        self.assertFalse(open_signups([sample], now=100, team_format="2v2", capacities={"11": 5}))
        self.assertFalse(open_signups([sample], now=100, region="eu"))
        self.assertEqual(filters("US", "3V3"), ("us", "3v3"))
        self.assertFalse(open_signups([tournament(countryCode=None)], now=100, region="na"))
        self.assertEqual(len(open_signups([sample], now=100, region="online")), 2)
        self.assertFalse(open_signups([sample], now=100, region="lan"))
        for region, title in (("na", "[NA] Winter Cup"), ("eu", "Europe Open"),
                              ("mena", "Middle East & North Africa League")):
            tagged = tournament(countryCode=None, name=title)
            self.assertEqual(len(open_signups([tagged], now=100, region=region)), 2)
            self.assertFalse(open_signups([tagged], now=100, region="oce"))
        with self.assertRaises(ValueError):
            filters("all", "doubles")

    def test_hide_closed_past_and_unverified_registrations(self):
        for sample in (tournament(isRegistrationOpen=False), tournament(isRegistrationOpen=None),
                       tournament(state="COMPLETED"), tournament(startAt=99),
                       tournament(eventRegistrationClosesAt=100), tournament(slug="tournament/foo?redirect"),
                       tournament(events=[{"id": 42, "state":"ACTIVE"}])):
            self.assertFalse(open_signups([sample], now=100))

    async def test_concurrent_browsing_and_polling_share_one_request(self):
        client = SimpleNamespace(discover_tournaments=AsyncMock(return_value=[tournament()]))
        self.cog.get_client = AsyncMock(return_value=client)
        await asyncio.gather(self.cog._discover_signups(), self.cog._discover_signups())
        client.discover_tournaments.assert_awaited_once()
        self.cog._signup_refresh_at = 0
        client.discover_tournaments.side_effect = StartGGError("failure")
        for _ in range(2):
            with self.assertRaises(StartGGError):
                await self.cog._discover_signups()
        self.assertEqual(client.discover_tournaments.await_count, 2)

    async def test_refresh_interval(self):
        self.assertEqual(RocketLeague.signup_loop.hours, 12)
        client = SimpleNamespace(discover_tournaments=AsyncMock(return_value=[]))
        self.cog.get_client = AsyncMock(return_value=client)
        with patch("rocketleague.rocketleague.time") as clock:
            clock.monotonic.side_effect = [0, 43199, 43200]
            for expected in (1, 1, 2):
                await self.cog._discover_signups()
                self.assertEqual(client.discover_tournaments.await_count, expected)

    async def test_daily_limit_and_rolling_week(self):
        boundary = 100 + 7 * 86400
        samples = [
            tournament(startAt=boundary, registrationClosesAt=boundary - 1,
                       events=[{"id": i, "numEntrants": 0} for i in range(11, 17)]),
            tournament(startAt=boundary + 1, registrationClosesAt=boundary, events=[{"id": 17}]),
        ]
        self.assertEqual(len(open_signups(samples, now=100)), 7)
        with patch("rocketleague.rocketleague.time.time", return_value=100) as now:
            await self.cog._announce_signups(self.guild, samples)
            first = self.channel.send.await_args.kwargs["embed"]
            self.assertEqual(len(first.fields), 5)
            self.assertIn("0 registered", first.fields[0].value)
            self.assertIn("6 open events", first.description)
            self.assertEqual(len(self.settings["signup_posted"]), 5)
            self.cog._signup_guild_locks = {}
            now.return_value += 86399
            await self.cog._announce_signups(self.guild, samples)
            self.channel.send.assert_awaited_once()
            now.return_value += 1
            await self.cog._announce_signups(self.guild, samples)
            second = self.channel.send.await_args.kwargs["embed"]
            self.assertEqual(len(second.fields), 2)
            self.assertIn("ID 16", second.fields[0].value)
            self.assertIn("ID 17", second.fields[1].value)
            now.return_value += 86400
            await self.cog._announce_signups(self.guild, samples)
            self.assertEqual(self.channel.send.await_count, 2)

    async def test_delivery_retry_reload_and_disable(self):
        async def poll(sample):
            await self.cog._announce_signups(self.guild, [sample])

        with patch("rocketleague.rocketleague.time.time", return_value=100):
            await poll(tournament(isRegistrationOpen=False))
            self.channel.send.assert_not_awaited()
            self.channel.send.side_effect = discord.Forbidden(Mock(status=403, reason="Forbidden"), "denied")
            with self.assertRaises(discord.Forbidden):
                await poll(tournament())
            self.assertEqual(self.settings["signup_posted"], {})
            self.channel.send.side_effect = None
            await asyncio.gather(poll(tournament()), poll(tournament()))
            self.assertEqual(self.channel.send.await_count, 2)
            self.assertEqual(self.settings["signup_posted"], {"11":300,"12":300})
            self.cog._signup_guild_locks = {}
            await poll(tournament())
            self.settings.update(signup_channel=None, signup_posted={})
            await poll(tournament())
            self.assertEqual(self.channel.send.await_count, 2)

    async def test_admin_config_and_public_command(self):
        @asynccontextmanager
        async def settings():
            yield self.settings

        ctx = SimpleNamespace(guild=self.guild, typing=Mock(return_value=settings()), send=AsyncMock())
        self.cog._discover_signups = AsyncMock(return_value=[tournament()])
        with patch("rocketleague.rocketleague.time.time", return_value=100):
            await RocketLeague.signup_channel.callback(self.cog, ctx, self.channel, "NA", "3v3")
        self.channel.send.assert_awaited_once()
        self.assertEqual(self.settings["signup_region"], "na")
        ctx.typing.return_value = settings()
        with patch("rocketleague.rocketleague.time.time", return_value=100):
            await RocketLeague.tournament_signups.callback(self.cog, ctx)
        fields = ctx.send.await_args.kwargs["embed"].fields
        self.assertEqual(len(fields), 1)
        self.assertIn("3v3", fields[0].value)
