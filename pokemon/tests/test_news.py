import asyncio
import copy
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pokemon.news import PokemonNews, event_description, holiday_window, initial_state, shiny_status, weekend_status
from pokemon.pokemon import Pokemon, encounter_shiny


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


class HolidayTests(unittest.TestCase):
    def test_seven_days_centered_on_holiday_and_exclusive_end(self):
        policy = {"shiny_holiday_date": "2026-12-25", "shiny_weekend_enabled": True}
        start, end = holiday_window("2026-12-25")
        self.assertEqual(start.isoformat(), "2026-12-22T00:00:00-05:00")
        self.assertEqual(end.isoformat(), "2026-12-29T00:00:00-05:00")
        for stamp, odds in [("2026-12-22T04:59:59", 4096), ("2026-12-22T05:00:00", 512),
                            ("2026-12-26T23:00:00", 512), ("2026-12-29T04:59:59", 512),
                            ("2026-12-29T05:00:00", 4096)]:
            with self.subTest(stamp=stamp):
                self.assertEqual(shiny_status(policy, at(stamp))["odds"], odds)

    def test_holiday_works_without_weekends_and_resumes_active_weekend(self):
        policy = {"shiny_holiday_date": "2026-12-22", "shiny_weekend_enabled": False}
        self.assertEqual(shiny_status(policy, at("2026-12-25T23:00:00"))["odds"], 512)
        self.assertEqual(shiny_status(policy, at("2026-12-26T05:00:00"))["odds"], 4096)
        policy["shiny_weekend_enabled"] = True
        self.assertEqual(shiny_status(policy, at("2026-12-26T05:00:00"))["odds"], 1024)

    def test_scheduled_and_expired_holiday_descriptions(self):
        policy = {"shiny_holiday_date": "2026-12-25"}
        before = shiny_status(policy, at("2026-12-20T12:00:00"))
        self.assertFalse(before["active"])
        self.assertIn("Scheduled Shiny Holiday", event_description(before))
        active = shiny_status(policy, at("2026-12-25T12:00:00"))
        self.assertIn("1/512", event_description(active))
        self.assertIn("do not stack", event_description(active))
        expired = shiny_status(policy, at("2026-12-30T12:00:00"))
        self.assertNotIn("upcoming_holiday", expired)
        self.assertEqual(expired["odds"], 4096)

    def test_calendar_week_observes_dst_and_rejects_invalid_dates(self):
        start, end = holiday_window("2026-03-08")
        self.assertEqual((end.date() - start.date()).days, 7)
        self.assertEqual((end.timestamp() - start.timestamp()) / 3600, 167)
        for invalid in ("2026-02-30", "20261225", "Christmas", "0001-01-01", "9999-12-31"):
            with self.subTest(invalid=invalid), self.assertRaises((ValueError, OverflowError)):
                holiday_window(invalid)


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

    async def test_holiday_start_end_notices_resume_weekend_without_duplicates(self):
        self.policy["shiny_holiday_date"] = "2026-12-22"
        during = at("2026-12-25T23:00:00")
        after = at("2026-12-26T05:00:00")
        await self.cog.deliver_pokemon_news(self.guild, self.policy, during)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, during)
        self.assertEqual(self.channel.send.await_count, 1)
        self.assertIn("1/512", self.channel.send.await_args.kwargs['embed'].description)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, after)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, after)
        self.assertEqual(self.channel.send.await_count, 2)
        text = self.channel.send.await_args.kwargs['embed'].description
        self.assertIn("Shiny Holiday has ended", text)
        self.assertIn("1/1,024", text)
        self.assertNotIn("1/4,096", text)

    async def test_subscription_mid_holiday_skips_start_and_retries_end(self):
        self.policy["shiny_holiday_date"] = "2026-12-25"
        during, after = at("2026-12-25T23:00:00"), at("2026-12-29T05:00:00")
        self.data['announcement_state'] = initial_state('1.5.0', self.policy, during)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, during)
        self.channel.send.assert_not_awaited()
        self.channel.send.side_effect = RuntimeError('offline')
        with self.assertRaises(RuntimeError):
            await self.cog.deliver_pokemon_news(self.guild, self.policy, after)
        self.assertTrue(self.data['announcement_state']['event'].startswith('holiday:'))
        self.channel.send.side_effect = None
        await self.cog.deliver_pokemon_news(self.guild, self.policy, after)
        self.assertIn('1/4,096', self.channel.send.await_args.kwargs['embed'].description)
        self.assertIsNone(self.data['announcement_state']['event'])


class HolidayCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_schedule_cancel_and_invalid_dates_preserve_policy(self):
        from pokemon.tests.test_cog import StoredValue
        stored = StoredValue(None)
        cog = Pokemon.__new__(Pokemon)
        cog.config = SimpleNamespace(shiny_holiday_date=stored,
            all=AsyncMock(side_effect=lambda: {'shiny_holiday_date': stored.value}))
        ctx = SimpleNamespace(send=AsyncMock())
        for invalid in (None, 'Christmas', '2000-12-25'):
            await Pokemon.shiny_holiday_setting.callback(cog, ctx, True, invalid)
            self.assertIsNone(stored.value)
        await Pokemon.shiny_holiday_setting.callback(cog, ctx, True, '2099-12-25')
        self.assertEqual(stored.value, '2099-12-25')
        self.assertIn('1/512', ctx.send.await_args.args[0])
        await Pokemon.shiny_holiday_setting.callback(cog, ctx)
        self.assertEqual(stored.value, '2099-12-25')
        self.assertIn('Scheduled Shiny Holiday', ctx.send.await_args.args[0])
        await Pokemon.shiny_holiday_setting.callback(cog, ctx, False)
        self.assertIsNone(stored.value)
        self.assertIn('1/4,096', ctx.send.await_args.args[0])

    def test_holiday_command_has_owner_parent_and_discoverable_help(self):
        command = Pokemon.pokemon_owner_set.get_command('shinyholiday')
        self.assertIs(command.parent, Pokemon.pokemon_owner_set)
        self.assertTrue(command.parent.checks)
        self.assertIn('YYYY-MM-DD', command.help)
        self.assertIn('Ends automatically', command.help)
