"""Evolution requirements, held-item conservation, and saved profile compatibility."""
import copy
import io
import unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image
from pokemon.data import MOVES, MOVE_ACQUISITION, SPECIES, experience_to_next
from pokemon.evolution import HELD_TRADE_EVOLUTIONS,HELD_ITEMS,level_evolution
from pokemon.models import OwnedPokemon
from pokemon.pokemon import MART_ITEMS,Pokemon,trade_evolve_raw
from pokemon.renderer import BattleRenderer
from pokemon.tests.test_effects import encounter, reload
from pokemon.tests.test_cog import StoredSection,StoredValue
from pokemon.views import FieldBagView,HeldItemView


class EvolutionModelTests(unittest.TestCase):
    def test_magikarp_evolves_on_next_eligible_level(self):
        for level in (19, 54):
            owned = OwnedPokemon.create("fish", 129, level)
            owned.gain_experience(experience_to_next(129, level) - 1)
            self.assertEqual(owned.species_id, 129)
            owned.gain_experience(1)
            self.assertEqual((owned.species_id, owned.level), (130, level + 1))

    def test_regional_moves_can_be_learned_and_trigger_evolution(self):
        for source, target, level, key in ((108,463,33,"rollout"), (114,465,33,"ancient_power"),
                (190,424,32,"double_hit"), (193,469,33,"ancient_power"), (221,473,1,"ancient_power"),
                (438,185,17,"mimic"), (439,122,18,"mimic")):
            with self.subTest(source=source):
                self.assertIn([level,key], MOVE_ACQUISITION[str(source)]["level"])
                owned = OwnedPokemon.create("regional", source, max(1,level-1))
                owned.moves = ("tackle",)
                self.assertIsNone(level_evolution(owned))
                if level == 1:
                    owned.moves += (key,)
                owned.gain_experience(experience_to_next(source,owned.level))
                self.assertEqual(owned.species_id, target)
                self.assertIn(key, owned.moves)
                self.assertIn("tackle", owned.moves)
                self.assertEqual(OwnedPokemon.from_raw(owned.raw()).raw(), owned.raw())

    def test_party_evolution_uses_battle_roster_including_bench_after_reload(self):
        for has_partner, item, target in ((False,"",458), (True,"everstone",458), (True,"",226)):
            current = encounter(player_id=458)
            current.player.held_item = item
            party = [current.player]
            if has_partner:
                party.append(OwnedPokemon.create("bench",223,5))
            current.initialize_party(party)
            current = reload(current)
            conf = {"collection":[p.raw() for p in current.party]}
            current._award_experience(experience_to_next(458,current.player.level))
            Pokemon.apply_battle_party(conf, current)
            self.assertEqual(conf["collection"][0]["species_id"], target)
            if target == 226:
                self.assertIn(226, conf["pokedex_caught"])
                self.assertEqual(conf["collection"][1]["species_id"], 223)

    def test_mimic_copy_does_not_satisfy_move_requirement(self):
        for source, expected in ((190,190), (439,122)):
            battle = encounter(player_id=source)
            battle.player.moves = ("double_hit",)
            battle.effects["mimic"] = {"player":{"copied":"double_hit","pp":{"mimic":5}}}
            battle._award_experience(experience_to_next(source, battle.player.level))
            self.assertEqual(battle.player.species_id, expected)
            self.assertEqual(battle.persistent_party_raw(battle.player)["moves"][0], "mimic")

    def test_level_move_genuinely_learned_while_mimicking_it(self):
        battle = encounter(player_id=190)
        battle.player.level = 31
        battle.player.moves = ("double_hit",)
        battle.player.move_pp = {"double_hit":2}
        battle.effects["mimic"] = {"player":{"copied":"double_hit","pp":{"mimic":4}}}
        battle._award_experience(experience_to_next(190,31))
        saved = battle.persistent_party_raw(battle.player)
        self.assertEqual(saved["species_id"], 424)
        self.assertEqual(saved["moves"], ["mimic", "double_hit"])
        self.assertEqual(saved["move_pp"], {"mimic":4, "double_hit":MOVES["double_hit"].pp})

    def test_legacy_defaults_preserve_identity_moves_and_existing_fields(self):
        owned=OwnedPokemon.create("legacy",133,10,seed=1);raw=owned.raw();raw.pop("friendship");raw.pop("held_item")
        restored=OwnedPokemon.from_raw(raw)
        self.assertEqual((restored.friendship,restored.held_item),(70,""))
        self.assertEqual({key:value for key,value in restored.raw().items() if key not in {"friendship","held_item"}},raw)
        self.assertEqual(OwnedPokemon.from_raw(restored.raw()).raw(),restored.raw())

    def test_all_friendship_evolutions_trigger_only_on_eligible_level_up(self):
        now=datetime(2026,12,11,12,tzinfo=timezone.utc)
        for source,target in ((42,169),(113,242),(172,25),(173,35),(174,39),(175,176)):
            with self.subTest(source=source):
                owned=OwnedPokemon.create(str(source),source,10,seed=1);owned.friendship=220;moves=owned.moves
                owned.gain_experience(1,now=now);self.assertEqual(owned.species_id,source)
                owned.gain_experience(experience_to_next(source,10),now=now);self.assertEqual(owned.species_id,target)
                self.assertTrue(set(moves)<=set(owned.moves))
                saved=OwnedPokemon.from_raw(owned.raw());self.assertEqual(saved.friendship,owned.friendship)
        owned=OwnedPokemon.create("low",175,10,seed=1);owned.friendship=0;owned.gain_experience(experience_to_next(175,10),now=now)
        self.assertEqual(owned.species_id,175);self.assertGreater(owned.friendship,0)

    def test_eevee_uses_explicit_utc_day_night_boundaries(self):
        for hour,target in ((3,197),(4,196),(17,196),(18,197)):
            with self.subTest(hour=hour):
                owned=OwnedPokemon.create("eevee",133,10,seed=1);owned.friendship=220
                owned.gain_experience(experience_to_next(133,10),now=datetime(2026,12,11,hour,tzinfo=timezone.utc))
                self.assertEqual(owned.species_id,target)

    def test_tyrogue_uses_battle_stats_for_all_three_branches(self):
        for attack,defense,target in ((31,0,106),(0,31,107),(10,10,237)):
            owned=OwnedPokemon.create("tyrogue",236,19,seed=1);owned.ivs.update(attack=attack,defense=defense)
            self.assertIsNone(level_evolution(owned))
            owned.gain_experience(experience_to_next(236,19));self.assertEqual(owned.species_id,target)

    def test_all_held_item_trade_evolutions_consume_only_the_matching_item(self):
        for (source,item),target in HELD_TRADE_EVOLUTIONS.items():
            with self.subTest(source=source):
                owned=OwnedPokemon.create(str(source),source,25,seed=1);owned.held_item=item;owned.friendship=240;before=owned.raw()
                received,event=trade_evolve_raw(before)
                self.assertEqual((received["species_id"],received["held_item"],received["friendship"]),(target,"",70))
                self.assertEqual(received["instance_id"],owned.instance_id);self.assertEqual(received["moves"],before["moves"])
                repeated,next_event=trade_evolve_raw(received);self.assertIsNone(next_event);self.assertEqual(repeated,received)
                self.assertEqual(before["held_item"],item)
        owned=OwnedPokemon.create("wrong-item",123,25,seed=1);owned.held_item="dragon_scale"
        result,event=trade_evolve_raw(owned.raw());self.assertIsNone(event);self.assertEqual(result["held_item"],"dragon_scale")


class HeldItemFlowTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        owned=OwnedPokemon.create("held-mon",123,25,seed=1)
        section=StoredSection({"collection":[owned.raw()],"party":[owned.instance_id],"items":{"metal_coat":1,"dragon_scale":1}})
        cog=Pokemon.__new__(Pokemon);cog.battles={};cog.locks={}
        trades=StoredValue({});cog.config=SimpleNamespace(user=lambda user:section,trades=trades)
        return cog,section,trades,SimpleNamespace(id=42)

    async def test_regional_stones_through_field_bag_and_settlement(self):
        families = {
            "water": [(271,272),(515,516)], "leaf": [(274,275),(511,512)],
            "moon": [(300,301),(517,518)], "fire": [(513,514)],
            "sun": [(546,547),(548,549)], "thunder": [(603,604)],
            "dusk": [(198,430),(200,429),(608,609)],
            "shiny": [(176,468),(315,407),(572,573)], "dawn": [(281,475),(361,478)],
        }
        for stone, pairs in families.items():
            for source, target in pairs:
                with self.subTest(source=source):
                    cog, section, _, user = self.fixture()
                    owned = OwnedPokemon.create("partner", source, 25)
                    key = stone + "_stone"
                    profile = section.value
                    profile.update(collection=[owned.raw()], party=["partner"], items={key:1})
                    if stone == "dawn":
                        required = "male" if source == 281 else "female"
                        profile["collection"][0]["gender"] = "female" if required == "male" else "male"
                        self.assertFalse(cog.field_stone_targets(profile,key))
                        self.assertFalse((await cog.apply_evolution_stone(user,key,"1"))[0])
                        self.assertEqual(profile["items"][key],1)
                        profile["collection"][0]["gender"] = required
                    self.assertIn(key, {getattr(child,"item_key",None) for child in FieldBagView(cog,user.id,profile).children})
                    self.assertEqual(cog.field_stone_targets(profile,key)[0][-1], SPECIES[target].name)
                    self.assertTrue((await cog.apply_evolution_stone(user,key,"1"))[0])
                    self.assertEqual(profile["collection"][0]["moves"], list(owned.moves))
                    self.assertEqual(profile["collection"][0]["species_id"],target)
                    self.assertEqual(profile["items"][key],0)
                    self.assertIn(target,profile["pokedex_caught"])
                    self.assertFalse((await cog.apply_evolution_stone(user,key,"1"))[0])

    async def test_accept_decline_and_relearn_evolution_move(self):
        for accept, teach, target in ((True, False, 424), (False, False, 190), (True, True, 190)):
            cog, section, _, user = self.fixture()
            owned = OwnedPokemon.create("aipom", 190, 31)
            owned.moves = ("scratch", "tail_whip", "tackle", "mimic")
            owned.move_pp = {key:MOVES[key].pp for key in owned.moves}
            owned.gain_experience(experience_to_next(190,31))
            self.assertIn("double_hit", owned.pending_moves)
            self.assertEqual(owned.species_id, 190)
            if teach:
                owned.pending_moves = []
            section.value.update(collection=[owned.raw()], party=["aipom"], items={"heart_scale":1})
            if teach:
                success, _, _ = await cog.teach_owned_move(user, "relearn", "double_hit", "1")
                self.assertTrue(success)
            interaction = SimpleNamespace(user=user, response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()))
            cog.rendered_progression = AsyncMock(return_value=(None, []))
            await cog.resolve_move_choice(interaction,"aipom","double_hit","tackle" if accept else None)
            saved = OwnedPokemon.from_raw(section.value["collection"][0])
            self.assertEqual(saved.species_id, target)
            self.assertEqual("double_hit" in saved.moves, accept)
            self.assertEqual(section.value["items"]["heart_scale"], 0 if teach else 1)
            if target == 424:
                self.assertIn(424, section.value["pokedex_caught"])
            if teach:
                saved.gain_experience(experience_to_next(190,32))
                self.assertEqual(saved.species_id, 424)

    async def test_give_swap_take_conserve_items_and_recheck_reservations(self):
        cog,section,trades,user=self.fixture()
        self.assertTrue((await cog.apply_held_item(user,"metal_coat","1"))[0])
        self.assertEqual(section.value["items"]["metal_coat"],0);self.assertEqual(section.value["collection"][0]["held_item"],"metal_coat")
        self.assertFalse((await cog.apply_held_item(user,"metal_coat","1"))[0])
        self.assertTrue((await cog.apply_held_item(user,"dragon_scale","1"))[0])
        self.assertEqual(section.value["items"],{"metal_coat":1,"dragon_scale":0})
        self.assertTrue((await cog.apply_held_item(user,None,"1"))[0])
        self.assertEqual(section.value["items"],{"metal_coat":1,"dragon_scale":1})
        self.assertFalse((await cog.apply_held_item(user,None,"1"))[0])
        before=copy.deepcopy(section.value);cog.battles={1:SimpleNamespace(user_id=42,state="active")}
        self.assertFalse((await cog.apply_held_item(user,"metal_coat","1"))[0]);self.assertEqual(section.value,before)
        cog.battles={};cog.trade_reserved=lambda records,identity:True
        self.assertFalse((await cog.apply_held_item(user,"metal_coat","1"))[0]);self.assertEqual(section.value,before)

    async def test_held_item_trade_journal_replays_without_duplicate_consumption(self):
        offered=OwnedPokemon.create("scyther",123,25,seed=1);offered.held_item="metal_coat"
        requested=OwnedPokemon.create("partner",7,25,seed=2)
        sections={10:StoredSection({"collection":[offered.raw()],"party":["scyther"]}),20:StoredSection({"collection":[requested.raw()],"party":["partner"]})}
        record={"trade_id":1,"state":"offered","offerer_id":10,"recipient_id":20,"offered_id":"scyther","requested_id":"partner","offerer_name":"Red","recipient_name":"Blue","offered_name":"Scyther","requested_name":"Squirtle","offered_level":25,"requested_level":25}
        trades=StoredValue({"1":record});cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:sections[uid])
        result=await cog.settle_trade(1)
        received=sections[20].value["collection"][0]
        self.assertEqual((received["instance_id"],received["species_id"],received["held_item"]),("scyther",212,""))
        before=copy.deepcopy({uid:section.value for uid,section in sections.items()})
        await cog.settle_trade(1);self.assertEqual(before,{uid:section.value for uid,section in sections.items()})
        self.assertEqual(len(result["evolutions"]),1)

    async def test_bag_and_friendship_controls_are_owner_scoped_and_render_all_items(self):
        cog,section,trades,user=self.fixture();view=FieldBagView(cog,user.id,section.value)
        held=[button for button in view.children if getattr(button,"item_key","") in HELD_ITEMS]
        self.assertEqual(len(held),2);self.assertEqual(len(view.children),3)
        self.assertTrue(view.children[-1].disabled)
        section.value["collection"][0]["held_item"]="metal_coat"
        self.assertFalse(FieldBagView(cog,user.id,section.value).children[-1].disabled)
        picker=HeldItemView(cog,user.id,"metal_coat",[(1,"held-mon","Scyther","")])
        response=SimpleNamespace(send_message=AsyncMock());self.assertFalse(await picker.interaction_check(SimpleNamespace(user=SimpleNamespace(id=7),response=response)))
        ctx=SimpleNamespace(author=user,send=AsyncMock())
        await Pokemon.friendship.callback(cog,ctx)
        self.assertIn("Metal Coat",ctx.send.await_args.kwargs["embed"].fields[0].value)
        renderer=BattleRenderer(Path('/tmp/pokemon-evolution-render'))
        items=[(key,label,2) for key,(label,storage,cost) in MART_ITEMS.items()]
        for start in range(0,len(items),6):
            page=items[start:start+6]
            with Image.open(renderer._bag_card_sync(page,"Trainer")) as image:self.assertEqual(image.size,(640,112+max(1,(len(page)+1)//2)*72))
        for start in range(0,len(items),8):
            page=items[start:start+8]
            with Image.open(renderer._mart_card_sync(page,1000,"credits","server")) as image:self.assertEqual(image.size,(640,140+max(1,(len(page)+1)//2)*70))
