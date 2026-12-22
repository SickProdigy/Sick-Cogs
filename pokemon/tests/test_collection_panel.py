"""Keep party edits and release decisions in the current interaction message."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from pokemon.models import OwnedPokemon
from pokemon.pokemon import Pokemon
from pokemon.tests.test_cog import StoredSection, StoredValue
from pokemon.views import CollectionBrowserView, CollectionReturnView, PartyPlacementButton, PartyPlacementView, ReleasePokemonView


class CollectionPanelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.section = StoredSection({"collection": [OwnedPokemon.create(key, species, 10, seed=1).raw()
                                                   for key, species in [("one", 1), ("two", 4), ("three", 7)]],
                                      "party": ["one", "two"]})
        self.cog = Pokemon.__new__(Pokemon)
        self.cog.config = SimpleNamespace(user=lambda _: self.section, trades=StoredValue({}))
        self.cog.locks = {}
        self.cog.battles = {}
        self.cog.rendered_collection = AsyncMock(side_effect=self.render)

    async def render(self, user, page, sort):
        # A fresh snapshot of party markers, including after several operations.
        party = self.section.value['party']
        items = [(n, dict(raw, party_slot=party.index(raw['instance_id'])+1 if raw['instance_id'] in party else None))
                 for n, raw in enumerate(self.section.value['collection'], 1)]
        return discord.Embed(title='Current collection'), [], min(page, 2), 2, items

    def interaction(self):
        return SimpleNamespace(user=SimpleNamespace(id=42), message=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
                               response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock(), send_message=AsyncMock()),
                               edit_original_response=AsyncMock())

    async def test_select_edits_current_panel_and_keeps_navigation_context(self):
        interaction = self.interaction()
        await self.cog.collection_party_choice(interaction, 'three', page=2, sort='level_desc')
        interaction.response.send_message.assert_not_awaited()
        payload = interaction.response.edit_message.await_args.kwargs
        self.assertIsNone(payload['embed'])
        self.assertEqual(payload['attachments'], [])
        view = payload['view']
        self.assertIsInstance(view, PartyPlacementView)
        self.assertTrue(view.inline)
        self.assertIsNone(view.source_message)
        self.assertEqual((view.page, view.sort), (2, 'level_desc'))
        self.assertIn('Back to collection', [item.label for item in view.children])
        next_interaction = self.interaction()
        await view.back(next_interaction)
        self.assertEqual(self.section.value['party'], ['one', 'two'])
        restored = next_interaction.edit_original_response.await_args.kwargs['view']
        self.assertEqual((restored.page, restored.sort), (2, 'level_desc'))

    async def test_replace_move_and_add_refresh_same_panel_repeatedly(self):
        for identity, target, expected in [('three', 'one', ['three', 'two']),
                                           ('two', 'three', ['two', 'three']),
                                           ('one', None, ['two', 'three', 'one'])]:
            interaction = self.interaction()
            await self.cog.place_collection_pokemon(interaction, identity, target, page=2, sort='level_desc', inline=True)
            self.assertEqual(self.section.value['party'], expected)
            interaction.response.defer.assert_awaited_once()
            interaction.message.edit.assert_not_awaited()
            interaction.response.send_message.assert_not_awaited()
            calls = interaction.edit_original_response.await_args_list
            self.assertIsNone(calls[0].kwargs['view'])
            self.assertEqual(calls[0].kwargs['attachments'], [])
            payload = calls[-1].kwargs
            self.assertIsInstance(payload['view'], CollectionBrowserView)
            self.assertEqual((payload['view'].page, payload['view'].sort), (2, 'level_desc'))
            selector = next(child for child in payload['view'].children if isinstance(child, discord.ui.Select))
            labels = {option.value: option.label for option in selector.options}
            for slot, key in enumerate(expected, 1):
                self.assertIn(f'P{slot}', labels[key])
            self.assertNotIn('Reopen', payload['content'])

    async def test_placement_button_uses_inline_path(self):
        interaction = self.interaction()
        self.cog.place_collection_pokemon = AsyncMock()
        button = PartyPlacementButton(self.cog, 42, 'three', 'one', 'Replace', 0, page=2, sort='level_desc', inline=True)
        await button.callback(interaction)
        self.cog.place_collection_pokemon.assert_awaited_once_with(interaction, 'three', 'one', None, page=2, sort='level_desc', inline=True)

    async def test_preview_failure_keeps_saved_party_and_retry_never_replays_swap(self):
        self.cog.rendered_collection.side_effect = asyncio.TimeoutError()
        interaction = self.interaction()
        await self.cog.place_collection_pokemon(interaction, 'two', 'one', page=2, sort='level_desc', inline=True)
        self.assertEqual(self.section.value['party'], ['two', 'one'])
        payload = interaction.edit_original_response.await_args.kwargs
        self.assertIn('Moved', payload['content'])
        self.assertIsNone(payload['embed'])
        self.assertEqual(payload['attachments'], [])
        self.assertIsInstance(payload['view'], CollectionReturnView)
        self.cog.rendered_collection.side_effect = self.render
        await payload['view'].back.callback(self.interaction())
        self.assertEqual(self.section.value['party'], ['two', 'one'])

    async def test_release_cancel_and_confirm_return_to_current_collection(self):
        interaction = self.interaction()
        await self.cog.begin_collection_release(interaction, 'three', page=2, sort='level_desc')
        confirmation = interaction.response.edit_message.await_args.kwargs['view']
        self.assertIsInstance(confirmation, ReleasePokemonView)
        kept = self.interaction()
        await confirmation.cancel.callback(kept)
        self.assertEqual(len(self.section.value['collection']), 3)
        self.assertIsInstance(kept.edit_original_response.await_args.kwargs['view'], CollectionBrowserView)
        released = self.interaction()
        await confirmation.confirm.callback(released)
        self.assertEqual(len(self.section.value['collection']), 2)
        payload = released.edit_original_response.await_args.kwargs
        self.assertIn('released', payload['content'])
        self.assertEqual((payload['view'].page, payload['view'].sort), (2, 'level_desc'))
        released.message.delete.assert_not_awaited()

    async def test_return_button_rejects_other_trainers(self):
        interaction = self.interaction()
        interaction.user.id = 99
        view = CollectionReturnView(self.cog, 42, 2, 'level_desc')
        self.assertFalse(await view.interaction_check(interaction))
        interaction.response.send_message.assert_awaited_once()
        self.cog.rendered_collection.assert_not_awaited()
