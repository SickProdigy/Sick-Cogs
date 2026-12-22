"""Family reference: PokeAPI data/v2/csv/pokemon_species.csv, national IDs 1–649."""
import csv
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
from datetime import datetime, timezone
from pathlib import Path

from pokemon.data import legacy_moves_for_level, EVOLUTIONS, MOVE_EVOLUTIONS, PARTY_EVOLUTIONS, experience_to_next
from pokemon.evolution import (
    stone_target,
    FRIENDSHIP_EVOLUTIONS, GENDER_LEVEL, HELD_TRADE_EVOLUTIONS, LANDMARK_EVOLUTIONS,
    PAIRED_TRADES, STONE_EVOLUTIONS, TIMED_FRIENDSHIP, TIMED_HELD, TRADE_EVOLUTIONS, level_evolution,
)
from pokemon.gyms import REGION_GYMS, selected_area, unlocked_areas
from pokemon.models import OwnedPokemon
from pokemon.pokemon import Pokemon, repair_underleveled_evolution_moves, trade_evolve_raw
from pokemon.tests.test_cog import StoredSection, StoredValue
from pokemon.tests.test_effects import encounter, reload


class EvolutionCompletionTests(unittest.TestCase):
    def test_all_320_families_have_an_implemented_method(self):
        with Path(__file__).with_name("evolution_families.csv").open() as source:
            expected = {(int(r["source"]), int(r["target"])) for r in csv.DictReader(source)}
        actual = set()
        for species, (_, level) in EVOLUTIONS.items():
            mon = OwnedPokemon.create("level", species, level-1)
            mon.gain_experience(experience_to_next(species,level-1))
            actual.add((species,mon.species_id))
        for rules in (MOVE_EVOLUTIONS, PARTY_EVOLUTIONS):
            actual.update((s,r["target"]) for s,r in rules.items())
        for stone, rules in STONE_EVOLUTIONS.items():
            for species in rules:
                for gender in ("male", "female"):
                    target = stone_target(stone, {"species_id":species, "gender":gender})
                    if target:
                        actual.add((species,target))
        for rules in (*LANDMARK_EVOLUTIONS.values(), TRADE_EVOLUTIONS, FRIENDSHIP_EVOLUTIONS):
            actual.update(rules.items())
        actual.update((s,t) for (s,_),t in HELD_TRADE_EVOLUTIONS.items())
        actual.update((s,details[0]) for rule in (TIMED_FRIENDSHIP,TIMED_HELD) for s,details in rule.items())
        actual.update((s,t) for s,(_,t) in PAIRED_TRADES.items())
        actual.update((s,t) for s,(_,branches) in GENDER_LEVEL.items() for t in branches.values())
        actual.update({(133,196),(133,197),(236,106),(236,107),(236,237),(265,266),(265,268),(290,292)})
        self.assertEqual(len(expected),320)
        self.assertEqual(actual,expected)

    def test_legacy_johto_wobbuffet_keeps_its_pre_wynaut_learnset(self):
        mon = OwnedPokemon.create("old",202,5,catalog_version="bundled-gen2-gs-v2")
        self.assertEqual(mon.moves,legacy_moves_for_level(202,5))
        raw = mon.raw()
        self.assertEqual(repair_underleveled_evolution_moves(raw),raw)

    def test_friendship_held_item_and_time_boundaries(self):
        for source in (*TIMED_FRIENDSHIP,*TIMED_HELD):
            rule = (TIMED_FRIENDSHIP | TIMED_HELD)[source]
            for hour in (3,4,17,18):
                now = datetime(2026,12,1,hour,tzinfo=timezone.utc)
                mon = OwnedPokemon.create("day-night",source,20)
                self.assertIsNone(level_evolution(mon,now))
                if source in TIMED_HELD:
                    mon.held_item = rule[1]
                else:
                    mon.friendship = 220
                eligible = (4 <= hour < 18) == (rule[-1] == "day")
                item = mon.held_item
                mon.gain_experience(experience_to_next(source,20),now=now)
                self.assertEqual(mon.species_id,rule[0] if eligible else source)
                self.assertEqual(mon.held_item,"" if eligible else item)

    def test_gender_and_individual_branches(self):
        for source,level,gender,target in ((412,20,"male",414),(412,20,"female",413),
                (415,21,"female",416),(415,21,"male",None),(415,21,"unknown",None)):
            mon = OwnedPokemon.create("branch",source,level-1)
            mon.gender = gender
            self.assertIsNone(level_evolution(mon))
            mon.level = level
            self.assertEqual(level_evolution(mon),target)
        forms = set()
        for n in range(40):
            mon = OwnedPokemon.create(f"wurmple-{n}",265,7)
            target = level_evolution(mon)
            self.assertEqual(level_evolution(OwnedPokemon.from_raw(mon.raw())),target)
            forms.add(target)
        self.assertEqual(forms,{266,268})

    def test_both_paired_trades_require_the_actual_exchange_partner(self):
        first = OwnedPokemon.create("beetle",588,20).raw()
        second = OwnedPokemon.create("snail",616,20).raw()
        for mon,partner,target in ((first,second,589),(second,first,617)):
            self.assertIsNone(trade_evolve_raw(mon)[1])
            self.assertIsNone(trade_evolve_raw(mon,mon)[1])
            self.assertIsNone(trade_evolve_raw(mon,{**partner,"held_item":"everstone"})[1])
            self.assertIsNone(trade_evolve_raw({**mon,"held_item":"everstone"},partner)[1])
            self.assertEqual(trade_evolve_raw(mon,partner)[0]["species_id"],target)

    def test_landmarks_require_unlock_and_survive_battle_reload(self):
        badges = [gym.key for gyms in REGION_GYMS.values() for gym in gyms]
        for region in ("sinnoh","unova"):
            conf = {"gym_region":region,"badges":badges}
            for area in unlocked_areas(conf):
                if not area.landmark:
                    continue
                conf["wild_areas"] = {region:area.name}
                self.assertEqual(selected_area(conf).name, "Summit")
                rng = Mock()
                rng.choice.return_value = area
                visit = selected_area(conf, [10, 25], rng=rng)
                self.assertIn(area, rng.choice.call_args.args[0])
                self.assertEqual((visit.landmark, visit.low, visit.high), (area.landmark, 10, 25))
                for source,target in LANDMARK_EVOLUTIONS[area.landmark].items():
                    battle = encounter(player_id=source)
                    battle.player.friendship = 220
                    battle.effects["landmark"] = visit.landmark
                    battle = reload(battle)
                    battle._award_experience(experience_to_next(source,35))
                    self.assertEqual(battle.player.species_id,target)
        self.assertFalse(any(area.landmark for area in unlocked_areas({})))

    def test_shedinja_requires_ball_space_and_settles_only_once(self):
        for slots,balls,capacity,expected in ((1,1,2,True),(1,0,2,False),(6,1,8,False),(1,1,1,False)):
            battle = encounter(player_id=290)
            battle.player.level = 19
            battle.player.held_item = "exp_share"
            team = [battle.player]+[OwnedPokemon.create(f"p-{n}",25,10) for n in range(slots-1)]
            battle.initialize_party(team)
            conf = {"collection":[p.raw() for p in team],"party":[p.instance_id for p in team],"balls":balls}
            battle.effects["collection_capacity"] = capacity
            battle._award_experience(experience_to_next(290,19))
            battle = reload(battle)
            battle.state = "won"
            cog = Pokemon.__new__(Pokemon)
            cog.apply_battle_party(conf,battle)
            cog.record_battle_result(conf,battle)
            cog.record_battle_result(conf,battle)
            self.assertEqual(conf["collection"][0]["species_id"],291)
            shells = [p for p in conf["collection"] if p["species_id"]==292]
            self.assertEqual(len(shells),int(expected))
            self.assertEqual(conf["balls"],balls-int(expected))
            if expected:
                self.assertIn(shells[0]["instance_id"],conf["party"])
                self.assertEqual((shells[0]["current_hp"],shells[0]["held_item"]),(1,""))
                self.assertIn(292,conf["pokedex_caught"])

class PairedTradeRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_pair_recovers_after_first_profile_write(self):
        beetle = OwnedPokemon.create("beetle",588,20).raw()
        snail = OwnedPokemon.create("snail",616,20).raw()
        received, _ = trade_evolve_raw(snail,beetle)
        sections = {10:StoredSection({"collection":[received],"party":["snail"],"pokedex_caught":[617]}),
                    20:StoredSection({"collection":[snail],"party":["snail"]})}
        record = {"state":"settling","trade_id":1,"offerer_id":10,"recipient_id":20,
                  "offered_id":"beetle","requested_id":"snail","offered_pokemon":beetle,"requested_pokemon":snail}
        trades = StoredValue({"1":record})
        cog = Pokemon.__new__(Pokemon)
        cog.locks, cog.battles = {}, {}
        cog.config = SimpleNamespace(trades=trades,user_from_id=lambda uid:sections[uid])
        result = await cog.settle_trade(1,recovering=True)
        self.assertEqual(result["state"],"completed")
        self.assertEqual({event["to"] for event in result["evolutions"]},{589,617})
        self.assertIsNone(await cog.settle_trade(1))
        for uid, target in ((10,617),(20,589)):
            self.assertEqual([p["species_id"] for p in sections[uid].value["collection"]],[target])
            self.assertIn(target, sections[uid].value["pokedex_caught"])
