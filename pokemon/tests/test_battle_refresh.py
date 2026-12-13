"""Slow scene renders must not leave stale HP or active-turn controls visible."""
import asyncio
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock,patch
import discord
from pokemon.models import OwnedPokemon
from pokemon.pokemon import Pokemon
from pokemon.tests.test_models import battle
from pokemon.tests import test_encounter_recovery as recovery

class BattleRefreshTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        current=battle();backup=OwnedPokemon.create('backup',7,20,seed=2)
        current.initialize_party([current.player,backup]);current.player_hp=0;current.party_hp[current.player.instance_id]=0
        current.last_action='Machoke fainted. Switch Pokemon.';current.wild_native()
        cog=Pokemon.__new__(Pokemon);cog.battles={current.encounter_id:current}
        interaction=SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()),edit_original_response=AsyncMock())
        return cog,current,interaction

    async def test_slow_faint_render_publishes_current_health_and_switch_controls_first(self):
        cog,current,interaction=self.fixture();release=asyncio.Event();order=[]
        final=discord.Embed(title='Updated scene');final.set_image(url='attachment://battle.png')
        async def render(b):
            await release.wait();order.append('rendered');return final,['image']
        async def early(**kwargs):
            order.append('text');self.assertEqual(kwargs['attachments'],[])
            self.assertFalse(kwargs['embed'].image.url)
            self.assertTrue(any(field.value.startswith('0/') for field in kwargs['embed'].fields if field.name.endswith(' HP')))
            controls={item.label:item for item in kwargs['view'].children}
            self.assertTrue(controls['Fight'].disabled);self.assertTrue(controls['Bag'].disabled);self.assertFalse(controls['Pokemon'].disabled)
            self.assertIn('switch',kwargs['embed'].footer.text);release.set()
        cog.rendered_battle=render;interaction.response.edit_message.side_effect=early;before=copy.deepcopy(current.raw())
        with patch('pokemon.pokemon.BATTLE_RENDER_GRACE',0):await cog.refresh_battle_interaction(interaction,current)
        self.assertEqual(order,['text','rendered']);self.assertEqual(current.raw(),before)
        interaction.response.edit_message.assert_awaited_once();interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(interaction.edit_original_response.await_args.kwargs['attachments'],['image'])
        self.assertNotIn('view',interaction.edit_original_response.await_args.kwargs)  # Preserve a party picker opened during rendering.

    async def test_fast_render_uses_one_edit_and_terminal_state_has_no_controls(self):
        for state in ('active','won'):
            cog,current,interaction=self.fixture();current.state=state
            cog.rendered_battle=AsyncMock(return_value=(discord.Embed(title='Ready'),['image']))
            await cog.refresh_battle_interaction(interaction,current)
            interaction.response.edit_message.assert_awaited_once();interaction.edit_original_response.assert_not_awaited()
            if state=='won':self.assertIsNone(interaction.response.edit_message.await_args.kwargs['view'])

    async def test_failed_early_edit_cancels_render_and_retains_saved_retry_without_replaying(self):
        cog,current,store,message=recovery.RecoveryTests().fixture();cancelled=asyncio.Event()
        async def render(b):
            try:await asyncio.Event().wait()
            finally:cancelled.set()
        cog.rendered_battle=render
        interaction=SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock(side_effect=asyncio.TimeoutError()),send_message=AsyncMock()),edit_original_response=AsyncMock())
        action=Mock(side_effect=lambda b:setattr(b,'action_count',b.action_count+1));before=current.action_count
        with patch('pokemon.pokemon.BATTLE_RENDER_GRACE',0):
            with self.assertRaises(asyncio.TimeoutError):await cog.battle_action(interaction,current.encounter_id,action)
        self.assertTrue(cancelled.is_set());action.assert_called_once();self.assertEqual(current.action_count,before+1)
        self.assertTrue(store.value[str(current.encounter_id)]['message_sync_pending']);interaction.edit_original_response.assert_not_awaited()
