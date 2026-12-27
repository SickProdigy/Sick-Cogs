import asyncio
import copy
import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pokemon.news import PokemonNews, easter_sunday, event_description, holiday_window, initial_state, shiny_status, us_holidays, weekend_status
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

    def test_custom_event_display_and_roll(self):
        policy = dict(shiny_weekend_enabled=True, shiny_holiday_enabled=True,
                      shiny_weekend_multiplier=4, shiny_holiday_multiplier=16)
        weekend = shiny_status(policy, at("2026-12-19T12:00:00"))
        holiday = shiny_status(policy, at("2026-12-26T12:00:00"))
        self.assertIn("4× (1/1,024)", event_description(weekend))
        self.assertIn("16× (1/256)", event_description(weekend))
        self.assertIn("16× (1/256)", event_description(holiday))
        limits = []
        rng = SimpleNamespace(randrange=lambda limit: limits.append(limit) or 1)
        for status in (weekend, holiday):
            self.assertFalse(encounter_shiny(rng, status["odds"]))
        self.assertEqual(limits, [1024, 256])
        policy["shiny_holiday_multiplier"] = 0
        self.assertEqual(shiny_status(policy, at("2026-12-26T12:00:00"))["odds"], 128)

    def test_disabled_and_custom_roll(self):
        self.assertEqual(weekend_status(False)['odds'], 4096)
        limits = []
        rng = SimpleNamespace(randrange=lambda limit: limits.append(limit) or 0)
        self.assertTrue(encounter_shiny(rng, 512))
        self.assertTrue(encounter_shiny(rng))
        self.assertEqual(limits, [512, 4096])


class HolidayTests(unittest.TestCase):
    def test_all_14_holidays_and_movable_dates_are_computed_yearly(self):
        for year, expected in [(2026, {"Martin Luther King Jr. Day": "2026-01-19",
                                      "Presidents Day": "2026-02-16", "Easter": "2026-04-05",
                                      "Memorial Day": "2026-05-25", "Labor Day": "2026-09-07",
                                      "Columbus Day / Indigenous Peoples' Day": "2026-10-12",
                                      "Thanksgiving": "2026-11-26"}),
                               (2027, {"Martin Luther King Jr. Day": "2027-01-18",
                                      "Presidents Day": "2027-02-15", "Easter": "2027-03-28",
                                      "Memorial Day": "2027-05-31", "Labor Day": "2027-09-06",
                                      "Columbus Day / Indigenous Peoples' Day": "2027-10-11",
                                      "Thanksgiving": "2027-11-25"})]:
            calendar = {name: day.isoformat() for day, name in us_holidays(year)}
            self.assertEqual(len(calendar), 14)
            for name, day in expected.items():
                with self.subTest(holiday=name, year=year):
                    self.assertEqual(calendar[name], day)
            self.assertEqual(calendar["Independence Day"], f"{year}-07-04")
            self.assertEqual(calendar["Juneteenth"], f"{year}-06-19")
            self.assertEqual(calendar["Valentine's Day"], f"{year}-02-14")
            self.assertEqual(calendar["Halloween"], f"{year}-10-31")

    def test_week_boundaries_and_holiday_priority_without_stacking(self):
        policy = {"shiny_holiday_enabled": True, "shiny_weekend_enabled": True}
        start, end = holiday_window(date(2026, 11, 11))
        self.assertEqual(start.isoformat(), "2026-11-08T00:00:00-05:00")
        self.assertEqual(end.isoformat(), "2026-11-15T00:00:00-05:00")
        for stamp, odds in [("2026-11-08T04:59:59", 512), ("2026-11-08T05:00:00", 128),
                            ("2026-11-14T23:00:00", 128), ("2026-11-15T04:59:59", 128),
                            ("2026-11-15T05:00:00", 512)]:
            with self.subTest(stamp=stamp):
                self.assertEqual(shiny_status(policy, at(stamp))["odds"], odds)

    def test_calendar_works_without_weekends_and_can_be_disabled(self):
        policy = {"shiny_holiday_enabled": True, "shiny_weekend_enabled": False}
        self.assertEqual(shiny_status(policy, at("2026-11-14T23:00:00"))["odds"], 128)
        self.assertEqual(shiny_status(policy, at("2026-11-15T05:00:00"))["odds"], 4096)
        policy["shiny_holiday_enabled"] = False
        self.assertEqual(shiny_status(policy, at("2026-11-14T23:00:00"))["odds"], 4096)
        self.assertNotIn("upcoming_holiday", shiny_status(policy, at("2026-11-14T23:00:00")))

    def test_next_annual_holiday_names_are_shown(self):
        policy = {"shiny_holiday_enabled": True}
        before = shiny_status(policy, at("2026-12-20T12:00:00"))
        self.assertFalse(before["active"])
        self.assertIn("Next automatic Shiny Holiday", event_description(before))
        self.assertIn("Christmas Day", event_description(before))
        active = shiny_status(policy, at("2026-12-25T12:00:00"))
        self.assertIn("1/128", event_description(active))
        self.assertIn("do not stack", event_description(active))
        after = shiny_status(policy, at("2027-01-05T05:00:00"))
        self.assertIn("Martin Luther King Jr. Day", event_description(after))
        self.assertEqual(after["odds"], 4096)

    def test_touching_christmas_new_year_windows_are_one_stable_event(self):
        policy = {"shiny_holiday_enabled": True}
        christmas = shiny_status(policy, at("2026-12-25T12:00:00"))
        new_year = shiny_status(policy, at("2027-01-01T12:00:00"))
        self.assertEqual(christmas["event"], new_year["event"])
        self.assertEqual(christmas["start"].date(), date(2026, 12, 22))
        self.assertEqual(christmas["end"].date(), date(2027, 1, 5))
        self.assertEqual(christmas["end"], new_year["end"])
        self.assertIn("Christmas Day", christmas["holiday"])
        self.assertIn("New Year's Day", christmas["holiday"])
        self.assertEqual(shiny_status(policy, at("2027-01-05T04:59:59"))["odds"], 128)
        self.assertEqual(shiny_status(policy, at("2027-01-05T05:00:00"))["odds"], 4096)

    def test_dst_is_calendar_based_and_easter_has_known_dates(self):
        for day, hours in [(date(2026, 3, 8), 167), (date(2026, 10, 31), 169)]:
            start, end = holiday_window(day)
            self.assertEqual((end.date() - start.date()).days, 7)
            self.assertEqual((end.timestamp() - start.timestamp()) / 3600, hours)
        for year, expected in [(2024, "2024-03-31"), (2025, "2025-04-20"),
                               (2026, "2026-04-05"), (2027, "2027-03-28")]:
            self.assertEqual(easter_sunday(year).isoformat(), expected)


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
        self.policy["shiny_holiday_enabled"] = True
        during = at("2026-11-14T23:00:00")
        after = at("2026-11-15T05:00:00")
        await self.cog.deliver_pokemon_news(self.guild, self.policy, during)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, during)
        self.assertEqual(self.channel.send.await_count, 1)
        self.assertIn("1/128", self.channel.send.await_args.kwargs['embed'].description)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, after)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, after)
        self.assertEqual(self.channel.send.await_count, 2)
        text = self.channel.send.await_args.kwargs['embed'].description
        self.assertIn("Shiny Holiday has ended", text)
        self.assertIn("1/512", text)
        self.assertNotIn("1/4,096", text)

    async def test_subscription_mid_holiday_skips_start_and_retries_end(self):
        self.policy["shiny_holiday_enabled"] = True
        during, after = at("2026-12-25T23:00:00"), at("2027-01-05T05:00:00")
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

    async def test_new_year_rollover_does_not_repeat_merged_holiday_notice(self):
        self.policy['shiny_holiday_enabled'] = True
        await self.cog.deliver_pokemon_news(self.guild, self.policy, at('2026-12-25T12:00:00'))
        await self.cog.deliver_pokemon_news(self.guild, self.policy, at('2027-01-01T12:00:00'))
        self.assertEqual(self.channel.send.await_count, 1)
        await self.cog.deliver_pokemon_news(self.guild, self.policy, at('2027-01-05T05:00:00'))
        self.assertEqual(self.channel.send.await_count, 2)
        self.assertIn('Shiny Holiday has ended', self.channel.send.await_args.kwargs['embed'].description)

    async def test_disabling_automatic_calendar_ends_active_holiday(self):
        self.policy['shiny_holiday_enabled'] = True
        during = at('2026-11-14T23:00:00')
        self.data['announcement_state'] = initial_state('1.5.0', self.policy, during)
        self.policy['shiny_holiday_enabled'] = False
        await self.cog.deliver_pokemon_news(self.guild, self.policy, during)
        text = self.channel.send.await_args.kwargs['embed'].description
        self.assertIn('Shiny Holiday has ended', text)
        self.assertIn('1/512', text)
        self.assertNotIn('1/128', text)


class HolidayCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_can_read_and_set_independent_rates(self):
        from pokemon.tests.test_cog import StoredValue
        weekend, holiday = StoredValue(8), StoredValue(32)
        cog = Pokemon.__new__(Pokemon)
        cog.config = SimpleNamespace(shiny_weekend_multiplier=weekend, shiny_holiday_multiplier=holiday,
            all=AsyncMock(side_effect=lambda: dict(shiny_weekend_enabled=True,
                shiny_weekend_multiplier=weekend.value, shiny_holiday_multiplier=holiday.value)))
        ctx = SimpleNamespace(send=AsyncMock())
        command = Pokemon.shiny_odds_setting.callback
        await command(cog, ctx)
        self.assertIn("Weekend (enabled) · 8× (1/512)", ctx.send.await_args.args[0])
        self.assertIn("Holiday (disabled) · 32× (1/128)", ctx.send.await_args.args[0])
        for name, value in [("holiday", 0), ("weekend", 3), ("weekend", 128), ("other", 4), ("holiday", None)]:
            await command(cog, ctx, name, value)
            self.assertIn("Allowed multipliers", ctx.send.await_args.args[0])
        self.assertEqual((weekend.value, holiday.value), (8, 32))
        await command(cog, ctx, "Holiday", 64)
        self.assertEqual((weekend.value, holiday.value), (8, 64))
        await command(cog, ctx, "weekend", 1)
        self.assertIn("Weekend (enabled) · 1× (1/4,096)", ctx.send.await_args.args[0])
        self.assertIn("Holiday (disabled) · 64× (1/64)", ctx.send.await_args.args[0])

    async def test_enable_status_and_disable_need_no_date(self):
        from pokemon.tests.test_cog import StoredValue
        stored = StoredValue(False)
        cog = Pokemon.__new__(Pokemon)
        cog.config = SimpleNamespace(shiny_holiday_enabled=stored,
            all=AsyncMock(side_effect=lambda: {'shiny_holiday_enabled': stored.value}))
        ctx = SimpleNamespace(send=AsyncMock())
        await Pokemon.shiny_holiday_setting.callback(cog, ctx, True)
        self.assertIs(stored.value, True)
        self.assertIn('enabled', ctx.send.await_args.args[0])
        await Pokemon.shiny_holiday_setting.callback(cog, ctx)
        self.assertIs(stored.value, True)
        self.assertIn('Shiny Holiday', ctx.send.await_args.args[0])
        await Pokemon.shiny_holiday_setting.callback(cog, ctx, False)
        self.assertIs(stored.value, False)
        self.assertIn('disabled', ctx.send.await_args.args[0])

    def test_holiday_command_has_owner_parent_and_calendar_help(self):
        command = Pokemon.pokemon_owner_set.get_command('shinyholiday')
        self.assertIs(command.parent, Pokemon.pokemon_owner_set)
        self.assertTrue(command.parent.checks)
        self.assertIn('No dates needed', command.help)
        self.assertIn('Easter', command.help)
        self.assertIn('automatically', command.help)
