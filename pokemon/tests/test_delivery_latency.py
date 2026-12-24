import asyncio
import copy
import io
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from PIL import Image

from pokemon.models import Battle
from pokemon.pokemon import Pokemon, USER, GLOBAL
from pokemon.renderer import BattleRenderer
from pokemon.tests.test_models import battle
from pokemon.tests.test_cog import StoredSection, StoredValue
from pokemon.tests import test_battle_refresh as refresh


class AvatarTests(unittest.IsolatedAsyncioTestCase):
    async def test_gym_avatar_reused_and_changed_avatar_invalidates_cache(self):
        asset=SimpleNamespace(url='https://example.com/one.png',read=AsyncMock(return_value=b'avatar'))
        user=SimpleNamespace(id=42,display_avatar=SimpleNamespace(with_size=lambda size:asset))
        cog=Pokemon.__new__(Pokemon)
        self.assertEqual(await cog.battle_trainer_avatar(user),b'avatar')
        self.assertEqual(await cog.battle_trainer_avatar(user),b'avatar')
        asset.read.assert_awaited_once()
        asset.url='https://example.com/two.png'
        await cog.battle_trainer_avatar(user)
        self.assertEqual(asset.read.await_count,2)

    async def test_slow_avatar_times_out_and_failure_is_briefly_cached(self):
        async def blocked():await asyncio.Event().wait()
        asset=SimpleNamespace(url='https://example.com/one.png',read=AsyncMock(side_effect=blocked))
        user=SimpleNamespace(id=42,display_avatar=SimpleNamespace(with_size=lambda size:asset))
        cog=Pokemon.__new__(Pokemon)
        with patch('pokemon.pokemon.TRAINER_AVATAR_TIMEOUT',0.01):
            self.assertIsNone(await cog.battle_trainer_avatar(user))
            self.assertIsNone(await cog.battle_trainer_avatar(user))
        asset.read.assert_awaited_once()


    async def test_player_reset_clears_only_that_trainers_avatar_cache(self):
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={}
        cog.recover_trades=AsyncMock()
        cog.config=SimpleNamespace(trades=StoredValue({}),encounters=StoredValue({}),user_from_id=lambda ident:StoredSection({}))
        cog._battle_avatar_cache={(42,'one'):(999,b'first'),(43,'two'):(999,b'second')}
        await cog.reset_player_data(42)
        self.assertEqual(list(cog._battle_avatar_cache),[(43,'two')])


class StatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_stalled_art_leaves_current_status_and_releases_turn(self):
        cog,current,interaction=refresh.BattleRefreshTests().fixture()
        cancelled=asyncio.Event()
        async def blocked(battle):
            try:await asyncio.Event().wait()
            finally:cancelled.set()
        cog.rendered_battle=blocked
        with patch('pokemon.pokemon.BATTLE_RENDER_GRACE',0),patch('pokemon.pokemon.BATTLE_RENDER_LIMIT',0.01):
            await asyncio.wait_for(cog.refresh_battle_interaction(interaction,current),0.5)
        self.assertTrue(cancelled.is_set())
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(interaction.edit_original_response.await_args.kwargs['attachments'],[])

    async def test_first_catch_notice_is_in_initial_saved_status_without_waiting_for_art(self):
        for already_caught, vip, size, usage in (
            (False, False, 123, "124/246"),
            (True, True, 245, "246/486"),
            (True, False, 246, "246/246"),
        ):
            current=battle();conf=copy.deepcopy(USER)
            conf['collection']=[current.player.raw()];conf['party']=[current.player.instance_id]
            conf['collection'].extend(dict(current.player.raw(), instance_id=str(i)) for i in range(1,size))
            conf['pokedex_caught']=[current.wild_species_id] if already_caught else []
            section=StoredSection(conf)
            cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={1:current}
            cog.config=SimpleNamespace(all=AsyncMock(return_value=copy.deepcopy(GLOBAL)),user=lambda user:section)
            cog.is_vip=AsyncMock(return_value=vip);cog.apply_vip_monthly=lambda *args:None
            cog.record_battle_result=lambda *args:[];cog.pokedex_stat=lambda *args:{'caught':1}
            cog.save_battle=AsyncMock();cog.clear_guild=AsyncMock();cog.mark_encounter_message_synced=AsyncMock()
            cog.send_progression=AsyncMock()
            cog.rendered_pokedex_registration=AsyncMock(return_value=(discord.Embed(title='New entry'),[]))
            async def blocked(battle):await asyncio.Event().wait()
            cog.rendered_battle=blocked
            interaction=SimpleNamespace(user=SimpleNamespace(id=current.user_id),
                response=SimpleNamespace(defer=AsyncMock()),
                edit_original_response=AsyncMock(),followup=SimpleNamespace(send=AsyncMock()))
            def caught(battle,ball_key):battle.state='caught';battle.result='Caught successfully!';return True
            with patch.object(Battle,'throw_ball',caught),patch('pokemon.pokemon.BATTLE_RENDER_GRACE',0),patch('pokemon.pokemon.BATTLE_RENDER_LIMIT',0.01):
                await cog.throw_ball(interaction,1)
            initial=interaction.edit_original_response.await_args.kwargs['embed']
            self.assertIn('Gotcha',initial.title)
            self.assertEqual(initial.fields[0].value.splitlines()[-2:], ['Caught: **1**', f'Collection: **{usage}**'])
            self.assertEqual(len(section.value['collection']),int(usage.split('/')[0]))
            self.assertEqual('not stored' in initial.description,size==246)
            restored=Battle.from_raw(current.raw())
            self.assertEqual(cog.battle_embed(restored).fields[0].value,initial.fields[0].value)
            self.assertEqual('New Pokedex entry!' in initial.description,not already_caught)
            self.assertIn(current.wild_species_id,section.value['pokedex_caught'])
            self.assertEqual(cog.rendered_pokedex_registration.await_count,0 if already_caught else 1)


    def test_catch_artwork_places_usage_below_count_and_handles_old_battles(self):
        current = battle()
        current.state = "caught"
        current.trainer_name = "W" * 24
        current.caught_count = 12
        raw = current.raw()
        raw.pop("collection_usage")
        legacy = Battle.from_raw(raw)
        self.assertNotIn("Collection:", Pokemon.battle_embed(Pokemon.__new__(Pokemon),legacy).fields[0].value)
        current.collection_usage = "485/486"
        sprite = io.BytesIO()
        Image.new("RGBA", (20,20), "green").save(sprite,format="PNG")
        renderer = BattleRenderer(Path("/tmp/unused-catch-cache"))
        from PIL import ImageDraw
        original = ImageDraw.ImageDraw.text
        bounds = {}
        def record(draw, xy, text, *args, **kwargs):
            bounds[text] = draw.textbbox(xy, text, font=kwargs.get("font"), anchor=kwargs.get("anchor"))
            return original(draw, xy, text, *args, **kwargs)
        with patch.object(ImageDraw.ImageDraw, "text", record):
            renderer._battle_result_sync(current, sprite.getvalue())
        count = bounds["Caught: 12"]
        usage = bounds["Collection: 485/486"]
        self.assertLess(count[3],usage[1])
        self.assertLess(usage[3],407)
        self.assertLess(next(box[2] for text,box in bounds.items() if "was caught by" in text),count[0])


class CacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_cached_sprite_read_runs_off_event_loop(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer=BattleRenderer(Path(directory));main_thread=threading.get_ident();threads=[]
            def read(*args):threads.append(threading.get_ident());return b'cached sprite'
            with patch.object(renderer,'_cached_bytes',side_effect=read):
                self.assertEqual(await renderer.get_sprite(25),b'cached sprite')
            self.assertNotEqual(threads,[main_thread])

    async def test_concurrent_cache_writes_are_atomic_and_remove_temporary_files(self):
        def image(color):
            out=io.BytesIO();Image.new('RGB',(16,16),color).save(out,format='PNG');return out.getvalue()
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'sprite.png'
            red,blue=image('red'),image('blue')
            await asyncio.gather(asyncio.to_thread(BattleRenderer._cache_image,path,red),asyncio.to_thread(BattleRenderer._cache_image,path,blue))
            self.assertIn(path.read_bytes(),[red,blue])
            self.assertEqual(list(Path(directory).glob('*.tmp')),[])
