"""Actual battle effects for ability, nature, EV and wild-genome support."""
import unittest
from dataclasses import replace
from pokemon.data import MOVES
from pokemon.models import OwnedPokemon,pokemon_max_hp,BattleError
from pokemon.training import stat_value,grant_effort
from pokemon.tests.test_effects import encounter,reload,HighRoll


def fixture(own='',other=''):
    current=encounter();current.player.ability=own;current.effect_side(False)['ability_override']=other
    return current


class TrainingTests(unittest.TestCase):
    def test_known_modern_stats_and_legal_effort_caps(self):
        owned=OwnedPokemon.create('training',1,50,seed=1);owned.nature='Adamant';owned.ivs={key:31 for key in owned.ivs};owned.evs.update(hp=252,attack=252,speed=6)
        self.assertEqual((stat_value(owned,'hp'),stat_value(owned,'attack'),stat_value(owned,'special_attack')),(152,111,76))
        owned.evs={key:0 for key in owned.evs};owned.evs['speed']=251
        self.assertEqual(grant_effort(owned,41),{'speed':1});self.assertFalse(grant_effort(owned,41));self.assertEqual(owned.evs['speed'],252)
        owned.evs.update(attack=252,special_attack=252,speed=5)
        self.assertEqual(grant_effort(owned,41),{'speed':1});self.assertEqual(sum(owned.evs.values()),510)

    def test_wild_genome_matches_the_captured_owned_pokemon(self):
        current=fixture();native=current.wild_native();current.state='caught';caught=current.caught('caught')
        self.assertEqual(caught.ivs,native['ivs']);self.assertEqual(caught.nature,native['nature']);self.assertEqual(caught.ability,native['ability'])
        self.assertEqual(current.wild_max_hp,pokemon_max_hp(caught));self.assertEqual(reload(current).wild_native(),native)


class AbilityTests(unittest.TestCase):
    def test_status_immunities(self):
        for ability,status in [('Immunity','poison'),('Limber','paralysis'),('Water Veil','burn'),('Magma Armor','freeze'),('Insomnia','sleep'),('Vital Spirit','sleep'),('Own Tempo','confusion'),('Inner Focus','flinch')]:
            current=fixture('',ability)
            self.assertEqual(current._set_status(status,False,current.rng()),'',ability)
        current=fixture('','Leaf Guard');current.effects['weather']={'kind':'sun','turns':5}
        self.assertEqual(current._set_status('poison',False,current.rng()),'')

    def test_type_immunities_absorption_and_mold_breaker(self):
        for ability,key in [('Levitate','earthquake'),('Water Absorb','water_gun'),('Volt Absorb','thunder_shock'),('Flash Fire','ember'),('Lightning Rod','thunder_shock'),('Dry Skin','water_gun')]:
            current=fixture('',ability);current.wild_hp-=10;before=current.wild_hp
            current._player_attack(MOVES[key]);self.assertGreaterEqual(current.wild_hp,before,ability)
        current=fixture('Mold Breaker','Levitate');before=current.wild_hp;current._player_attack(MOVES['earthquake']);self.assertLess(current.wild_hp,before)
        current=fixture('','Soundproof');current._player_attack(MOVES['sing']);self.assertEqual(current.wild_status,'')

    def test_neutralizing_gas_suppresses_other_abilities(self):
        current=fixture('Huge Power','Neutralizing Gas');self.assertEqual(current.ability(True),'')
        current.wild_hp=0;self.assertEqual(current.ability(True),'huge_power')

    def test_entry_abilities_and_trace_are_restart_safe(self):
        current=fixture('Trace','Intimidate');current.effect_begin_turn()
        self.assertEqual(current.ability(True),'intimidate');self.assertEqual(current.player_stages['attack'],-1);self.assertEqual(current.wild_stages['attack'],-1)
        current=reload(current);current.effect_begin_turn();self.assertEqual(current.player_stages['attack'],-1)
        current=fixture('Competitive','Intimidate');current.effect_begin_turn();self.assertEqual(current.player_stages['special_attack'],2)
        current=fixture('Download','');current.effect_begin_turn();self.assertTrue(current.player_stages)
        current=fixture('Sand Stream','');current.effect_begin_turn();self.assertEqual(current.active_weather(),'sand')

    def test_stat_abilities_weather_speed_and_quick_feet(self):
        for ability,stat,factor in [('Huge Power','attack',2),('Hustle','attack',1.5),('Chlorophyll','speed',2),('Swift Swim','speed',2),('Solar Power','special_attack',1.5)]:
            current=fixture(ability);current.effects['weather']={'kind':'rain' if ability=='Swift Swim' else 'sun','turns':5}
            self.assertEqual(current.ability_stat(True,stat,100),int(100*factor))
        current=fixture('Guts');current.player_status='burn';self.assertEqual(current.ability_stat(True,'attack',100),150)
        current=fixture('Quick Feet');before=current.combat_speed(True);current.player_status='paralysis';self.assertGreaterEqual(current.combat_speed(True),before)
        current=fixture('Chlorophyll','Cloud Nine');current.effects['weather']={'kind':'sun','turns':5};self.assertEqual(current.ability_stat(True,'speed',100),100)

    def test_pressure_takes_extra_pp_and_no_guard_ignores_accuracy(self):
        current=fixture('','Pressure');current.player.moves=('tackle',);current.player.move_pp={'tackle':5};current.use_move(0);self.assertEqual(current.player.move_pp['tackle'],3)
        current=fixture('No Guard');before=current.wild_hp;current._player_attack(replace(MOVES['tackle'],accuracy=0));self.assertLess(current.wild_hp,before)

    def test_shadow_tag_arena_trap_magnet_pull_and_run_away(self):
        current=fixture('','Shadow Tag');self.assertTrue(current.ability_trapped(True))
        with self.assertRaises(BattleError):current.run()
        current.player.ability='Run Away';current.run();self.assertEqual(current.state,'ran')
        current=fixture('','Arena Trap');self.assertTrue(current.ability_trapped(True));current.effect_side(True)['types']=['flying'];self.assertFalse(current.ability_trapped(True))
        current=fixture('','Magnet Pull');self.assertFalse(current.ability_trapped(True));current.effect_side(True)['types']=['steel'];self.assertTrue(current.ability_trapped(True))

    def test_magic_guard_sturdy_and_damp(self):
        current=fixture('Magic Guard');before=current.player_hp;current.effect_deal(True,99,direct=False,reason='weather');self.assertEqual(current.player_hp,before)
        current.effect_deal(True,10,direct=False);self.assertEqual(current.player_hp,before-10)
        current=fixture('','Sturdy');current.effect_deal(False,999,move=MOVES['tackle']);self.assertEqual(current.wild_hp,1)
        current=fixture('','Damp');before=current.player_hp;current._player_attack(MOVES['explosion']);self.assertEqual(current.player_hp,before)

    def test_shield_dust_blocks_secondary_status_but_not_status_moves(self):
        current=fixture('','Shield Dust');current.wild_level=100;current.wild_hp=current.wild_max_hp;current.rng=lambda:HighRoll()
        current._player_attack(replace(MOVES['body_slam'],status_chance=100));self.assertEqual(current.wild_status,'')
        current._player_attack(MOVES['poison_powder']);self.assertEqual(current.wild_status,'poison')

    def test_synchronize_natural_cure_and_end_turn_recovery(self):
        current=fixture('','Synchronize');current._set_status('poison',False,current.rng());self.assertEqual(current.player_status,'poison')
        current=fixture('Natural Cure');other=OwnedPokemon.create('other',7,35,seed=1);current.initialize_party([current.player,other]);old=current.player.instance_id;current.player_status='poison';current.switch_to(1);self.assertEqual(current.party_status[old],'')
        current=fixture('Hydration');current.player_status='burn';current.effects['weather']={'kind':'rain','turns':5};current.ability_end_turn();self.assertEqual(current.player_status,'')
        current=fixture('Speed Boost');current.ability_end_turn();self.assertEqual(current.player_stages['speed'],1)
