"""Behavioral integration for expanded Kanto/Johto GBA move access."""
import copy
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock
from pokemon.data import MOVES,SPECIES,MOVE_ACQUISITION
from pokemon.models import OwnedPokemon,BattleError
from pokemon.pokemon import Pokemon
from pokemon.tests.test_effects import encounter,reload,HighRoll
from pokemon.tests.test_cog import StoredSection,StoredValue


class GbaMoveTests(unittest.TestCase):
    def test_all_acquisition_moves_exist_and_species_are_bounded(self):
        self.assertEqual(set(map(int,MOVE_ACQUISITION)),set(range(1,252)))
        for sid,entry in MOVE_ACQUISITION.items():
            for key in [*[key for level,key in entry['level']],*entry['machine'],*entry['tutor'],*entry['egg']]:self.assertIn(key,MOVES,(sid,key))
            self.assertTrue(SPECIES[int(sid)].moves)
        self.assertIn('surf',MOVE_ACQUISITION['7']['machine']);self.assertIn('thunderbolt',MOVE_ACQUISITION['25']['machine'])
        self.assertEqual(SPECIES[235].moves,('sketch',));self.assertEqual(SPECIES[201].moves,('hidden_power',))

    def test_old_catalog_moves_are_retained_while_new_captures_use_gba(self):
        legacy=OwnedPokemon.create('legacy',4,8,seed=1,catalog_version='bundled-gen1-rby-v1')
        modern=OwnedPokemon.create('modern',4,8,seed=1)
        self.assertNotIn('ember',legacy.moves);self.assertIn('ember',modern.moves)
        self.assertEqual(OwnedPokemon.from_raw(legacy.raw()).moves,legacy.moves)
        current=encounter(wild_id=4);current.catalog_version='bundled-gen1-rby-v1';current.effects['wild'].pop('native_key',None)
        before=current.effect_moves(False);current=reload(current);self.assertEqual(current.effect_moves(False),before)
        self.assertEqual(current.catalog_version,'bundled-gen1-rby-v1')

    def test_every_new_move_executes_and_round_trips_without_placeholders(self):
        import json
        from pathlib import Path
        for key in json.loads(Path(__file__).parents[1].joinpath('gba_moves.json').read_text())['moves']:
            with self.subTest(move=key):
                current=encounter();current.rng=lambda:HighRoll();current._player_attack(MOVES[key]);self.assertEqual(reload(current).raw(),current.raw())

    def test_teleport_pauses_for_a_normal_switch_and_keeps_no_stat_boosts(self):
        current=encounter();current.battle_kind='gym';second=OwnedPokemon.create('second',25,35,seed=4);second.ability='';current.party.append(second);current.party_hp['second']=current.max_hp(second)
        current.player_stages['attack']=2;current._player_attack(MOVES['teleport']);self.assertTrue(current.needs_switch);self.assertFalse(current.effects['pending_switch']['baton'])
        current=reload(current);current.switch_to(1);self.assertEqual(current.player.instance_id,'second');self.assertFalse(current.player_stages)

    def test_fly_dive_and_bounce_charge_and_change_targeting(self):
        for key in ['fly','dive','bounce','razor_wind']:
            current=encounter();current.rng=lambda:HighRoll();before=current.wild_hp;current._player_attack(MOVES[key]);self.assertEqual(current.wild_hp,before)
            current=reload(current);self.assertEqual(current.effect_forced_move(True),key);before=current.player_hp;current._wild_attack(MOVES['tackle'])
            if key!='razor_wind':self.assertEqual(current.player_hp,before)
            current.rng=lambda:HighRoll();current._player_attack(MOVES[key]);self.assertLess(current.wild_hp,current.wild_max_hp)

    def test_toxic_escalates_and_survives_reload_with_type_immunities(self):
        current=encounter();current._wild_attack(MOVES['toxic']);self.assertEqual(current.player_status,'toxic');before=current.player_hp;current._end_turn_status();first=before-current.player_hp
        current=reload(current);before=current.player_hp;current._end_turn_status();self.assertGreater(before-current.player_hp,first)
        current=encounter(wild_id=1);current._player_attack(MOVES['toxic']);self.assertEqual(current.wild_status,'')
        current=encounter();current.player.held_item='pecha_berry';current._wild_attack(MOVES['toxic']);self.assertEqual(current.player_status,'');self.assertEqual(current.player.held_item,'')

    def test_taunt_torment_and_imprison_restrict_real_choices(self):
        current=encounter();current.player.moves=('growl',);current.player.move_pp={'growl':10};current._wild_attack(MOVES['taunt']);self.assertEqual(current.effect_moves(True),('struggle',))
        current=reload(current);self.assertEqual(current.effect_moves(True),('struggle',))
        current=encounter();current.player.moves=('tackle',);current.player.move_pp={'tackle':10};current.effect_side(True)['last_move']='tackle';current._wild_attack(MOVES['torment']);self.assertEqual(current.effect_moves(True),('struggle',))
        current=encounter();current.player.moves=('tackle',);current.player.move_pp={'tackle':10};current.effect_side(False)['moves']=['tackle','imprison'];current._wild_attack(MOVES['imprison']);self.assertEqual(current.effect_moves(True),('struggle',))

    def test_wish_heals_the_position_after_a_reload(self):
        current=encounter();current.player_hp=1;current._player_attack(MOVES['wish']);current.turn+=1;current.effect_end_turn();self.assertEqual(current.player_hp,1)
        current=reload(current);current.turn+=1;current.effect_end_turn();self.assertGreater(current.player_hp,1);before=current.player_hp;current.effect_end_turn();self.assertEqual(current.player_hp,before)

    def test_stockpile_swallow_and_spit_up_use_and_release_saved_defenses(self):
        current=encounter();current.player_hp=1
        current._player_attack(MOVES['stockpile']);current=reload(current);current._player_attack(MOVES['stockpile']);self.assertEqual(current.player_stages['defense'],2)
        current._player_attack(MOVES['swallow']);self.assertGreater(current.player_hp,1);self.assertEqual(current.player_stages['defense'],0);self.assertNotIn('stockpile',current.effect_side(True))
        current=encounter();current._player_attack(MOVES['stockpile']);before=current.wild_hp;current._player_attack(MOVES['spit_up']);self.assertLess(current.wild_hp,before);self.assertNotIn('stockpile',current.effect_side(True))

    def test_attract_oblivious_yawn_and_nightmare(self):
        current=encounter();current.player.gender='male';current.wild_gender='female';current._player_attack(MOVES['attract']);self.assertTrue(current.effect_side(False).get('attracted_by'))
        current=encounter();current.effect_side(False)['ability_override']='Oblivious';current._player_attack(MOVES['taunt']);self.assertNotIn('taunt',current.effect_side(False))
        current=encounter();current._player_attack(MOVES['yawn']);current.effect_end_turn();self.assertEqual(current.wild_status,'');current=reload(current);current.effect_end_turn();self.assertEqual(current.wild_status,'sleep')
        current._player_attack(MOVES['nightmare']);before=current.wild_hp;current.effect_end_turn();self.assertLess(current.wild_hp,before)

    def test_sleep_talk_calls_an_owned_move_without_spending_its_pp(self):
        current=encounter();current.player.moves=('sleep_talk','tackle');current.player.move_pp={'sleep_talk':10,'tackle':8};current.player_status='sleep';current.player_status_turns=3
        current.rng=lambda:HighRoll();before=current.wild_hp;current._player_attack(MOVES['sleep_talk']);self.assertLess(current.wild_hp,before);self.assertEqual(current.player.move_pp['tackle'],8)
        current.player_status='';before=current.wild_hp;current._player_attack(MOVES['sleep_talk']);self.assertEqual(current.wild_hp,before)

    def test_magic_coat_and_snatch_redirect_once_without_recursion(self):
        current=encounter();current._player_attack(MOVES['magic_coat']);current._wild_attack(MOVES['growl']);self.assertEqual(current.wild_stages.get('attack'),-1);self.assertFalse(current.player_stages)
        current=encounter();current._player_attack(MOVES['snatch']);current._wild_attack(MOVES['swords_dance']);self.assertEqual(current.player_stages.get('attack'),2);self.assertFalse(current.wild_stages)

    def test_trick_theft_knock_off_recycle_and_sticky_hold(self):
        current=encounter();current.player.held_item='leftovers';current.wild_native()['held_item']='sitrus_berry';current._player_attack(MOVES['trick']);self.assertEqual(current.held(True),'sitrus_berry');self.assertEqual(current.held(False),'leftovers')
        current=encounter();current.wild_native()['held_item']='leftovers';current._player_attack(MOVES['thief']);self.assertEqual(current.player.held_item,'leftovers');self.assertEqual(current.held(False),'')
        current=encounter();current.effect_side(False)['ability_override']='Sticky Hold';current.wild_native()['held_item']='leftovers';current._player_attack(MOVES['thief']);self.assertEqual(current.player.held_item,'')
        current=encounter();current.wild_native()['held_item']='leftovers';current._player_attack(MOVES['knock_off']);self.assertEqual(current.held(False),'');current.effect_clear(False);self.assertEqual(current.held(False),'')
        current=encounter();current.player.held_item='oran_berry';current.player_hp=1;current.item_check(True);current.player_hp=current.max_hp(current.player);current._player_attack(MOVES['recycle']);self.assertEqual(current.held(True),'oran_berry')

    def test_negative_self_changes_do_not_reduce_the_target(self):
        current=encounter();current._player_attack(MOVES['superpower']);self.assertEqual(current.player_stages.get('attack'),-1);self.assertEqual(current.player_stages.get('defense'),-1);self.assertFalse(current.wild_stages)
        current=encounter();current._player_attack(MOVES['overheat']);self.assertEqual(current.player_stages.get('special_attack'),-2);self.assertFalse(current.wild_stages)

    def test_belly_drum_hail_and_ingrain(self):
        current=encounter();before=current.player_hp;current._player_attack(MOVES['belly_drum']);self.assertEqual(current.player_stages['attack'],6);self.assertEqual(current.player_hp,before-current.max_hp(current.player)//2)
        current=encounter();current._player_attack(MOVES['hail']);current=reload(current);before=current.player_hp;current.effect_end_turn();self.assertLess(current.player_hp,before)
        current=encounter();current.player_hp=1;current._player_attack(MOVES['ingrain']);current.effect_end_turn();self.assertGreater(current.player_hp,1)
        with self.assertRaises(BattleError):current.run()

    def test_focus_punch_fake_out_ice_ball_and_recharge(self):
        current=encounter();current.effect_deal(True,1,move=MOVES['tackle']);before=current.wild_hp;current._player_attack(MOVES['focus_punch']);self.assertEqual(current.wild_hp,before)
        current=encounter();current.effect_side(True)['active_turns']=2;before=current.wild_hp;current._player_attack(MOVES['fake_out']);self.assertEqual(current.wild_hp,before)
        current=encounter();current._player_attack(MOVES['ice_ball']);self.assertEqual(current.effect_forced_move(True),'ice_ball')
        current=encounter();current._player_attack(MOVES['hydro_cannon']);self.assertTrue(current.effect_side(True).get('recharge'))


class TeachingTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self,species=25,moves=('tackle',)):
        owned=OwnedPokemon.create('owned',species,35,seed=4);owned.moves=moves;owned.move_pp={key:MOVES[key].pp for key in moves}
        section=StoredSection({'collection':[owned.raw()],'party':['owned'],'items':{'tm_thunderbolt':1,'hm_surf':1,'heart_scale':1}})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,trades=StoredValue({}));cog.rendered_progression=AsyncMock(return_value=(None,[]))
        return cog,section,SimpleNamespace(id=7)

    async def test_compatible_tm_consumes_with_owned_move_in_one_write(self):
        cog,section,user=self.fixture();success,_,owned=await cog.teach_owned_move(user,'tm','thunderbolt','1');self.assertTrue(success);self.assertIn('thunderbolt',owned.moves);self.assertEqual(section.value['items']['tm_thunderbolt'],0)
        success,_,_=await cog.teach_owned_move(user,'hm','surf','1');self.assertFalse(success);self.assertEqual(section.value['items']['hm_surf'],1)

    async def test_hm_is_reusable_and_teaching_does_not_replace_four_moves(self):
        cog,section,user=self.fixture(7);success,_,owned=await cog.teach_owned_move(user,'hm','surf','1');self.assertTrue(success);self.assertIn('surf',owned.moves);self.assertEqual(section.value['items']['hm_surf'],1)
        cog,section,user=self.fixture(moves=('tackle','growl','thunder_shock','quick_attack'));before=section.value['collection'][0]['moves'][:]
        success,_,owned=await cog.teach_owned_move(user,'tm','thunderbolt','1');self.assertTrue(success);self.assertEqual(section.value['collection'][0]['moves'],before);self.assertEqual(section.value['items']['tm_thunderbolt'],1)
        owned=OwnedPokemon.from_raw(section.value['collection'][0]);self.assertEqual(owned.pending_sources['thunderbolt'],'tm_thunderbolt')
        interaction=SimpleNamespace(user=user,response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock()))
        await cog.resolve_move_choice(interaction,'owned','thunderbolt','tackle');self.assertEqual(section.value['items']['tm_thunderbolt'],0);self.assertIn('thunderbolt',section.value['collection'][0]['moves'])
        await cog.resolve_move_choice(interaction,'owned','thunderbolt','growl');self.assertEqual(section.value['items']['tm_thunderbolt'],0)

    async def test_decline_preserves_tm_and_pending_choice_survives_reload(self):
        cog,section,user=self.fixture(moves=('tackle','growl','thunder_shock','quick_attack'));await cog.teach_owned_move(user,'tm','thunderbolt','1')
        raw=OwnedPokemon.from_raw(copy.deepcopy(section.value['collection'][0])).raw();section.value['collection']=[raw]
        interaction=SimpleNamespace(user=user,response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock()))
        await cog.resolve_move_choice(interaction,'owned','thunderbolt',None);self.assertEqual(section.value['items']['tm_thunderbolt'],1);self.assertFalse(section.value['collection'][0]['pending_moves']);self.assertFalse(section.value['collection'][0]['pending_sources'])
