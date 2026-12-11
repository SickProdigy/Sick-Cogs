"""Behavior and recovery coverage for the Johto special-move engine."""
import copy
import asyncio
import random
import unittest
from dataclasses import replace

from pokemon.data import MOVES, SPECIES
from pokemon.models import Battle, BattleError, OwnedPokemon, pokemon_max_hp
from pokemon.pokemon import Pokemon


def encounter(player_id=241,wild_id=19):
    player=OwnedPokemon.create("player",player_id,35,seed=4)
    current=Battle(900,42,1,2,3,player,wild_id,35,pokemon_max_hp(player),1,seed=92)
    current.player.ability="";current.effect_side(False)["ability_override"]=""
    current.wild_hp=current.wild_max_hp
    return current


def reload(current):return Battle.from_raw(current.raw())


class HighRoll:
    def randrange(self,n):return 0 if n==100 else n-1


class SpecialEffectsTests(unittest.TestCase):
    def test_protect_detect_and_endure(self):
        for name in ("protect","detect"):
            current=encounter();before=current.player_hp
            current._player_attack(MOVES[name]);current=reload(current)
            self.assertIn("protected",current._wild_attack(MOVES["tackle"]))
            self.assertEqual(current.player_hp,before)
            current.effect_begin_turn();current._wild_attack(MOVES["tackle"])
            self.assertLess(current.player_hp,before)
        current=encounter();current._player_attack(MOVES["endure"])
        current.effect_deal(True,999,move=MOVES["tackle"]);self.assertEqual(current.player_hp,1)
        # Residual damage bypasses Endure.
        current.effect_deal(True,1,direct=False);self.assertEqual(current.player_hp,0)

    def test_weather_and_safeguard_expire_after_five_turns(self):
        current=encounter();current._player_attack(MOVES["rain_dance"])
        for index in range(5):
            current=reload(current);self.assertEqual(current.effects["weather"]["kind"],"rain")
            current.turn+=1;current.effect_end_turn()
        self.assertNotIn("weather",current.effects)
        current._player_attack(MOVES["safeguard"])
        self.assertEqual(current._set_status("poison",True,random.Random(1)),"")
        for index in range(5):current.effect_end_turn()
        self.assertEqual(current._set_status("poison",True,random.Random(1)),"poison")

    def test_spikes_and_trapping_survive_reload_and_respect_switches(self):
        current=encounter();second=OwnedPokemon.create("second",7,35,seed=5);current.initialize_party([current.player,second])
        for count in range(3):current._wild_attack(MOVES["spikes"])
        current=reload(current);self.assertEqual(current.effects["spikes_player"],3)
        current._wild_attack(MOVES["mean_look"])
        with self.assertRaisesRegex(BattleError,"trapped"):current.switch_to(1)
        with self.assertRaisesRegex(BattleError,"trapped"):current.run()
        current.effect_side(True).pop("trapped")
        maximum=current.effect_max_hp(True);current.effect_entry(True)
        self.assertEqual(current.player_hp,maximum-maximum//4)
        current._player_attack(MOVES["rapid_spin"])
        self.assertNotIn("spikes_player",current.effects)

    def test_curse_has_separate_ghost_and_non_ghost_behaviors(self):
        current=encounter();current._player_attack(MOVES["curse"])
        self.assertEqual(current.player_stages,{"speed":-1,"attack":1,"defense":1})
        self.assertFalse(current.wild_stages)
        current=encounter(92);before=current.player_hp;current._player_attack(MOVES["curse"])
        self.assertEqual(current.player_hp,before-current.max_hp(current.player)//2)
        current=reload(current);before=current.wild_hp;current.effect_end_turn()
        self.assertEqual(current.wild_hp,before-current.wild_max_hp//4)

    def test_pain_split_psych_up_swagger_and_heal_bell(self):
        current=encounter();current.player_hp=10;current.wild_hp=50
        current._player_attack(MOVES["pain_split"]);self.assertEqual((current.player_hp,current.wild_hp),(30,30))
        current.wild_stages={"attack":3,"speed":-2};current._player_attack(MOVES["psych_up"])
        self.assertEqual(current.player_stages,current.wild_stages);self.assertIsNot(current.player_stages,current.wild_stages)
        current._player_attack(MOVES["swagger"]);self.assertEqual(current.wild_stages["attack"],5);self.assertGreater(current.wild_confusion_turns,0)
        current.player_status="poison";current.party_status={"player":"poison"}
        current._player_attack(MOVES["heal_bell"])
        self.assertEqual(current.player_status,"");self.assertFalse(any(current.party_status.values()))

    def test_foresight_and_lock_on_change_real_damage_and_accuracy(self):
        current=encounter(241,92);before=current.wild_hp
        current._player_attack(MOVES["tackle"]);self.assertEqual(current.wild_hp,before)
        current._player_attack(MOVES["foresight"]);current=reload(current)
        text=current._player_attack(MOVES["tackle"]);self.assertLess(current.wild_hp,before);self.assertNotIn("doesn't affect",text)
        current=encounter();current._player_attack(MOVES["lock_on"]);before=current.wild_hp
        text=current._player_attack(replace(MOVES["tackle"],accuracy=0));self.assertNotIn("missed",text);self.assertLess(current.wild_hp,before)
        self.assertNotIn("lock_on",current.effect_side(True))

    def test_mimic_is_temporary_and_sketch_is_permanent(self):
        for key,permanent in (("mimic",False),("sketch",True)):
            current=encounter(235);current.player.moves=(key,);current.player.move_pp={key:1}
            current._wild_attack(MOVES["water_gun"])
            text=current._player_attack(MOVES[key]);self.assertIn("Water Gun",text)
            current=reload(current);self.assertEqual(current.player.moves,("water_gun",))
            conf={"collection":[current.player.raw()]};Pokemon.apply_battle_party(conf,current)
            self.assertEqual(conf["collection"][0]["moves"],["water_gun"] if permanent else [key])

    def test_spite_encore_conversion_and_pp_exhaustion(self):
        current=encounter();current._wild_attack(MOVES["ember"]);current.wild_pp["ember"]=6;current.effect_side(False)["moves"]=["ember"]
        current._player_attack(MOVES["spite"]);self.assertEqual(current.wild_pp["ember"],2)
        current._player_attack(MOVES["encore"]);current=reload(current);self.assertEqual(current.effect_forced_move(False),"ember")
        current._player_attack(MOVES["conversion_2"])
        from pokemon.data import effectiveness
        self.assertLess(effectiveness("fire",current.effect_types(True)),1)
        current.player.move_pp={key:0 for key in current.player.moves}
        self.assertEqual(current.effect_moves(True),("struggle",))
        current=encounter(241,92);before=current.player_hp;target=current.wild_hp
        current._player_attack(MOVES["struggle"])
        self.assertLess(current.wild_hp,target);self.assertEqual(current.player_hp,before-current.max_hp(current.player)//4)

    def test_bide_and_mirror_coat_retain_exact_damage(self):
        current=encounter();current._player_attack(MOVES["bide"])
        current.effect_deal(True,7,move=MOVES["water_gun"]);current=reload(current)
        self.assertEqual(current.effect_forced_move(True),"bide")
        current._player_attack(MOVES["bide"]);before=current.wild_hp
        text=current._player_attack(MOVES["bide"]);self.assertEqual(current.wild_hp,before-14);self.assertIn("14 damage",text)
        current=encounter();current.effect_deal(True,9,move=MOVES["water_gun"]);current=reload(current)
        before=current.wild_hp;current._player_attack(MOVES["mirror_coat"]);self.assertEqual(current.wild_hp,before-18)
        current.effect_begin_turn();before=current.wild_hp;current._player_attack(MOVES["mirror_coat"]);self.assertEqual(current.wild_hp,before)
        current=encounter();before=current.wild_hp;current._player_attack(MOVES["psywave"])
        self.assertTrue(17<=before-current.wild_hp<=52)

    def test_destiny_bond_and_perish_song_do_not_award_a_false_victory(self):
        current=encounter();current._player_attack(MOVES["destiny_bond"])
        current.effect_deal(True,999,move=MOVES["tackle"]);current._finish_if_needed()
        self.assertEqual((current.player_hp,current.wild_hp,current.state),(0,0,"lost"))
        current=encounter();current._player_attack(MOVES["perish_song"])
        for index in range(4):current=reload(current);current.turn+=1;current.effect_end_turn()
        current._finish_if_needed();self.assertEqual(current.state,"lost")

    def test_baton_pass_waits_for_a_valid_switch_and_resumes_once(self):
        current=encounter();second=OwnedPokemon.create("second",7,35,seed=5);current.initialize_party([current.player,second])
        current.player.moves=("baton_pass",);current.player.move_pp={"baton_pass":40};current.player_stages={"speed":6}
        current.use_move(0);self.assertTrue(current.needs_switch);self.assertEqual(current.turn,1)
        current=reload(current);current.switch_to(1)
        self.assertEqual(current.turn,2);self.assertEqual(current.player.instance_id,"second");self.assertEqual(current.player_stages,{"speed":6})
        self.assertNotIn("pending_switch",current.effects)

    def test_future_sight_hits_once_after_two_intervening_turns(self):
        current=encounter();before=current.wild_hp;current._player_attack(MOVES["future_sight"])
        self.assertEqual(current.wild_hp,before)
        for turn in (2,3):current=reload(current);current.turn=turn;current.effect_end_turn();self.assertEqual(current.wild_hp,before)
        current=reload(current);current.turn=4;lines=current.effect_end_turn();self.assertLess(current.wild_hp,before);self.assertIn("Future Sight",lines[0])
        before=current.wild_hp;current.turn=5;current.effect_end_turn();self.assertEqual(current.wild_hp,before)

    def test_present_heals_and_sleep_only_snore_obeys_status(self):
        current=encounter();current.wild_hp=10;current.rng=lambda:HighRoll()
        text=current._player_attack(MOVES["present"]);self.assertIn("healed",text);self.assertGreater(current.wild_hp,10)
        current=encounter();before=current.wild_hp;self.assertIn("awake",current._player_attack(MOVES["snore"]));self.assertEqual(current.wild_hp,before)
        current.player_status="sleep";current.player_status_turns=3
        text=current._player_attack(MOVES["snore"]);self.assertIn("damage",text);self.assertLess(current.wild_hp,before)

    def test_pursuit_intercepts_the_outgoing_pokemon(self):
        current=encounter();second=OwnedPokemon.create("second",7,35,seed=5);current.initialize_party([current.player,second]);old=current.player.instance_id;before=current.player_hp
        current.effect_choose_wild=lambda:"pursuit";current.switch_to(1)
        self.assertLess(current.party_hp[old],before);self.assertEqual(current.player_hp,current.max_hp(second))
        self.assertIn("Pursuit",current.last_action)

    def test_locked_rollout_uses_one_pp_and_survives_reload(self):
        from pokemon.views import FightView
        current=encounter(213,242);current.player.level=1;current.wild_level=100;current.wild_hp=current.wild_max_hp
        current.player.moves=("rollout",);current.player.move_pp={"rollout":1}
        for turn in range(5):
            current._wild_attack=lambda move:"The opponent waited."
            current.use_move(0)
            self.assertEqual(current.player.move_pp["rollout"],0)
            if turn<4:
                current=reload(current)
                async def build():return FightView(type("Cog",(),{"battles":{current.encounter_id:current}})(),current.encounter_id)
                view=asyncio.run(build())
                self.assertFalse(view.children[0].disabled)
                self.assertEqual(current.effect_forced_move(True),"rollout")
        self.assertIsNone(current.effect_forced_move(True));self.assertEqual(current.effect_moves(True),("struggle",))

    def test_reload_preserves_battle_hp_and_cured_status_over_initial_owned_health(self):
        current=encounter();current.player.current_hp=current.max_hp(current.player);current.player.status="poison"
        current.player_hp=7;current.player_status="";current=reload(current)
        self.assertEqual(current.player_hp,7);self.assertEqual(current.player_status,"")
        self.assertEqual(current.party_hp[current.player.instance_id],7)

    def test_safeguard_survives_switch_and_mimic_preserves_genuine_new_moves(self):
        current=encounter();current._player_attack(MOVES["safeguard"])
        current.effect_clear(True);self.assertEqual(current.effect_side(True)["safeguard"],5)
        current.player.moves=("mimic",);current.player.move_pp={"mimic":4};current._wild_attack(MOVES["water_gun"]);current._player_attack(MOVES["mimic"])
        current.player.moves+=("milk_drink",);current.player.move_pp["milk_drink"]=10
        saved=current.persistent_party_raw(current.player)
        self.assertEqual(saved["moves"],["mimic","milk_drink"]);self.assertEqual(saved["move_pp"]["mimic"],4)

    def test_rain_sun_sand_and_weather_healing_have_distinct_effects(self):
        for key,kind in (("rain_dance","rain"),("sunny_day","sun"),("sandstorm","sand")):
            current=encounter();current._player_attack(MOVES[key]);current=reload(current)
            self.assertEqual(current.effects["weather"]["kind"],kind)
            current.player_hp=1;current._player_attack(MOVES["synthesis"])
            expected=current.max_hp(current.player)*2//3 if kind=="sun" else current.max_hp(current.player)//4
            self.assertEqual(current.player_hp,min(current.max_hp(current.player),1+expected))
            if kind=="sand":
                before=current.player_hp;current.effect_end_turn();self.assertLess(current.player_hp,before)

    def test_baton_pass_entry_hazard_faint_does_not_drop_the_pending_opponent_turn(self):
        current=encounter();second=OwnedPokemon.create("frail",7,35,seed=1);third=OwnedPokemon.create("third",1,35,seed=2)
        current.initialize_party([current.player,second,third]);current.party_hp["frail"]=1
        current.player.moves=("baton_pass",);current.player.move_pp={"baton_pass":40};current.player_stages={"speed":6}
        current.effects["spikes_player"]=3;current.use_move(0);current=reload(current)
        current.switch_to(1)
        self.assertEqual(current.turn,1);self.assertTrue(current.needs_switch);self.assertIn("pending_switch",current.effects)
        current=reload(current);current.switch_to(2)
        self.assertEqual(current.turn,2);self.assertNotIn("pending_switch",current.effects);self.assertEqual(current.player.instance_id,"third")
        self.assertFalse(current.player_stages)

    def test_encore_changes_a_queued_move_and_spite_can_force_struggle(self):
        current=encounter();current.effect_side(False).update(moves=["ember","tackle"],last_move="ember")
        current.wild_pp={"ember":5,"tackle":9};current.effects["selected"]={"wild":"tackle"};current.effects["prepaid"]={"wild":True}
        current._player_attack(MOVES["encore"]);text=current._wild_attack(MOVES["tackle"])
        self.assertIn("Ember",text);self.assertEqual(current.wild_pp,{"ember":4,"tackle":10})
        current=encounter();current.effect_side(False).update(moves=["ember"],last_move="ember")
        current.wild_pp={"ember":2};current.effects["selected"]={"wild":"ember"};current.effects["prepaid"]={"wild":True};current.wild_acted=False
        current._player_attack(MOVES["spite"]);text=current._wild_attack(MOVES["ember"])
        self.assertIn("Struggle",text);self.assertEqual(current.wild_pp["ember"],0)

    def test_move_views_and_field_summary_do_not_mutate_saved_state(self):
        from pokemon.views import FightView
        current=encounter();before=copy.deepcopy(current.raw())
        async def build():return FightView(type("Cog",(),{"battles":{current.encounter_id:current}})(),current.encounter_id)
        asyncio.run(build());current.effect_summary();self.assertEqual(current.raw(),before)

    def test_metal_coat_damage_and_kings_rock_flinching(self):
        current=encounter();current.rng=lambda:HighRoll();before=current.wild_hp
        current._player_attack(MOVES["steel_wing"]);plain=before-current.wild_hp
        current=encounter();current.rng=lambda:HighRoll();current.player.held_item="metal_coat";before=current.wild_hp
        current._player_attack(MOVES["steel_wing"]);self.assertEqual(before-current.wild_hp,min(before,plain*6//5))
        current=encounter();current.rng=lambda:HighRoll();current.player.held_item="kings_rock"
        current._player_attack(MOVES["tackle"])
        self.assertIn("flinched",current._wild_attack(MOVES["tackle"]))

    def test_mean_look_and_spider_web_stop_teleport(self):
        for key in ("mean_look","spider_web"):
            current=encounter(241,63);current._player_attack(MOVES[key]);current=reload(current)
            text=current._wild_attack(MOVES["teleport"])
            self.assertEqual(current.state,"active");self.assertIn("trapped",text)

    def test_conversion_two_uses_the_users_saved_hit_history(self):
        current=encounter();current._wild_attack(MOVES["ember"])
        current.effect_clear(False);current=reload(current)
        current._player_attack(MOVES["conversion_2"])
        from pokemon.data import effectiveness
        self.assertLess(effectiveness("fire",current.effect_types(True)),1)
