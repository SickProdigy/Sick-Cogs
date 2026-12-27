import json
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pokemon.gyms import selected_area
from pokemon.news import shiny_status
from pokemon.pokemon import GLOBAL, GUILD, Pokemon, record_spawn, spawn_summary
from pokemon.tests.test_cog import StoredValue
from pokemon.tests.test_news import at


class SpawnStatsTests(unittest.IsolatedAsyncioTestCase):
    def test_window_rollover_and_reload(self):
        policy = dict(shiny_weekend_enabled=True, shiny_holiday_enabled=True)
        weekend = shiny_status(policy, at("2026-12-19T12:00:00"))
        holiday = shiny_status(policy, at("2026-12-26T12:00:00"))
        next_weekend = shiny_status(policy, at("2027-01-09T12:00:00"))
        stats = {}
        record_spawn(stats, weekend, True, 100)
        record_spawn(stats, holiday, False, 200)
        stats = json.loads(json.dumps(stats))
        record_spawn(stats, holiday, True, 300)
        text = spawn_summary(stats, holiday)
        self.assertIn("**Server total** · 3 wild · 2 shiny (66.67%)", text)
        self.assertIn("**This holiday** · 2 wild · 1 shiny (50.00%)", text)
        self.assertIn("**Weekend** · 1 wild · 1 shiny", text)
        self.assertIn("<t:100:f>", text)
        self.assertIn("**This weekend** · 0 wild", spawn_summary(stats, next_weekend))
        record_spawn(stats, next_weekend, False, 400)
        record_spawn(stats, weekend, False, 401)  # late delivery cannot reset the current window
        text = spawn_summary(stats, next_weekend)
        self.assertIn("**This weekend** · 1 wild · 0 shiny", text)
        self.assertIn("**Weekend** · 3 wild · 1 shiny", text)

    async def test_only_automatic_deliveries_in_this_guild_count(self):
        stats = {1: {}, 2: {}}

        @asynccontextmanager
        async def edit(guild):
            yield stats[guild.id]

        def section(guild):
            return SimpleNamespace(all=AsyncMock(return_value=dict(GUILD)),
                spawn_stats=SimpleNamespace(all=lambda: edit(guild)),
                activity=StoredValue(0), threshold=StoredValue(0),
                last_spawn_at=StoredValue(None), next_spawn_at=StoredValue(None))

        cog = Pokemon.__new__(Pokemon)
        cog.config = SimpleNamespace(guild=section, next_encounter=StoredValue(1),
                                     all=AsyncMock(return_value=dict(GLOBAL)))
        cog.activity = {}
        cog.spawn_area = AsyncMock(return_value=("kanto", selected_area({}, (10, 10))))
        cog.rendered_open_encounter = AsyncMock(return_value=(None, []))
        cog.put_encounter = AsyncMock()
        channel = SimpleNamespace(id=10, guild=SimpleNamespace(id=1),
                                  send=AsyncMock(return_value=SimpleNamespace(id=42)))
        with patch("pokemon.pokemon.encounter_shiny", side_effect=[True, False, True, True]):
            await cog.spawn(channel)
            await cog.spawn(channel)
            await cog.spawn(channel, automatic=False)
            await cog.spawn(channel, automatic=False, force_shiny=True)
            channel.send.side_effect = RuntimeError("failed post")
            with self.assertRaises(RuntimeError):
                await cog.spawn(channel)
        self.assertEqual(stats[1]["normal"], {"total": 2, "shiny": 1})
        self.assertEqual(stats[2], {})
        cog.config.guild = lambda guild: SimpleNamespace(
            spawn_stats=SimpleNamespace(all=AsyncMock(return_value=stats[guild.id])))
        ctx = SimpleNamespace(guild=SimpleNamespace(id=2), send=AsyncMock())
        await Pokemon.pokemon_spawnstats.callback(cog, ctx)
        self.assertIn("first automatic spawn", ctx.send.await_args.args[0])
        ctx.guild = channel.guild
        await Pokemon.pokemon_spawnstats.callback(cog, ctx)
        self.assertIn("**Normal** · 2 wild · 1 shiny", ctx.send.await_args.args[0])
