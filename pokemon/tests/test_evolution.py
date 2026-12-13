"""Evolution requirements, held-item conservation, and saved profile compatibility."""
import copy
import io
import unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image
from pokemon.data import SPECIES,experience_to_next
from pokemon.evolution import HELD_TRADE_EVOLUTIONS,HELD_ITEMS,level_evolution
from pokemon.models import OwnedPokemon
from pokemon.pokemon import MART_ITEMS,Pokemon,trade_evolve_raw
from pokemon.renderer import BattleRenderer
from pokemon.tests.test_cog import StoredSection,StoredValue
from pokemon.views import FieldBagView,HeldItemView


class EvolutionModelTests(unittest.TestCase):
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
