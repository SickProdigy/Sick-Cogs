import asyncio
import copy
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pokemon.news import PokemonNews, initial_state, weekend_status
from pokemon.pokemon import encounter_shiny


def at(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


class WeekendTests(unittest.TestCase):
    def test_exact_winter_boundaries_and_next_week(self):
        self.assertFalse(weekend_status(True, at('2026-12-18T21:59:59'))['active'])
        self.assertTrue(weekend_status(True, at('2026-12-18T22:00:00'))['active'])
        self.assertTrue(weekend_status(True, at('2026-12-21T04:59:59'))['active'])
        after = weekend_status(True, at('2026-12-21T05:00:00'))
        self.assertFalse(after['active'])
        self.assertEqual(after['start'].day, 25)

    def test_dst_transitions_and_summer_start(self):
        for date, hours in [('2026-03-07T00:00:00', 54), ('2026-10-31T00:00:00', 56)]:
            status = weekend_status(True, at(date))
            self.assertEqual((status['end'].timestamp()-status['start'].timestamp())/3600, hours)
        self.assertTrue(weekend_status(True, at('2026-07-03T21:00:00'))['active'])

    def test_disabled_and_custom_roll(self):
        self.assertEqual(weekend_status(False)['odds'], 4096)
        limits = []
        rng = SimpleNamespace(randrange=lambda limit: limits.append(limit) or 0)
        self.assertTrue(encounter_shiny(rng, 1024))
        self.assertTrue(encounter_shiny(rng))
        self.assertEqual(limits, [1024, 4096])


class Value:
    def __init__(self, data): self.data = data
    async def set(self, value): self.data['announcement_state'] = copy.deepcopy(value)


class NewsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.policy = {'shiny_weekend_enabled': True, 'pokemon_news_sequence': 0, 'pokemon_news_queue': []}
        self.before = at('2026-12-18T20:00:00')
        self.during = at('2026-12-18T23:00:00')
        self.after = at('2026-12-21T06:00:00')
        self.data = {'announcement_channel_id': 10, 'announcement_state': initial_state('1.5.0', self.policy, self.before)}
        section = SimpleNamespace(all=AsyncMock(side_effect=lambda: copy.deepcopy(self.data)), announcement_state=Value(self.data))
        self.channel = SimpleNamespace(guild=SimpleNamespace(id=1), send=AsyncMock(), permissions_for=lambda _: SimpleNamespace(view_channel=True, send_messages=True, embed_links=True))
        self.guild = SimpleNamespace(id=1, me=object(), get_channel=lambda _: self.channel)
        self.cog = PokemonNews()
        self.cog.__version__ = '1.5.0'
        self.cog.config = SimpleNamespace(guild=lambda _: section)
        lock = asyncio.Lock()
        self.cog.lock = lambda _: lock

    async def test_start_end_and_reload_do_not_duplicate(self):
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        self.assertEqual(self.channel.send.await_count, 1)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.after)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.after)
        self.assertEqual(self.channel.send.await_count, 2)
        self.assertIsNone(self.data['announcement_state']['event'])

    async def test_failure_retries_without_advancing_marker(self):
        self.channel.send.side_effect = RuntimeError('offline')
        with self.assertRaises(RuntimeError):
            await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        self.assertIsNone(self.data['announcement_state']['event'])
        self.channel.send.side_effect = None
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        self.assertIsNotNone(self.data['announcement_state']['event'])

    async def test_missed_window_and_new_subscription_skip_backlog(self):
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.after)
        self.channel.send.assert_not_awaited()
        self.policy.update(pokemon_news_sequence=2, pokemon_news_queue=[{'id': 2, 'message': 'old'}])
        self.data['announcement_state'] = {}
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        self.channel.send.assert_not_awaited()

    async def test_version_and_ordered_owner_posts_are_sent_once(self):
        self.data['announcement_state']['version'] = '1.4.49'
        self.policy['pokemon_news_queue'] = [{'id': n, 'message': f'Update {n} @everyone'} for n in range(1, 5)]
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.before)
        self.assertEqual(self.channel.send.await_count, 4)
        self.assertEqual(self.data['announcement_state']['cursor'], 3)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.before)
        self.assertEqual(self.channel.send.await_count, 5)
        for call in self.channel.send.await_args_list:
            self.assertFalse(call.kwargs['allowed_mentions'].everyone)

    async def test_unsubscribed_and_missing_permissions_send_nothing(self):
        self.data['announcement_channel_id'] = None
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        self.data['announcement_channel_id'] = 10
        self.channel.permissions_for = lambda _: SimpleNamespace(view_channel=False)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        self.channel.send.assert_not_awaited()

    async def test_one_failed_guild_does_not_stop_other_deliveries(self):
        second = SimpleNamespace(id=2)
        self.cog.config.all = AsyncMock(return_value=self.policy)
        self.cog.config.all_guilds = AsyncMock(return_value={1: self.data, 2: self.data})
        self.cog.bot = SimpleNamespace(get_guild=lambda gid: self.guild if gid == 1 else second,
                                      cog_disabled_in_guild=AsyncMock(return_value=False))
        self.cog.deliver_pokemon_news = AsyncMock(side_effect=[RuntimeError('offline'), None])
        await PokemonNews.pokemon_news_loop.coro(self.cog)
        self.assertEqual(self.cog.deliver_pokemon_news.await_count, 2)

    async def test_disabling_event_during_weekend_announces_normal_odds(self):
        self.data['announcement_state'] = initial_state('1.5.0', self.policy, self.during)
        self.policy['shiny_weekend_enabled'] = False
        await self.cog.deliver_pokemon_news(self.guild, self.policy, self.during)
        self.assertIn('1/4,096', self.channel.send.await_args.kwargs['embed'].description)
        self.assertIsNone(self.data['announcement_state']['event'])
