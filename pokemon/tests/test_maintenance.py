"""Regression coverage for explicit encounter controls and terminal cards."""
import copy
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from pokemon.pokemon import GLOBAL, GUILD, Pokemon
from pokemon.views import CollectionBrowserView
from pokemon.tests.test_cog import StoredValue, StoredSection
from pokemon.models import OwnedPokemon
from pokemon.tests import test_encounter_recovery as recovery


class GuildSection:
    def __init__(self, **overrides):
        self.values = copy.deepcopy(GUILD)
        self.values.update(overrides)
        for key, value in self.values.items():
            setattr(self, key, StoredValue(value))

    async def all(self):
        return {key: copy.deepcopy(getattr(self, key).value) for key in self.values}


class EnableTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self, **overrides):
        section = GuildSection(**overrides)
        cog = Pokemon.__new__(Pokemon)
        cog.config = SimpleNamespace(guild=lambda guild: section,
                                     all=AsyncMock(return_value=copy.deepcopy(GLOBAL)))
        ctx = SimpleNamespace(guild=SimpleNamespace(id=42), clean_prefix="!", send=AsyncMock())
        return cog, section, ctx

    async def test_missing_channel_explains_setup_without_enabling(self):
        cog, section, ctx = self.fixture()
        await Pokemon.enable.callback(cog, ctx)
        self.assertFalse(await section.enabled())
        self.assertIn("!pokeset channel #channel", ctx.send.await_args.args[0])
        self.assertIsNone(await section.next_spawn_at())

    async def test_enable_schedules_once_then_preserves_settings_and_timer(self):
        cog, section, ctx = self.fixture(channels=[10, 20], timer_minutes=60, activity=7)
        before = await section.all()
        now = datetime.now(timezone.utc)
        await Pokemon.enable.callback(cog, ctx)
        due = await section.next_spawn_at()
        self.assertGreater(datetime.fromisoformat(due), now)
        self.assertTrue(await section.enabled())
        after = await section.all()
        self.assertEqual({key: value for key, value in after.items() if key not in {"enabled", "next_spawn_at"}},
                         {key: value for key, value in before.items() if key not in {"enabled", "next_spawn_at"}})
        await Pokemon.enable.callback(cog, ctx)
        self.assertEqual(await section.next_spawn_at(), due)
        self.assertIn("already enabled", ctx.send.await_args.args[0])
        await Pokemon.disable.callback(cog, ctx)
        self.assertFalse(await section.enabled())
        await Pokemon.enable.callback(cog, ctx)
        self.assertTrue(await section.enabled())
        self.assertEqual(await section.next_spawn_at(), due)
        self.assertEqual(await section.channels(), [10, 20])
        await Pokemon.disable.callback(cog, ctx)
        await Pokemon.disable.callback(cog, ctx)
        self.assertIn("already disabled", ctx.send.await_args.args[0])

    async def test_reenable_replaces_stale_invalid_or_naive_timed_deadline(self):
        for due in ((datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(), "bad", "2026-01-01T00:00:00"):
            with self.subTest(due=due):
                cog, section, ctx = self.fixture(channels=[10], next_spawn_at=due)
                now = datetime.now(timezone.utc)
                await Pokemon.enable.callback(cog, ctx)
                self.assertGreater(datetime.fromisoformat(await section.next_spawn_at()), now)

    async def test_activity_enable_preserves_pacing_and_does_not_schedule_timer(self):
        cog, section, ctx = self.fixture(channels=[10], spawn_mode="activity", activity=9,
                                         last_spawn_at="2026-01-01T00:00:00+00:00")
        await Pokemon.enable.callback(cog, ctx)
        self.assertTrue(await section.enabled())
        self.assertEqual(await section.activity(), 9)
        self.assertIsNone(await section.next_spawn_at())
        self.assertEqual(await section.last_spawn_at(), "2026-01-01T00:00:00+00:00")

    def test_enable_is_under_same_admin_and_guild_only_group_as_disable(self):
        group = Pokemon.pokemon_set
        self.assertIs(group.get_command("enable").parent, group)
        self.assertIs(group.get_command("disable").parent, group)
        self.assertIn("disable", group.get_command("enable").help)
        self.assertIn("enable", group.get_command("disable").help)
        self.assertTrue(group.checks)


class ClosedBattleTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        cog, current, store, message = recovery.RecoveryTests().fixture()
        store.value["1"].update(species_id=104, shiny=True)
        return cog, current, store, message

    async def test_timeout_removes_active_art_fields_and_controls(self):
        cog, current, store, message = self.fixture()
        now = datetime.now(timezone.utc)+timedelta(hours=1)
        await cog.expire_encounter(1, now)
        await cog.retry_pending_encounter_messages(now)
        kwargs = message.edit.await_args.kwargs
        self.assertEqual(kwargs["embed"].title, "The wild Shiny Cubone ran away!")
        self.assertIn("did not finish in time", kwargs["embed"].description)
        self.assertEqual(kwargs["embed"].fields, [])
        self.assertFalse(kwargs["embed"].image.url)
        self.assertFalse(kwargs["embed"].footer.text)
        self.assertEqual(kwargs["attachments"], [])
        self.assertIsNone(kwargs["content"])
        self.assertIsNone(kwargs["view"])
        cog.clear_guild.assert_awaited_once()
        cog.settle_expired_battle.assert_awaited_once()
        self.assertNotIn(1, cog.battles)

    async def test_failed_terminal_edit_retries_after_reload_without_settling_twice(self):
        cog, current, store, message = self.fixture()
        now = datetime.now(timezone.utc)+timedelta(hours=1)
        await cog.expire_encounter(1, now)
        message.edit.side_effect = TimeoutError()
        await cog.retry_pending_encounter_messages(now)
        self.assertTrue(store.value["1"]["message_sync_pending"])
        # A restarted cog has the same durable records, but no in-memory battle.
        reloaded, _, _, _ = self.fixture()
        reloaded.config.encounters = store
        reloaded.battles = {}
        reloaded.bot = cog.bot
        message.edit.side_effect = None
        await reloaded.expire_encounter(1, now+timedelta(seconds=61))
        await reloaded.retry_pending_encounter_messages(now+timedelta(seconds=61))
        reloaded.settle_expired_battle.assert_not_awaited()
        cog.settle_expired_battle.assert_awaited_once()
        self.assertNotIn("message_sync_pending", store.value["1"])
        self.assertEqual(message.edit.await_args.kwargs["attachments"], [])
        self.assertEqual(message.edit.await_args.kwargs["embed"].title, "The wild Shiny Cubone ran away!")

    async def test_gym_timeout_and_staff_clear_do_not_claim_wild_escape(self):
        cog, current, store, message = self.fixture()
        store.value["1"]["kind"] = "gym"
        now = datetime.now(timezone.utc)+timedelta(hours=1)
        await cog.expire_encounter(1, now)
        await cog.retry_pending_encounter_messages(now)
        self.assertEqual(message.edit.await_args.kwargs["embed"].title, "Gym challenge timed out")
        for kind in ("wild", "gym"):
            cog, current, store, message = self.fixture()
            store.value["1"]["kind"] = kind
            ctx = SimpleNamespace(guild=SimpleNamespace(id=current.guild_id),
                                  channel=SimpleNamespace(id=current.channel_id), send=AsyncMock())
            await Pokemon.clear_encounter.callback(cog, ctx)
            kwargs = message.edit.await_args.kwargs
            self.assertEqual(kwargs["attachments"], [])
            self.assertIsNone(kwargs["view"])
            self.assertIn("server staff", kwargs["embed"].description)
            self.assertNotIn("did not finish", kwargs["embed"].description)

    async def test_unclaimed_delete_and_keep_behavior_is_unchanged(self):
        for mode in ("delete", "keep"):
            cog, current, store, message = self.fixture()
            raw = store.value["1"]
            raw.pop("battle")
            raw["state"] = "expired"
            cog.config.guild_from_id = lambda gid: SimpleNamespace(expired_card_mode=StoredValue(mode))
            cog.rendered_expired_encounter = AsyncMock(return_value=(discord.Embed(title="Got away"), []))
            await cog.retry_pending_encounter_messages()
            if mode == "delete":
                message.delete.assert_awaited_once()
                message.edit.assert_not_awaited()
            else:
                self.assertEqual(message.edit.await_args.kwargs["embed"].title, "Got away")


class CollectionControlsTests(unittest.IsolatedAsyncioTestCase):
    async def test_selector_keeps_page_and_sort_for_party_management(self):
        raw = OwnedPokemon.create("boxed", 104, 5, seed=1).raw()
        cog = SimpleNamespace(collection_party_choice=AsyncMock())
        view = CollectionBrowserView(cog, 42, 3, 4, [(61, raw)], "level_desc")
        selector = next(item for item in view.children if isinstance(item, discord.ui.Select) and item.options[0].value == "boxed")
        selector._values = ["boxed"]
        interaction = SimpleNamespace()
        await selector.callback(interaction)
        cog.collection_party_choice.assert_awaited_once_with(interaction, "boxed", page=3, sort="level_desc")

    async def test_boxed_replacement_names_displaced_pokemon_even_if_refresh_fails(self):
        boxed = OwnedPokemon.create("boxed", 104, 5, seed=1)
        starter = OwnedPokemon.create("starter", 4, 10, seed=2)
        section = StoredSection({"collection": [boxed.raw(), starter.raw()], "party": ["starter"]})
        cog = Pokemon.__new__(Pokemon)
        cog.locks = {}
        cog.config = SimpleNamespace(user=lambda user: section)
        cog.rendered_collection = AsyncMock(return_value=(discord.Embed(title="Updated"), [], 1, 1, []))
        source = SimpleNamespace(edit=AsyncMock(side_effect=TimeoutError()))
        interaction = SimpleNamespace(user=SimpleNamespace(id=42), response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock())
        await cog.place_collection_pokemon(interaction, "boxed", "starter", source)
        self.assertEqual(section.value["party"], ["boxed"])
        self.assertEqual(len(section.value["collection"]), 2)
        message = interaction.edit_original_response.await_args.kwargs["content"]
        self.assertIn("Cubone", message)
        self.assertIn("Charmander", message)
        self.assertIn("Reopen", message)
        self.assertIsNone(interaction.edit_original_response.await_args.kwargs["view"])

    async def test_done_closes_browser_and_clears_controls(self):
        view = CollectionBrowserView(SimpleNamespace(), 42, 1, 1, [])
        interaction = SimpleNamespace(user=SimpleNamespace(id=42), response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()))
        self.assertTrue(await view.interaction_check(interaction))
        button = next(item for item in view.children if getattr(item, "label", None) == "Done")
        await button.callback(interaction)
        interaction.response.edit_message.assert_awaited_once_with(content="Collection closed.", embed=None, attachments=[], view=None)
        self.assertTrue(view.is_finished())
        other = SimpleNamespace(user=SimpleNamespace(id=99), response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(other))
