"""Johto catalog, regional progression, and preserved Kanto state."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image
from pokemon.catalog import PokemonCatalog
from pokemon.data import EVOLUTIONS, MOVES, SPECIES, moves_for_level
from pokemon.gyms import GYMS, JOHTO_GYMS, KANTO_GYMS, earned_badges, gym_leader_image, gym_status_embed, next_gym
from pokemon.models import Battle, OwnedPokemon, pokemon_max_hp
from pokemon.pokemon import Pokemon, available_species, effective_generations, minimum_spawn_level
from pokemon.renderer import BattleRenderer
from pokemon.tests.test_cog import StoredSection
from pokemon.tests.test_models import battle
from pokemon.views import FieldBagView, STARTERS, StarterView


class JohtoCatalogTests(unittest.TestCase):
    def test_complete_offline_catalog_and_exact_gen2_move_references(self):
        bundled=Path(__file__).parents[1]/"gen2.json"
        self.assertEqual(PokemonCatalog(bundled).load(),100)
        self.assertEqual({s["id"] for s in json.loads(bundled.read_text())["species"]},set(range(152,252)))
        self.assertEqual(len([sid for sid in SPECIES if sid<=251]),251)
        for sid in range(152,252):
            with self.subTest(species=sid):
                mon=SPECIES[sid]
                self.assertTrue(mon.learnset)
                self.assertTrue(mon.moves)
                self.assertTrue(all(move in MOVES for level,move in mon.learnset))
                self.assertTrue(all(moves_for_level(sid,level) for level in (1,5,25,50,100)))
                owned=OwnedPokemon.create(str(sid),sid,seed=1)
                self.assertEqual(owned.catalog_version,"bundled-gen2-gba-modern-v3")
                self.assertEqual(OwnedPokemon.from_raw(owned.raw()).species_id,sid)
        self.assertEqual(SPECIES[201].moves,("hidden_power",))
        self.assertEqual(SPECIES[235].moves,("sketch",))

    def test_gold_silver_rosters_and_independent_progression(self):
        expected=(
            ((16,7),(17,9)),((11,14),(14,14),(123,16)),((35,18),(241,20)),
            ((92,21),(93,21),(94,25),(93,23)),((57,27),(62,30)),
            ((81,30),(81,30),(208,35)),((86,27),(87,29),(221,31)),
            ((148,37),(148,37),(148,37),(230,40)),
        )
        self.assertEqual(tuple(gym.team for gym in JOHTO_GYMS),expected)
        self.assertEqual(next_gym(["boulder","zephyr"],"kanto").leader,"Misty")
        self.assertEqual(next_gym(["boulder","zephyr"],"johto").leader,"Bugsy")
        self.assertEqual(earned_badges(["boulder","zephyr","boulder","unknown"]),["boulder","zephyr"])

    def test_stale_cache_cannot_replace_johto_learnsets(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"catalog.json";item=PokemonCatalog.to_cached(SPECIES[155])
            expected=SPECIES[155].learnset
            item["learnset"]=[[1,"tackle"]];item["moves"]=["tackle"]
            path.write_text(json.dumps({"species":[item]}))
            PokemonCatalog(path,Path(__file__).parents[1]/"gen1.json").load()
            self.assertEqual(SPECIES[155].learnset,expected)

    def test_spawn_filters_preserve_owner_policy_and_special_species_gate(self):
        normal={mon.id for mon in available_species([2])}
        self.assertTrue(normal)
        self.assertTrue(all(152<=sid<=251 for sid in normal))
        self.assertFalse({152,155,158,243,244,245,249,250,251}&normal)
        self.assertTrue({243,244,245,249,250,251}<={mon.id for mon in available_species([2],True)})
        self.assertEqual(effective_generations([1],[1,2]),[1])
        self.assertEqual(effective_generations([1,2],[1]),[1])
        self.assertEqual(minimum_spawn_level(248),55)
        self.assertNotIn(248,{mon.id for mon in available_species([2],level=54)})
        self.assertEqual(EVOLUTIONS[159],(160,30))
        self.assertNotIn(172,EVOLUTIONS)  # Friendship is not replaced with a level trigger.
        self.assertNotIn(236,EVOLUTIONS)  # Tyrogue requires stat-dependent evolution.

    def test_hidden_power_and_false_swipe_have_useful_authentic_behavior(self):
        current=battle();current.player.ivs={key:31 for key in current.player.ivs}
        move=current._resolved_move(MOVES["hidden_power"],True)
        self.assertEqual((move.type,move.power),("dark",60))
        current.player.ivs={key:0 for key in current.player.ivs}
        self.assertEqual(current._resolved_move(MOVES["hidden_power"],True).type,"fighting")
        self.assertEqual(current._resolved_move(MOVES["hidden_power"],False),Battle.from_raw(current.raw())._resolved_move(MOVES["hidden_power"],False))
        current.wild_hp=1;current._player_attack(MOVES["false_swipe"])
        self.assertEqual(current.wild_hp,1)
        current.player_hp=1
        self.assertEqual(current._resolved_move(MOVES["flail"],True).power,200)


class JohtoProgressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_region_selection_preserves_data_and_blocks_active_battles(self):
        section=StoredSection({"badges":[gym.key for gym in KANTO_GYMS],"party":["partner"],"collection":[]})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section)
        ctx=SimpleNamespace(author=SimpleNamespace(id=42),send=AsyncMock(),clean_prefix="!")
        await Pokemon.gym_region_command.callback(cog,ctx,"johto")
        self.assertEqual(section.value,{"gym_region":"johto","badges":[gym.key for gym in KANTO_GYMS],"party":["partner"],"collection":[]})
        cog.battles={1:SimpleNamespace(user_id=42,state="active")}
        await Pokemon.gym_region_command.callback(cog,ctx,"kanto")
        self.assertEqual(section.value["gym_region"],"johto")
        self.assertIn("active battle",ctx.send.await_args.args[0])
        cog.battles={};await Pokemon.gym_region_command.callback(cog,ctx,"hoenn")
        self.assertEqual(section.value["gym_region"],"johto")
        self.assertIn("locked",ctx.send.await_args.args[0])

    async def test_johto_journey_keeps_all_kanto_badges_and_settles_once(self):
        player=OwnedPokemon.create("johto-player",160,70,seed=4)
        kanto=[gym.key for gym in KANTO_GYMS]
        stored={"collection":[player.raw()],"party":[player.instance_id],"badges":kanto.copy(),"gym_region":"johto"}
        section=SimpleNamespace(all=AsyncMock(side_effect=lambda:dict(stored)),set=AsyncMock(side_effect=lambda value:stored.update(value)))
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user_from_id=lambda user_id:section)
        for index,gym in enumerate(JOHTO_GYMS):
            with self.subTest(leader=gym.leader):
                self.assertEqual(next_gym(stored["badges"],"johto"),gym)
                current=Battle(200+index,42,1,2,3,player,*gym.team[0],pokemon_max_hp(player),1,battle_kind="gym",gym_key=gym.key,content_generation=2,catalog_version="bundled-gen2-gs-v1")
                current.initialize_opponents(gym.team)
                for species,level in gym.team:
                    current=Battle.from_raw(current.raw())
                    self.assertEqual((current.wild_species_id,current.wild_level),(species,level))
                    current.wild_hp=0;current._finish_if_needed()
                self.assertEqual(current.state,"won")
                await cog.sync_battle_player(current);await cog.sync_battle_player(Battle.from_raw(current.raw()))
                self.assertEqual(stored["badges"],kanto+[item.key for item in JOHTO_GYMS[:index+1]])
                self.assertEqual(current.result.count(gym.badge),1)
        self.assertIsNone(next_gym(stored["badges"],"johto"))
        self.assertIsNone(next_gym(stored["badges"],"kanto"))
        self.assertEqual(len(earned_badges(stored["badges"])),16)
        status=gym_status_embed(SimpleNamespace(),stored)
        self.assertEqual(status.title,"Johto Gym Challenge")
        self.assertEqual(status.fields[0].value,"8/8")
        self.assertIn("Johto",status.fields[1].value)
        self.assertEqual(stored["pokedex_stats"]["81"]["defeated"],2)

    async def test_new_johto_starter_and_sun_stone_mutations_are_persistent(self):
        section=StoredSection({"collection":[],"party":[],"starter_chosen":False})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={}
        cog.config=SimpleNamespace(user=lambda user:section,trades=AsyncMock(return_value={}))
        user=SimpleNamespace(id=42)
        starter=await cog.grant_starter(user,152)
        self.assertEqual((starter.species_id,starter.level),(152,1))
        self.assertEqual(section.value["gym_region"],"kanto")
        self.assertIsNone(await cog.grant_starter(user,155))
        sunkern=OwnedPokemon.create("seed",191,10,seed=1)
        section.value={"collection":[sunkern.raw()],"party":[sunkern.instance_id],"items":{"sun_stone":1}}
        result=await cog.apply_evolution_stone(user,"sun_stone","1")
        self.assertTrue(result[0])
        self.assertEqual(result[2].species_id,192)
        self.assertEqual(section.value["items"]["sun_stone"],0)
        self.assertEqual(section.value["collection"][0]["instance_id"],"seed")
        self.assertTrue(set(sunkern.moves)<=set(result[2].moves))
        self.assertIn(192,section.value["pokedex_caught"])
        self.assertFalse((await cog.apply_evolution_stone(user,"sun_stone","1"))[0])
        from pokemon.pokemon import evolve_owned_raw
        gloom=OwnedPokemon.create("gloom",44,25,seed=1)
        evolved,event=evolve_owned_raw(gloom.raw(),182)
        self.assertEqual(evolved["catalog_version"],"bundled-gen2-gba-modern-v3")
        self.assertEqual((evolved["instance_id"],event["from"]),("gloom",44))

    async def test_starters_sun_stone_and_regional_art(self):
        view=StarterView(SimpleNamespace(),42)
        self.assertEqual(view.cycle(-1),501)
        self.assertEqual(view.cycle(1),1)
        self.assertEqual(set(STARTERS),{1,4,7,152,155,158,252,255,258,387,390,393,495,498,501})
        owned=OwnedPokemon.create("sun",191,10,seed=1)
        conf={"collection":[owned.raw()],"party":[owned.instance_id],"items":{"sun_stone":1}}
        self.assertEqual(Pokemon.field_stone_targets(conf,"sun_stone")[0][-1],"Sunflora")
        bag=FieldBagView(SimpleNamespace(),42,conf)
        sun=next(button for button in bag.children if getattr(button,"item_key",None)=="sun_stone")
        self.assertFalse(sun.disabled);self.assertEqual(sun.row,2)
        renderer=BattleRenderer(Path(tempfile.gettempdir())/"johto-render")
        data=io.BytesIO();Image.new("RGBA",(40,40),(80,140,90,255)).save(data,"PNG");sprite=data.getvalue()
        current=battle();current.battle_kind="gym";current.state="won"
        for gym in JOHTO_GYMS:
            with self.subTest(leader=gym.leader):
                with Image.open(io.BytesIO(gym_leader_image(gym.key))) as image:self.assertEqual(image.convert("RGBA").getpixel((0,0))[3],0)
                icon=renderer._badge_icon(gym.key,32)
                self.assertIsNotNone(icon.getchannel("A").getbbox())
                current.gym_key=gym.key
                with Image.open(renderer._gym_victory_sync(current,[sprite])) as image:self.assertEqual(image.size,(800,450))
        with Image.open(renderer._trainer_card_sync("Trainer",{"badges":list(GYMS)},[],[],"gold")) as image:self.assertEqual(image.size,(800,718))
        with Image.open(renderer._bag_card_sync([("sun_stone","Sun Stone",1)]*6,"Trainer")) as image:self.assertEqual(image.size,(640,328))
