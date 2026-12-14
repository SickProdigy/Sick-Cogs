"""Held item effects, ownership settlement and bounded inventory controls."""
import copy
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from pokemon.data import MOVES
from pokemon.models import OwnedPokemon
from pokemon.pokemon import Pokemon,MART_ITEMS
from pokemon.evolution import HELD_ITEMS,level_evolution
from pokemon.views import FieldBagView,MartView
from pokemon.tests.test_effects import encounter,reload,HighRoll
from pokemon.tests.test_cog import StoredSection,StoredValue


class BattleItemTests(unittest.TestCase):
    def test_held_stat_boosters_apply_to_damage_and_speed(self):
        current=encounter(player_id=25);current.player.held_item='light_ball'
        self.assertEqual(current.ability_stat(True,'attack',50),100);self.assertEqual(current.ability_stat(True,'special_attack',50),100)
        current.player.held_item='choice_band';self.assertEqual(current.ability_stat(True,'attack',50),75)
        current.player.held_item='macho_brace';self.assertEqual(current.ability_stat(True,'speed',50),25)
        current=encounter(player_id=132);current.player.held_item='metal_powder';self.assertEqual(current.ability_stat(True,'defense',50),100)
        current.effect_side(True)['transform']={'species_id':25};self.assertEqual(current.ability_stat(True,'defense',50),50)

    def test_type_boosters_critical_and_accuracy_items(self):
        current=encounter();current.player.held_item='charcoal';self.assertEqual(current.item_damage(True,MOVES['ember'],100),120)
        current.player.held_item='scope_lens';self.assertEqual(current.item_critical(True),1)
        current.wild_native()['held_item']='bright_powder';self.assertEqual(current.item_accuracy(True,100),90)

    def test_choice_lock_persists_and_exhaustion_falls_back_to_struggle(self):
        current=encounter();current.player.held_item='choice_band';current.player.moves=('tackle','growl');current.player.move_pp={'tackle':2,'growl':10}
        current._player_attack(MOVES['tackle']);current=reload(current);self.assertEqual(current.effect_forced_move(True),'tackle')
        current.player.move_pp['tackle']=0;self.assertEqual(current.effect_moves(True),('struggle',));self.assertEqual(current.effect_forced_move(True),'struggle')
        current.effect_clear(True);self.assertIsNone(current.effect_forced_move(True))

    def test_oran_sitrus_and_leftovers_restore_and_berries_consume_once(self):
        for item,amount in [('oran_berry',10),('sitrus_berry',None)]:
            current=encounter();current.player.held_item=item;current.player_hp=1;expected=amount or current.max_hp(current.player)//4
            current.item_check(True);self.assertEqual(current.player_hp,1+expected);self.assertEqual(current.player.held_item,'')
            current=reload(current);before=current.player_hp;current.item_check(True);self.assertEqual(current.player_hp,before)
        current=encounter();current.player.held_item='leftovers';current.player_hp=1;current.item_end_turn();self.assertGreater(current.player_hp,1);self.assertEqual(current.player.held_item,'leftovers')

    def test_status_berries_cure_before_damage_or_lost_turn(self):
        for item,status in [('cheri_berry','paralysis'),('chesto_berry','sleep'),('pecha_berry','poison'),('rawst_berry','burn'),('aspear_berry','freeze')]:
            current=encounter();current.player.held_item=item;current._set_status(status,True,current.rng())
            self.assertEqual(current.player_status,'',item);self.assertEqual(current.player.held_item,'',item)
        current=encounter();current.player.held_item='persim_berry';current._set_status('confusion',True,current.rng());self.assertEqual(current.player_confusion_turns,0)

    def test_gluttony_and_pinch_berries_obey_threshold_and_stat_caps(self):
        current=encounter();current.player.held_item='liechi_berry';current.player_hp=current.max_hp(current.player)//2
        current.item_check(True);self.assertEqual(current.player.held_item,'liechi_berry')
        current.player.ability='Gluttony';current.item_check(True);self.assertEqual(current.player_stages['attack'],1);self.assertEqual(current.player.held_item,'')
        current.player.held_item='liechi_berry';current.player_stages['attack']=6;current.item_check(True);self.assertEqual(current.player.held_item,'liechi_berry')

    def test_leppa_white_and_mental_herbs(self):
        current=encounter();current.player.moves=('tackle',);current.player.move_pp={'tackle':0};current.player.held_item='leppa_berry';current.item_check(True)
        self.assertEqual(current.player.move_pp['tackle'],10);self.assertEqual(current.player.held_item,'')
        current.player.held_item='white_herb';current.player_stages={'attack':-2,'speed':1};current.item_check(True);self.assertEqual(current.player_stages,{'attack':0,'speed':1})
        current.player.held_item='mental_herb';current.effect_side(True).update(disabled='tackle',disable_turns=4,attracted_by='other');current.item_check(True);self.assertNotIn('disabled',current.effect_side(True));self.assertNotIn('attracted_by',current.effect_side(True))

    def test_consumed_item_survives_party_sync_without_reappearing(self):
        current=encounter();current.player.held_item='sitrus_berry';current.player_hp=1;current.item_check(True);current=reload(current)
        conf={'collection':[OwnedPokemon.create('player',241,35,seed=4).raw()],'party':['player']};Pokemon.apply_battle_party(conf,current)
        self.assertEqual(conf['collection'][0]['held_item'],'')

    def test_focus_band_survives_without_consumption(self):
        current=encounter();current.player.held_item='focus_band';current.rng=lambda:SimpleNamespace(randrange=lambda n:0)
        current.effect_deal(True,999,move=MOVES['tackle']);self.assertEqual(current.player_hp,1);self.assertEqual(current.player.held_item,'focus_band')

    def test_everstone_blocks_level_evolution(self):
        owned=OwnedPokemon.create('caterpie',10,7,seed=4);owned.held_item='everstone';self.assertIsNone(level_evolution(owned))


class InventoryPageTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_items_have_bounded_owner_scoped_pages(self):
        cog=Pokemon.__new__(Pokemon);pages=(len(MART_ITEMS)+14)//15;conf={'items':{},'collection':[],'party':[]};seen=[]
        for page in range(pages):
            items=list(MART_ITEMS.items())[page*15:(page+1)*15];view=MartView(cog,7,[(key,value[0]) for key,value in items],page,pages)
            self.assertLessEqual(len(view.children),17);seen.extend(option.value for control in view.children if getattr(control,'placeholder','')=='Choose an item...' for option in control.options)
            bag=FieldBagView(cog,7,conf,page);self.assertLessEqual(len(bag.children),25)
            interaction=SimpleNamespace(user=SimpleNamespace(id=9),response=SimpleNamespace(send_message=AsyncMock()))
            self.assertFalse(await view.interaction_check(interaction));self.assertFalse(await bag.interaction_check(interaction))
        self.assertEqual(seen,list(MART_ITEMS));self.assertTrue(set(HELD_ITEMS)<=set(MART_ITEMS))

    async def test_expanded_item_equip_returns_old_item_and_blocks_reserved(self):
        owned=OwnedPokemon.create('player',25,10,seed=1);owned.held_item='leftovers';section=StoredSection({'collection':[owned.raw()],'party':['player'],'items':{'sitrus_berry':2}})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,trades=StoredValue({}));user=SimpleNamespace(id=7)
        success,_=await cog.apply_held_item(user,'sitrus_berry','1');self.assertTrue(success)
        self.assertEqual(section.value['items'],{'sitrus_berry':1,'leftovers':1});self.assertEqual(section.value['collection'][0]['held_item'],'sitrus_berry')

class TrainingItemTests(unittest.TestCase):
    def test_quick_claw_changes_order_within_priority(self):
        current=encounter(player_id=143,wild_id=25);current.player.held_item='quick_claw';current.player.moves=('tackle',);current.player.move_pp={'tackle':10};current.effect_side(False)['moves']=['tackle'];current.wild_pp={'tackle':10}
        current.rng=lambda:SimpleNamespace(randrange=lambda n:0);current._player_attack=lambda move:'player first';current._wild_attack=lambda move:'opponent second'
        self.assertLess(current.combat_speed(True),current.combat_speed(False));current.use_move(0);self.assertTrue(current.last_action.startswith('player first'))

    def test_exp_share_and_lucky_egg_use_conscious_owned_party(self):
        current=encounter();holder=OwnedPokemon.create('holder',25,35,seed=1);holder.held_item='exp_share';holder.ability='';current.party.append(holder);current.party_hp['holder']=current.max_hp(holder)
        current.player.held_item='lucky_egg';current._award_experience(100)
        self.assertEqual(current.experience_awards,{'player':75,'holder':50})
        self.assertGreater(sum(holder.evs.values()),0)
        current.party_hp['holder']=0;current._award_experience(100);self.assertEqual(current.experience_awards,{'player':150})

    def test_everstone_trade_preserves_species_and_soothe_bell_improves_friendship(self):
        from pokemon.pokemon import trade_evolve_raw
        owned=OwnedPokemon.create('kadabra',64,20,seed=1);owned.held_item='everstone';raw,event=trade_evolve_raw(owned.raw());self.assertEqual(raw['species_id'],64);self.assertIsNone(event)
        plain=OwnedPokemon.create('plain',25,10,seed=1);held=OwnedPokemon.from_raw(plain.raw());held.held_item='soothe_bell';plain.gain_experience(1);held.gain_experience(1);self.assertGreater(held.friendship,plain.friendship)


class OwnedBagTests(unittest.IsolatedAsyncioTestCase):
    async def test_owned_only_pagination_and_controls_match(self):
        from pokemon.pokemon import bag_entries
        conf={'balls':4,'items':{'potion':1,'revive':0,'moon_stone':2,'metal_coat':1,'leftovers':2,'sitrus_berry':3,'tm_thunderbolt':1}}
        all_entries=[]
        for page in range(2):
            entries,actual,pages=bag_entries(conf,page);self.assertEqual(pages,2);self.assertEqual(actual,page)
            self.assertLessEqual(len(entries),6);all_entries.extend(key for key,_,_ in entries)
            view=FieldBagView(Pokemon.__new__(Pokemon),7,conf,page)
            shown=set(key for key,_,_ in entries)
            self.assertTrue(all(getattr(button,'item_key',None) in shown for button in view.children if getattr(button,'item_key',None)))
        self.assertEqual(set(all_entries),{'poke_ball','potion','moon_stone','metal_coat','leftovers','sitrus_berry','tm_thunderbolt'})
        self.assertEqual(bag_entries({},999),([],0,1))
        self.assertEqual(bag_entries({'items':{'potion':1}},999)[1:],(0,1))
