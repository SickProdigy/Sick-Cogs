"""Cumulative server limits and the staged Ruby/Sapphire, DP and BW campaigns."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from pokemon.data import SPECIES,MOVES,moves_for_level,REGIONAL_CONTENT
from pokemon.models import OwnedPokemon
from pokemon.pokemon import Pokemon,available_species,effective_generations,minimum_spawn_level
from pokemon.gyms import REGION_GYMS,GYMS,next_gym,earned_badges
from pokemon.regions import region_generations
from pokemon.tests.test_cog import StoredValue
from pokemon.tests.test_effects import encounter,reload,HighRoll

class RegionalDataTests(unittest.TestCase):
    def test_every_species_has_valid_moves_and_stable_provenance(self):
        self.assertEqual(set(SPECIES),set(range(1,650)))
        for sid in range(252,650):
            for level in (1,5,25,50,100):
                moves=moves_for_level(sid,level)
                self.assertTrue(1<=len(moves)<=4,(sid,level));self.assertEqual(len(moves),len(set(moves)))
                self.assertTrue(set(moves)<=set(MOVES),(sid,level))
            mon=OwnedPokemon.create(str(sid),sid,25,seed=sid)
            self.assertEqual(OwnedPokemon.from_raw(mon.raw()).raw(),mon.raw())
            self.assertIn('staged-v1',mon.catalog_version)
        self.assertGreaterEqual(minimum_spawn_level(289),36)
        self.assertGreaterEqual(minimum_spawn_level(445),48)

    def test_cumulative_and_exact_pools_are_bounded(self):
        boundaries=(151,251,386,493,649)
        for generation,boundary in enumerate(boundaries,1):
            selected=region_generations(generation);pool=available_species(selected)
            self.assertTrue(pool);self.assertTrue(all(mon.id<=boundary for mon in pool))
            if generation>1:self.assertTrue(any(mon.id>boundaries[generation-2] for mon in pool))
        self.assertTrue(all(252<=mon.id<=386 for mon in available_species([3])))
        self.assertEqual(effective_generations([4,5],[1,2]),[])
        self.assertEqual(available_species([]),[])
        self.assertEqual(region_generations('jonto'),[1,2])
        for value in ('kalos','0','6'):
            with self.assertRaises(ValueError):region_generations(value)
        self.assertFalse({252,255,258,387,390,393,495,498,501,382,483,643}&{mon.id for mon in available_species([3,4,5])})

    def test_original_campaigns_and_badges_remain_independent(self):
        self.assertEqual(len(GYMS),40)
        self.assertTrue(all(len(gyms)==8 for gyms in REGION_GYMS.values()))
        self.assertEqual(REGION_GYMS['hoenn'][6].team,((337,42),(338,42)))
        self.assertEqual(REGION_GYMS['sinnoh'][-1].team[-2:],((224,48),(405,49)))
        self.assertEqual(REGION_GYMS['unova'][-1].team,((611,41),(621,41),(612,43)))
        badges=[gym.key for region in ('kanto','johto') for gym in REGION_GYMS[region]]
        self.assertEqual(earned_badges(badges),badges)
        self.assertIsNone(next_gym(badges,'johto'));self.assertEqual(next_gym(badges,'hoenn').leader,'Roxanne')
        for starter,leader,sid in ((495,'Chili',513),(498,'Cress',515),(501,'Cilan',511)):
            gym=next_gym([],'unova',context={'starter_species':starter})
            self.assertEqual((gym.leader,gym.team[-1]),(leader,(sid,14)))

    def test_staged_move_execution_and_explicit_gaps(self):
        moves=json.loads(Path(__file__).parents[1].joinpath('regional_moves.json').read_text())['moves']
        for key in moves:
            with self.subTest(move=key):
                self.assertEqual(REGIONAL_CONTENT['move_audit'][key]['classification'],'supported')
                current=encounter();current.rng=lambda:HighRoll();current._player_attack(MOVES[key])
                self.assertEqual(reload(current).raw(),current.raw())
        self.assertEqual(REGIONAL_CONTENT['move_audit']['relic_song']['classification'],'deferred')
        self.assertEqual(REGIONAL_CONTENT['deferred_evolutions'], {})

    def test_all_regional_badges_and_leaders_have_real_transparent_sprites(self):
        import io
        from PIL import Image
        from pokemon.gyms import gym_leader_image,gym_portrait_key
        from pokemon.renderer import BattleRenderer
        for region in ('hoenn','sinnoh','unova'):
            for gym in REGION_GYMS[region]:
                with Image.open(io.BytesIO(gym_leader_image(gym.key))) as image:
                    self.assertLessEqual(image.height,96);self.assertLessEqual(image.width,160)
                    self.assertEqual(image.convert('RGBA').getchannel('A').getextrema(),(0,255))
                badge=BattleRenderer._badge_icon(gym.key,48)
                self.assertTrue(badge.getchannel('A').getbbox());self.assertEqual(badge.size,(48,48))
        for sid,name in ((495,'chili'),(498,'cress'),(501,'trio')):
            self.assertEqual(gym_portrait_key(next_gym([],'unova',context={'starter_species':sid})),'unova_'+name)

    def test_new_ability_state_survives_reload(self):
        current=encounter();current.player.ability='Snow Warning';current.ability_enter(True)
        self.assertEqual(reload(current).active_weather(),'hail')
        current.player.ability='Simple';current.ability_stage(True,'attack',1,opposing=False)
        self.assertEqual(current.player_stages['attack'],2)
        current.player.ability='Defiant';current.ability_stage(True,'defense',-1)
        self.assertEqual(current.player_stages['attack'],4)

    def test_regional_move_conditions_and_immunities(self):
        current=encounter(player_id=577,wild_id=19)
        before=current.wild_hp;current._player_attack(MOVES['synchronoise'])
        self.assertEqual(current.wild_hp,before)
        current=encounter();current.effect_side(False)['protect']=True
        current._player_attack(MOVES['feint']);self.assertLess(current.wild_hp,current.wild_max_hp)
        current.effects['weather']={'kind':'rain','turns':5}
        self.assertTrue(current.gba_resolve(MOVES['hurricane'],True).always_hit)
        current.player.ability='Truant'
        self.assertTrue(current._can_act(True,HighRoll())[0])
        current=reload(current);self.assertFalse(current._can_act(True,HighRoll())[0])
        self.assertEqual(OwnedPokemon.create('shedinja',292,50,seed=4).species_id,292)
        from pokemon.models import pokemon_max_hp
        self.assertEqual(pokemon_max_hp(OwnedPokemon.create('shedinja',292,50,seed=4)),1)

class RegionalSettingsTests(unittest.IsolatedAsyncioTestCase):
    async def test_server_selection_preserves_other_servers_and_respects_owner(self):
        sections={1:SimpleNamespace(generations=StoredValue([1])),2:SimpleNamespace(generations=StoredValue([1,2]))}
        allowed=StoredValue([1,2,3,4,5]);cog=Pokemon.__new__(Pokemon)
        cog.config=SimpleNamespace(guild=lambda guild:sections[guild.id],allowed_generations=allowed)
        ctx=SimpleNamespace(guild=SimpleNamespace(id=1),send=AsyncMock())
        await Pokemon.spawn_region.callback(cog,ctx,'sinnoh')
        self.assertEqual(await sections[1].generations(),[1,2,3,4]);self.assertEqual(await sections[2].generations(),[1,2])
        await Pokemon.global_region.callback(cog,ctx,'johto')
        self.assertEqual(await sections[1].generations(),[1,2,3,4])
        self.assertEqual(effective_generations(await sections[1].generations(),await allowed()),[1,2])
        await Pokemon.spawn_region.callback(cog,ctx,'unova')
        self.assertEqual(await sections[1].generations(),[1,2,3,4]);self.assertIn('Nothing changed',ctx.send.await_args.args[0])

    async def test_automatic_modes_pause_when_owner_blocks_selection(self):
        from pokemon.pokemon import GUILD,GLOBAL
        from datetime import datetime,timezone
        conf=dict(GUILD,enabled=True,channels=[20],generations=[5],threshold=1,spawn_mode='activity')
        policy=dict(GLOBAL,allowed_generations=[1,2])
        cog=Pokemon.__new__(Pokemon);cog.spawn=AsyncMock()
        cog.config=SimpleNamespace(guild=lambda guild:SimpleNamespace(all=AsyncMock(return_value=conf)),all=AsyncMock(return_value=policy),all_guilds=AsyncMock(return_value={1:conf}))
        message=SimpleNamespace(guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=20),author=SimpleNamespace(id=7,bot=False))
        await cog.record_activity(message);cog.spawn.assert_not_awaited()
        conf['spawn_mode']='timed';await cog.process_timed_spawns(datetime.now(timezone.utc));cog.spawn.assert_not_awaited()
