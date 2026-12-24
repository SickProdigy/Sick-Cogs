"""Component acknowledgments must precede saving, rendering and lock waits."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord

from pokemon.tests import test_encounter_recovery as recovery
from pokemon.views import BagView, MedicineView


def click():
    return SimpleNamespace(
        user=SimpleNamespace(id=42),
        response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
        edit_original_response=AsyncMock(), followup=SimpleNamespace(send=AsyncMock()),
    )


class BattleInputTests(unittest.IsolatedAsyncioTestCase):
    async def test_claim_defers_even_while_encounter_lock_is_held(self):
        cog, _, _, _ = recovery.RecoveryTests().fixture()
        interaction = click()
        acknowledged = asyncio.Event()
        interaction.response.defer.side_effect = acknowledged.set
        async with cog.lock(("battle", 2)):
            task = asyncio.create_task(cog.claim(interaction, 2))
            await asyncio.wait_for(acknowledged.wait(), 1)
            self.assertFalse(task.done())
        await task
        interaction.followup.send.assert_awaited_once_with("This encounter was already claimed.", ephemeral=True)

    async def test_slow_save_rejects_repeats_across_actions_and_allows_other_encounters(self):
        cog, current, _, _ = recovery.RecoveryTests().fixture()
        interaction = click()
        saving, release = asyncio.Event(), asyncio.Event()
        original = cog.save_battle

        async def slow_save(battle):
            interaction.response.defer.assert_awaited_once()
            saving.set()
            await release.wait()
            await original(battle)

        cog.save_battle = slow_save
        action = Mock()
        task = asyncio.create_task(cog.battle_action(interaction, 1, action))
        try:
            await asyncio.wait_for(saving.wait(), 1)
            for method, args in ((cog.battle_action, (action,)), (cog.throw_ball, ()),
                                 (cog.use_battle_item, ("potion", 0))):
                duplicate = click()
                await asyncio.wait_for(method(duplicate, 1, *args), 1)
                duplicate.response.send_message.assert_awaited_once()
                self.assertTrue(duplicate.response.send_message.await_args.kwargs["ephemeral"])
                duplicate.response.defer.assert_not_awaited()
            other = click()
            await asyncio.wait_for(cog.claim(other, 2), 1)
            other.response.defer.assert_awaited_once()
        finally:
            release.set()
            await task
        action.assert_called_once_with(current)
        interaction.edit_original_response.assert_awaited_once()
        self.assertFalse(cog._pending_battle_inputs)

    async def test_rejected_acknowledgment_and_cancellation_leave_no_busy_flag(self):
        cog, current, _, _ = recovery.RecoveryTests().fixture()
        action = Mock()
        for error in (discord.NotFound(Mock(status=404, reason="Not Found"), {"code":10062}),
                      asyncio.CancelledError()):
            interaction = click()
            interaction.response.defer.side_effect = error
            with self.assertRaises(type(error)):
                await cog.battle_action(interaction, 1, action)
            self.assertFalse(cog._pending_battle_inputs)
            action.assert_not_called()
        await cog.battle_action(click(), 1, action)
        action.assert_called_once_with(current)

    async def test_inventory_menus_defer_before_reading_the_profile(self):
        cog, current, _, _ = recovery.RecoveryTests().fixture()
        current.player_hp = 1
        current.party_hp[current.player.instance_id] = 1
        for method, args, view in ((cog.open_battle_bag, (), BagView),
                                   (cog.open_battle_medicine, ("potion",), MedicineView)):
            interaction = click()

            async def read():
                interaction.response.defer.assert_awaited_once()
                return {"items": {"potion": 1}}

            cog.config.user = lambda _: SimpleNamespace(all=read)
            await method(interaction, 1, *args)
            self.assertIsInstance(interaction.edit_original_response.await_args.kwargs["view"], view)
