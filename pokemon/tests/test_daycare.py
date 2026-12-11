"""Day Care compatibility, deterministic inheritance and atomic ownership."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from pokemon.data import SPECIES,MOVE_ACQUISITION,MOVES
from pokemon.models import OwnedPokemon,BattleError
from pokemon.daycare import breeding_pair,egg_species,create_egg,advance_daycare,MAX_EGGS
from pokemon.pokemon import Pokemon
from pokemon.tests.test_cog import StoredSection,StoredValue
from pokemon.tests.test_effects import encounter,reload


def parent(identity,sid,gender,held=''):
    owned=OwnedPokemon.create(identity,sid,30,seed=3);owned.gender=gender;owned.held_item=held;owned.in_daycare=True
    return owned


class BreedingTests(unittest.TestCase):
    def test_egg_group_gender_ditto_and_undiscovered_rules(self):
        female=parent('a',25,'female');male=parent('b',25,'male');ditto=parent('ditto',132,'genderless')
        self.assertIsNotNone(breeding_pair([female,male])[0]);self.assertIsNotNone(breeding_pair([male,ditto])[0])
        self.assertIsNotNone(breeding_pair([parent('magnet',81,'genderless'),ditto])[0])
        for pair in [[male,parent('same',25,'male')],[ditto,parent('ditto2',132,'genderless')],[female,parent('other',72,'male')],[parent('baby',172,'female'),ditto],[parent('mew',151,'genderless'),ditto]]:self.assertIsNone(breeding_pair(pair)[0])

    def test_roots_stay_within_kanto_johto_and_include_babies(self):
        for sid,expected in [(26,172),(242,113),(122,122),(143,143),(125,239),(106,236),(169,41)]:self.assertEqual(egg_species(sid),expected)
        for sid in range(1,252):self.assertLessEqual(egg_species(sid),251)

    def test_genome_is_pre_rolled_and_inherits_three_distinct_ivs_and_everstone(self):
        female=parent('a',25,'female','everstone');female.nature='Modest';male=parent('b',25,'male')
        female.ivs={key:31 for key in female.ivs};male.ivs={key:30 for key in male.ivs}
        first=create_egg([female,male],123,1);second=create_egg([female,male],123,1)
        self.assertEqual(first,second);self.assertEqual(first['pokemon']['nature'],'Modest');self.assertEqual(first['pokemon']['species_id'],172)
        self.assertGreaterEqual(sum(value in {30,31} for value in first['pokemon']['ivs'].values()),3)
        self.assertNotEqual(first['id'],create_egg([female,male],123,2)['id'])

    def test_egg_moves_and_father_tm_moves_are_inherited_without_duplicates(self):
        female=parent('a',25,'female');male=parent('b',25,'male');egg_keys=MOVE_ACQUISITION['172']['egg']
        self.assertTrue(egg_keys);key=egg_keys[0];male.moves=(key,'thunderbolt')
        egg=create_egg([female,male],5,1)['pokemon'];self.assertIn(key,egg['moves']);self.assertIn('thunderbolt',egg['moves']);self.assertEqual(len(egg['moves']),len(set(egg['moves'])));self.assertLessEqual(len(egg['moves']),4)
        self.assertTrue(all(key in MOVES for key in egg['moves']))

    def test_progress_is_bounded_and_new_eggs_do_not_advance_on_creation(self):
        female=parent('a',25,'female');male=parent('b',25,'male');conf={'collection':[female.raw(),male.raw()],'party':[],'daycare':{'parents':['a','b'],'seed':5,'eggs':[],'progress':0,'sequence':0}}
        current=encounter();current.state='won'
        for _ in range(5):advance_daycare(conf,current)
        self.assertEqual(len(conf['daycare']['eggs']),1);cycles=conf['daycare']['eggs'][0]['cycles_remaining'];self.assertGreater(cycles,0)
        restored=copy.deepcopy(conf);advance_daycare(restored,current);self.assertEqual(restored['daycare']['eggs'][0]['cycles_remaining'],cycles-1)
        conf['daycare']['eggs']=[create_egg([female,male],5,index) for index in range(MAX_EGGS)]
        for _ in range(20):advance_daycare(conf,current)
        self.assertEqual(len(conf['daycare']['eggs']),MAX_EGGS);self.assertLessEqual(conf['daycare']['progress'],5)

    def test_recorded_battle_replay_advances_once_and_running_does_not_advance(self):
        female=parent('a',25,'female');male=parent('b',25,'male');conf={'collection':[female.raw(),male.raw()],'party':[],'daycare':{'parents':['a','b'],'seed':5,'eggs':[],'progress':0,'sequence':0}}
        current=encounter();current.state='won';cog=Pokemon.__new__(Pokemon)
        cog.record_battle_result(conf,current);cog.record_battle_result(conf,reload(current));self.assertEqual(conf['daycare']['progress'],1)
        current.encounter_id+=1;current.state='ran';cog.record_battle_result(conf,current);self.assertEqual(conf['daycare']['progress'],1)

    def test_flame_body_accelerates_existing_eggs_only(self):
        female=parent('a',25,'female');male=parent('b',25,'male');warm=OwnedPokemon.create('warm',126,30,seed=3);warm.ability='Flame Body'
        egg=create_egg([female,male],5,1);egg['cycles_remaining']=5;conf={'collection':[warm.raw()],'party':['warm'],'daycare':{'parents':[],'eggs':[egg]}}
        current=encounter();current.state='won';advance_daycare(conf,current);self.assertEqual(conf['daycare']['eggs'][0]['cycles_remaining'],3)


class DayCareFlowTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        female=parent('a',25,'female');male=parent('b',25,'male');lead=OwnedPokemon.create('lead',4,10,seed=1)
        female.in_daycare=male.in_daycare=False;female.current_hp=1;female.held_item='everstone'
        section=StoredSection({'collection':[lead.raw(),female.raw(),male.raw()],'party':['lead','a','b'],'items':{}})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,trades=StoredValue({}));cog.vip_capacity=AsyncMock(return_value=246)
        return cog,section,SimpleNamespace(id=7)

    async def test_deposit_withdraw_preserve_health_traits_and_keep_active_party(self):
        cog,section,user=self.fixture();before=copy.deepcopy(section.value['collection'][1]);success,_=await cog.daycare_deposit_owned(user,'a');self.assertTrue(success)
        raw=section.value['collection'][1];self.assertTrue(raw['in_daycare']);self.assertNotIn('a',section.value['party']);self.assertEqual(raw['current_hp'],1);self.assertEqual(raw['held_item'],'everstone')
        self.assertTrue((await cog.daycare_deposit_owned(user,'b'))[0]);self.assertFalse((await cog.daycare_deposit_owned(user,'lead'))[0])
        self.assertTrue((await cog.daycare_withdraw_owned(user,1))[0]);raw=section.value['collection'][1];self.assertFalse(raw['in_daycare']);self.assertIn('a',section.value['party']);self.assertEqual({key:value for key,value in raw.items() if key!='in_daycare'},{key:value for key,value in before.items() if key!='in_daycare'})

    async def test_parent_cannot_equip_teach_enter_party_or_be_released(self):
        cog,section,user=self.fixture();await cog.daycare_deposit_owned(user,'a');before=copy.deepcopy(section.value)
        self.assertFalse((await cog.apply_held_item(user,None,'a'))[0]);self.assertFalse((await cog.teach_owned_move(user,'tm','thunderbolt','a'))[0])
        response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock());interaction=SimpleNamespace(user=user,response=response)
        await cog.place_collection_pokemon(interaction,'a');self.assertEqual(section.value,before)
        await cog.release_collection_pokemon(interaction,'a','Pikachu');self.assertEqual(section.value,before)

    async def test_ready_egg_respects_capacity_and_replayed_request_cannot_hatch_next_egg(self):
        cog,section,user=self.fixture();parents=[parent('a',25,'female'),parent('b',25,'male')];egg=create_egg(parents,5,1);egg['cycles_remaining']=0;egg2=create_egg(parents,5,2);egg2['cycles_remaining']=0
        section.value['daycare']={'parents':[],'eggs':[egg,egg2]};cog.vip_capacity=AsyncMock(return_value=3)
        self.assertFalse((await cog.hatch_daycare_egg(user,1,request_id='one'))[0]);self.assertEqual(len(section.value['daycare']['eggs']),2)
        cog.vip_capacity=AsyncMock(return_value=246);success,_,owned=await cog.hatch_daycare_egg(user,1,request_id='one');self.assertTrue(success);self.assertEqual(owned.origin,'daycare');self.assertIn(172,section.value['pokedex_caught'])
        self.assertFalse((await cog.hatch_daycare_egg(user,1,request_id='one'))[0]);self.assertEqual(len(section.value['daycare']['eggs']),1);self.assertEqual(len(section.value['collection']),4)

    async def test_failed_hatch_write_keeps_egg_and_collection_for_recovery(self):
        cog,section,user=self.fixture();egg=create_egg([parent('a',25,'female'),parent('b',25,'male')],5,1);egg['cycles_remaining']=0;section.value['daycare']={'parents':[],'eggs':[egg]};before=copy.deepcopy(section.value)
        section.set=AsyncMock(side_effect=RuntimeError('write failed'))
        with self.assertRaises(RuntimeError):await cog.hatch_daycare_egg(user,1,request_id='one')
        self.assertEqual(section.value,before)

    async def test_trade_reservations_and_active_battles_block_deposits(self):
        cog,section,user=self.fixture();before=copy.deepcopy(section.value)
        cog.config.trades=StoredValue({'1':{'state':'offered','offered_id':'a'}})
        self.assertFalse((await cog.daycare_deposit_owned(user,'a'))[0]);self.assertEqual(section.value,before)
        cog.config.trades=StoredValue({});cog.battles={1:SimpleNamespace(user_id=user.id,state='active')}
        self.assertFalse((await cog.daycare_deposit_owned(user,'a'))[0]);self.assertEqual(section.value,before)

    async def test_parent_reservation_is_rechecked_when_a_trade_settles(self):
        cog,section,user=self.fixture();await cog.daycare_deposit_owned(user,'a')
        other=StoredSection({'collection':[OwnedPokemon.create('other',7,10,seed=2).raw()],'party':['other']})
        cog.config.user_from_id=lambda uid:section if uid==7 else other
        cog.config.trades=StoredValue({'1':{'state':'offered','offerer_id':7,'recipient_id':8,'offered_id':'a','requested_id':'other'}})
        before=copy.deepcopy(section.value);result=await cog.settle_trade(1);self.assertEqual(result['state'],'invalid');self.assertEqual(section.value,before)
