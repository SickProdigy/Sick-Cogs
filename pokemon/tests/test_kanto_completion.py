"""The original move roster must behave as moves, not catalog placeholders."""
import unittest
from dataclasses import replace
from pokemon.data import MOVES
from pokemon.models import Battle,OwnedPokemon,BattleError
from pokemon.tests.test_effects import encounter,reload,HighRoll


class KantoMoveTests(unittest.TestCase):
    def test_substitute_pays_hp_blocks_damage_and_restores_after_reload(self):
        current=encounter();before=current.player_hp;cost=current.max_hp(current.player)//4
        current._player_attack(MOVES['substitute']);self.assertEqual(current.player_hp,before-cost)
        current=reload(current);before=current.player_hp;current._wild_attack(MOVES['tackle'])
        self.assertEqual(current.player_hp,before)
        self.assertNotIn('damage_received',current.effect_side(True))
        current._wild_attack(MOVES['poison_powder']);self.assertEqual(current.player_status,'')

    def test_screens_and_mist_protect_the_team(self):
        for key,attack in [('reflect','tackle'),('light_screen','water_gun')]:
            plain=encounter();plain.rng=lambda:HighRoll();before=plain.player_hp;plain._wild_attack(MOVES[attack]);damage=before-plain.player_hp
            current=encounter();current.rng=lambda:HighRoll();current._player_attack(MOVES[key]);current=reload(current);current.rng=lambda:HighRoll();before=current.player_hp
            current._wild_attack(MOVES[attack]);self.assertEqual(before-current.player_hp,max(1,damage//2))
        current=encounter();current._player_attack(MOVES['mist']);current._wild_attack(MOVES['growl']);self.assertFalse(current.player_stages)
        current.effect_clear(True);self.assertEqual(current.effect_side(True)['mist'],5)

    def test_leech_seed_and_every_binding_move_have_residuals(self):
        current=encounter();current.player_hp-=20;current._player_attack(MOVES['leech_seed']);current=reload(current)
        before=current.wild_hp;player=current.player_hp;current.effect_end_turn()
        self.assertLess(current.wild_hp,before);self.assertGreater(current.player_hp,player)
        for key in ['bind','wrap','fire_spin','clamp']:
            current=encounter();current.rng=lambda:HighRoll();current._wild_attack(replace(MOVES[key],accuracy=100))
            self.assertIn('binding',current.effect_side(True));before=current.player_hp;current=reload(current);current.effect_end_turn()
            self.assertLess(current.player_hp,before)
            with self.assertRaisesRegex(BattleError,'trapped'):current.run()

    def test_charging_is_persistent_and_dig_changes_targetability(self):
        for key in ['dig','skull_bash','sky_attack','solar_beam']:
            current=encounter();current.player.moves=(key,);current.player.move_pp={key:1};before=current.wild_hp
            current._player_attack(MOVES[key]);self.assertEqual(current.wild_hp,before)
            current=reload(current);self.assertEqual(current.effect_forced_move(True),key)
            current.rng=lambda:HighRoll();current._player_attack(replace(MOVES[key],accuracy=100));self.assertLess(current.wild_hp,before)
            self.assertNotIn('charge',current.effect_side(True))
        current=encounter();current._player_attack(MOVES['dig']);before=current.player_hp
        current._wild_attack(MOVES['tackle']);self.assertEqual(current.player_hp,before)
        current._wild_attack(MOVES['earthquake']);self.assertLess(current.player_hp,before)
        current=encounter();current._player_attack(MOVES['sunny_day']);before=current.wild_hp;current._player_attack(MOVES['solar_beam']);self.assertLess(current.wild_hp,before)

    def test_recharge_and_rampage_do_not_spend_extra_pp(self):
        current=encounter();current.player.moves=('hyper_beam',);current.player.move_pp={'hyper_beam':1};current._wild_attack=lambda move:'waited';current.rng=lambda:HighRoll()
        current.use_move(0)
        if current.state=='active':
            current=reload(current);current._wild_attack=lambda move:'waited';before=current.wild_hp;current.use_move(0)
            self.assertEqual(current.wild_hp,before);self.assertEqual(current.player.move_pp['hyper_beam'],0)
            self.assertIn('recharge',current.last_action)
        for key in ['thrash','petal_dance']:
            current=encounter();current.rng=lambda:HighRoll();current._player_attack(MOVES[key]);self.assertEqual(current.effect_forced_move(True),key)
            while current.effect_side(True).get('rampage'):
                current.wild_hp=current.wild_max_hp;current=reload(current);current.rng=lambda:HighRoll();current._player_attack(MOVES[key])
            self.assertGreater(current.player_confusion_turns,0)

    def test_transform_copies_battle_stats_moves_and_types_without_mutating_ownership(self):
        current=encounter(132,25);original=current.player.raw();maximum=current.max_hp(current.player)
        current._player_attack(MOVES['transform']);current=reload(current)
        self.assertEqual(current.effect_species_id(True),25);self.assertEqual(current.effect_types(True),('electric',))
        self.assertEqual(current.effect_stat(True,'speed'),current.effect_stat(False,'speed'))
        self.assertEqual(current.effect_moves(True),current.effect_moves(False))
        self.assertTrue(all(value==5 for value in current.effect_pp(True).values()))
        self.assertEqual(current.max_hp(current.player),maximum)
        self.assertEqual(current.player.species_id,132);self.assertEqual(current.player.moves,tuple(original['moves']))
        self.assertEqual(current.persistent_party_raw(current.player)['moves'],original['moves'])
        current.effect_clear(True);self.assertEqual(current.effect_species_id(True),132)

    def test_counter_disable_and_sleep_dependent_dream_eater(self):
        current=encounter();current.effect_deal(True,9,move=MOVES['tackle']);before=current.wild_hp;current._player_attack(MOVES['counter']);self.assertEqual(current.wild_hp,before-18)
        current=encounter();current.effect_side(False).update(moves=['tackle'],last_move='tackle');current.wild_pp={'tackle':10}
        current._player_attack(MOVES['disable']);current=reload(current);self.assertEqual(current.effect_moves(False),('struggle',))
        current=encounter();before=current.wild_hp;current._player_attack(MOVES['dream_eater']);self.assertEqual(current.wild_hp,before)
        current.wild_status='sleep';current.player_hp-=20;before=current.player_hp;current._player_attack(MOVES['dream_eater']);self.assertGreater(current.player_hp,before)

    def test_explosions_jumping_crash_rage_and_focus_energy(self):
        for key in ['explosion','self_destruct']:
            current=encounter();current.effect_side(False)['protect']=True;current._player_attack(MOVES[key]);self.assertEqual(current.player_hp,0)
        for key in ['jump_kick','high_jump_kick']:
            current=encounter();before=current.player_hp;current._player_attack(replace(MOVES[key],accuracy=0));self.assertEqual(current.player_hp,before-current.max_hp(current.player)//2)
        current=encounter();current._player_attack(MOVES['rage']);current.effect_deal(True,1,move=MOVES['tackle']);self.assertEqual(current.player_stages['attack'],1)
        current._player_attack(MOVES['focus_energy']);self.assertTrue(current.effect_side(True)['focus_energy'])

    def test_metronome_mirror_move_conversion_pay_day_and_tri_attack(self):
        current=encounter();current.rng=lambda:HighRoll();before=current.wild_hp;current._wild_attack(MOVES['water_gun']);current._player_attack(MOVES['mirror_move']);self.assertLess(current.wild_hp,before)
        current=encounter(137);current.player.moves=('water_gun','conversion');current._player_attack(MOVES['conversion']);self.assertEqual(current.effect_types(True),('water',))
        current=encounter();text=current._player_attack(MOVES['metronome']);self.assertIn('called',text);self.assertNotIn('called_action',current.effects)
        current=encounter();current.rng=lambda:HighRoll();current._player_attack(MOVES['pay_day']);self.assertEqual(current.effects['pay_day'],current.player.level*5)
        current=encounter();current.rng=lambda:HighRoll();current._player_attack(MOVES['tri_attack']);self.assertIn(current.wild_status,{'burn','freeze','paralysis'})

    def test_phazing_changes_saved_team_slot_and_suction_cups_blocks_it(self):
        current=encounter();current.battle_kind='gym';current.initialize_opponents([(19,35),(25,35)])
        current.effect_side(False)['ability_override']='';current._player_attack(MOVES['roar'])
        self.assertEqual(current.opponent_index,1);self.assertEqual(reload(current).wild_species_id,25)
        current.effect_side(False)['ability_override']='Suction Cups';current._player_attack(MOVES['whirlwind']);self.assertEqual(current.opponent_index,1)
        current=encounter();current.battle_kind='gym';second=OwnedPokemon.create('second',25,35,seed=8);second.ability='';current.party.append(second);current.party_hp[second.instance_id]=current.max_hp(second)
        current._wild_attack(MOVES['roar']);self.assertEqual(current.player.instance_id,'second');self.assertEqual(reload(current).player.instance_id,'second')

    def test_fixed_damage_ignores_screens_but_respects_type_immunity(self):
        current=encounter(wild_id=25);current.effect_side(False)['reflect']=5;before=current.wild_hp
        current._player_attack(MOVES['seismic_toss']);self.assertEqual(before-current.wild_hp,current.player.level)
        current=encounter(wild_id=92);before=current.wild_hp;current._player_attack(MOVES['seismic_toss']);self.assertEqual(current.wild_hp,before)
        current=encounter();current.wild_hp=1;current._player_attack(MOVES['super_fang']);self.assertEqual(current.wild_hp,0)

    def test_multi_hit_rolls_critical_per_hit_and_skill_link_reaches_five(self):
        current=encounter();current.wild_hp=999;current.effect_max_hp=lambda player:999;current.player.ability='Skill Link'
        class CountRoll:
            critical=0
            def randrange(self,n):
                if n==24:self.critical+=1
                return n-1
        rng=CountRoll();current.rng=lambda:rng
        current._player_attack(replace(MOVES['double_slap'],accuracy=100));self.assertEqual(rng.critical,5)

    def test_speed_stages_affect_turn_order(self):
        current=encounter();before=current.combat_speed(True);current.player_stages['speed']=2
        self.assertEqual(current.combat_speed(True),before*2)

    def test_rest_fails_when_healthy_or_sleep_immune(self):
        current=encounter();current._player_attack(MOVES['rest']);self.assertEqual(current.player_status,'')
        current.player_hp-=10;current.player.ability='Insomnia';current._player_attack(MOVES['rest']);self.assertEqual(current.player_status,'')
        current.player.ability='Early Bird';current.player_status='poison';current._player_attack(MOVES['rest'])
        self.assertEqual(current.player_hp,current.max_hp(current.player));self.assertEqual((current.player_status,current.player_status_turns),('sleep',1))
