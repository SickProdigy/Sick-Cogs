import random
import asyncio
import io
import discord
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pokemon.catalog import PokemonCatalog
from pokemon.data import SPECIES
from pokemon.gyms import COMPLETED_GYMS,KANTO_GYMS,JOHTO_GYMS,REGION_GYMS,selected_area,gym_status_embed,next_gym,trainer_profile_embed
from pokemon.models import Battle,OwnedPokemon,pokemon_max_hp
from pokemon.pokemon import BIOMES, GLOBAL, GUILD, USER, MART_ITEMS, PACE, SPAWN_PROFILES, STONE_EVOLUTIONS, TRADE_EVOLUTIONS, Pokemon, active_guild_encounters, effective_center_cooldown, effective_concurrency, effective_encounter_timeout, effective_timer_minutes, jittered_spawn_due, activity_weight, authentic_moves_raw, available_species, biome_weight, bounded_pace, effective_generations, encounter_gender, encounter_is_expired, encounter_shiny, encounter_needs_level_migration, encounter_returns_after_timeout, first_pokedex_registration, format_quiet_clock, parse_quiet_clock, quiet_hours_active, grant_mart_item, mart_item_key, mart_prices, mart_purchase, migrate_ball_items, migrated_pokedex_stats, minimum_spawn_level, pace_for_settings, pokemon_needs_center, rarity_tier, scaled_wild_level, spawn_weight, repair_underleveled_evolution_moves, store_caught_pokemon, vip_pack_values
from pokemon.pokedex import POKEDEX_STYLES, PokedexSession, PokedexView, generation_entries, render_pokedex, resolve_style
from pokemon.tests.test_models import battle
from pokemon.views import BagView, BattleView, EncounterView, CollectionBrowserView, FieldBagView, FieldMedicineView, FieldStoneView, FieldEvolutionResultView, ReleasePokemonView, FightView, PartyPlacementView, PartyView, StarterView, MainMenuView, TradeView, TradeLobbyView, TradeCollectionView, GymChallengeView


class StoredValue:
    def __init__(self,value):
        self.value=value

    async def __call__(self):
        return self.value

    async def set(self,value):
        self.value=value


class StoredSection:
    def __init__(self,value):
        self.value=value

    async def all(self):
        return self.value

    async def set(self,value):
        self.value=value

    async def clear(self):
        self.value={}


class StoredEncounters:
    def __init__(self):
        self.value = {}

    async def __call__(self):
        await asyncio.sleep(0)
        return dict(self.value)

    async def set(self, value):
        await asyncio.sleep(0)
        self.value = dict(value)


class CogPolicyTests(unittest.TestCase):
    def test_pacing_presets_are_ordered(self):
        self.assertLess(PACE["active"][0],PACE["normal"][0])
        self.assertLess(PACE["normal"][0],PACE["relaxed"][0])
        self.assertLess(PACE["active"][2],PACE["relaxed"][2])
        self.assertEqual(pace_for_settings(*PACE["normal"]),"normal")
        self.assertEqual(pace_for_settings(7,13,90),"custom")

    def test_active_slots_filter_terminal_records_and_jitter_stays_bounded(self):
        records={"1":{"guild_id":7,"state":"open"},"2":{"guild_id":7,"state":"won"},"3":{"guild_id":8,"state":"battle"}}
        self.assertEqual(set(active_guild_encounters(records,7)),{1})
        now=datetime.now(timezone.utc)
        self.assertEqual((jittered_spawn_due(now,5,SimpleNamespace(uniform=lambda low,high:.8))-now).total_seconds(),240)
        self.assertEqual((jittered_spawn_due(now,5,SimpleNamespace(uniform=lambda low,high:1.2))-now).total_seconds(),360)

    def test_shiny_roll_uses_modern_one_in_4096_odds(self):
        self.assertTrue(encounter_shiny(SimpleNamespace(randrange=lambda limit:0)))
        self.assertFalse(encounter_shiny(SimpleNamespace(randrange=lambda limit:1)))

    def test_quiet_hours_support_daytime_overnight_and_validation(self):
        self.assertEqual(parse_quiet_clock("22:05"),1325);self.assertEqual(format_quiet_clock(1325),"22:05")
        with self.assertRaises(ValueError):parse_quiet_clock("25:00")
        daytime={"quiet_timezone":"UTC","quiet_start":8*60,"quiet_end":17*60}
        self.assertTrue(quiet_hours_active(daytime,datetime(2026,10,7,12,tzinfo=timezone.utc)))
        self.assertFalse(quiet_hours_active(daytime,datetime(2026,10,7,20,tzinfo=timezone.utc)))
        overnight={"quiet_timezone":"America/New_York","quiet_start":22*60,"quiet_end":8*60}
        self.assertTrue(quiet_hours_active(overnight,datetime(2026,10,8,3,tzinfo=timezone.utc)))
        self.assertFalse(quiet_hours_active(overnight,datetime(2026,10,8,17,tzinfo=timezone.utc)))
        self.assertFalse(quiet_hours_active({**overnight,"quiet_timezone":"Missing/Zone"},datetime.now(timezone.utc)))

    def test_ball_inventory_migration_is_additive_and_idempotent(self):
        data={"items":{"potion":2,"great_ball":9}}
        self.assertEqual(migrate_ball_items(data)["items"],{"potion":2,"great_ball":9,"ultra_ball":1})
        self.assertEqual(migrate_ball_items(data)["items"],{"potion":2,"great_ball":9,"ultra_ball":1})

    def test_pokedex_stat_migration_preserves_known_minimums(self):
        data={"pokedex_seen":[63,25],"pokedex_caught":[25],"collection":[{"species_id":25},{"species_id":25}]}
        stats=migrated_pokedex_stats(data)
        self.assertEqual(stats["63"],{"seen":1,"battled":0,"defeated":0,"caught":0,"escaped":0})
        self.assertEqual((stats["25"]["seen"],stats["25"]["caught"]),(1,2))

    def test_first_catch_only_requires_pokedex_registration_once(self):
        self.assertTrue(first_pokedex_registration({"pokedex_caught":[]},25))
        self.assertFalse(first_pokedex_registration({"pokedex_caught":[25]},25))

    def test_collection_capacity_grandfathers_excess_without_storing_more(self):
        existing=[OwnedPokemon.create(f"p{index}",1,1,seed=index).raw() for index in range(247)]
        conf={"collection":existing};caught=OwnedPokemon.create("new",4,1,seed=999)
        self.assertFalse(store_caught_pokemon(conf,caught,246));self.assertEqual(len(conf["collection"]),247)
        conf["collection"].pop();self.assertFalse(store_caught_pokemon(conf,caught,246));self.assertEqual(len(conf["collection"]),246)
        conf["collection"].pop();self.assertTrue(store_caught_pokemon(conf,caught,246));self.assertEqual(len(conf["collection"]),246)

    def test_missing_persisted_vip_pack_uses_complete_defaults(self):
        self.assertEqual(vip_pack_values(None),{"balls":20,"great_ball":5,"ultra_ball":2,"potion":10,"revive":3})
        self.assertEqual(vip_pack_values({"balls":30})["great_ball"],5)

    def test_monthly_vip_pack_is_idempotent_and_renews_next_utc_month(self):
        conf={"balls":0,"items":{},"vip_reward_month":None};pack={"balls":20,"great_ball":5,"ultra_ball":2,"potion":10,"revive":3};cog=Pokemon.__new__(Pokemon)
        self.assertTrue(cog.apply_vip_monthly(conf,True,pack,datetime(2026,10,1,tzinfo=timezone.utc)))
        self.assertFalse(cog.apply_vip_monthly(conf,True,pack,datetime(2026,10,31,tzinfo=timezone.utc)))
        self.assertEqual((conf["balls"],conf["items"]),(20,{"great_ball":5,"ultra_ball":2,"potion":10,"revive":3}))
        self.assertTrue(cog.apply_vip_monthly(conf,True,pack,datetime(2026,11,1,tzinfo=timezone.utc)));self.assertEqual(conf["balls"],40)

    def test_activity_weight_is_bounded(self):
        self.assertEqual([activity_weight(n) for n in (0, 1, 2, 8)], [1, 1, 2, 3])

    def test_regional_areas_ignore_legacy_choices(self):
        badges = []
        for region, leaders in REGION_GYMS.items():
            conf = {"gym_region": region, "badges": badges}
            self.assertEqual((selected_area(conf).low, selected_area(conf).high), (2, 5))
            conf.update(party=["lead", "ace"], collection=[
                {"instance_id":"lead", "level":15}, {"instance_id":"ace", "level":55},
                {"instance_id":"boxed", "level":95}])
            for gym in leaders:
                badges.append(gym.key)
                self.assertEqual((selected_area(conf).low, selected_area(conf).high), (53, 57))
            conf["wild_areas"] = {region: "Opening Route"}
            self.assertEqual(selected_area(conf).name, "Summit")
            self.assertEqual(selected_area(conf).low, 53)

    def test_spawn_gender_obeys_species_ratio(self):
        female_rng=SimpleNamespace(randrange=lambda maximum:0)
        male_rng=SimpleNamespace(randrange=lambda maximum:7)
        self.assertEqual(encounter_gender(SimpleNamespace(gender_rate=4),female_rng),"female")
        self.assertEqual(encounter_gender(SimpleNamespace(gender_rate=4),male_rng),"male")
        self.assertEqual(encounter_gender(SimpleNamespace(gender_rate=-1),female_rng),"genderless")

    def test_locked_level_one_encounter_is_not_rerolled_on_claim(self):
        self.assertFalse(encounter_needs_level_migration({"level": 1, "level_locked": True}))
        self.assertTrue(encounter_needs_level_migration({"level": 1}))
        self.assertTrue(encounter_needs_level_migration({"level": 0, "level_locked": True}))

    def test_wild_level_scales_near_player(self):
        self.assertEqual(scaled_wild_level(1,-2),1)
        self.assertEqual(scaled_wild_level(20,4),24)
        self.assertEqual(scaled_wild_level(50,2),52)
        self.assertEqual(scaled_wild_level(100,2),100)

    def test_spawn_pool_excludes_starters_specials_and_filters_generation(self):
        pool = available_species([1])
        self.assertTrue(pool)
        self.assertFalse({1,4,7,144,145,146,150,151} & {item.id for item in pool})
        self.assertTrue({144,145,146,150,151} <= {item.id for item in available_species([1],True)})
        self.assertEqual(available_species([]), [])

    def test_level_evolved_species_unlock_at_plausible_levels(self):
        low_ids={item.id for item in available_species([1],level=3)}
        level_40_ids={item.id for item in available_species([1],level=40)}
        self.assertIn(77,low_ids)
        self.assertNotIn(78,low_ids)
        self.assertIn(78,level_40_ids)
        self.assertEqual(minimum_spawn_level(78),40)
        self.assertEqual(minimum_spawn_level(149),55)

    def test_friendly_rarity_is_noticeable_without_being_extreme(self):
        common=SPECIES[19];rare=SPECIES[147];very_rare=SPECIES[113]
        self.assertEqual((rarity_tier(common),rarity_tier(rare),rarity_tier(very_rare)),("common","rare","very_rare"))
        self.assertEqual((spawn_weight(common),spawn_weight(rare),spawn_weight(very_rare)),(100,35,15))
        self.assertGreater(spawn_weight(very_rare),spawn_weight(very_rare,"challenging"))
        self.assertEqual(set(BIOMES),{"mixed","forest","cave","shoreline","mountain","grassland","urban"})
        self.assertGreater(biome_weight(SPECIES[1],"forest"),biome_weight(SPECIES[1],"shoreline"))
        self.assertGreater(biome_weight(SPECIES[7],"shoreline"),biome_weight(SPECIES[7],"forest"))
        self.assertEqual(spawn_weight(common,"friendly","mixed"),spawn_weight(common))

    def test_global_policy_clamps_server_pace_and_generations(self):
        self.assertEqual(GUILD["battle_timeout"],15*60)
        self.assertEqual((GLOBAL["minimum_timer"],GLOBAL["maximum_concurrency"]),(15,5))
        policy={"minimum_threshold":12,"minimum_cooldown":240}
        self.assertEqual(bounded_pace(5,9,60,policy),(12,12,240))
        self.assertEqual(bounded_pace(18,30,300,policy),(18,30,300))
        self.assertEqual(effective_generations([1,2],[1]),[1])
        self.assertEqual(effective_generations([2],[1]),[])
        self.assertEqual(effective_concurrency({"max_active_encounters":4},{"maximum_concurrency":2}),2)
        self.assertEqual(effective_concurrency({"max_active_encounters":4,"concurrency_owner_override":True},{"maximum_concurrency":2}),4)

    def test_expiry_requires_active_state_and_valid_deadline(self):
        now = datetime.now(timezone.utc)
        expired = (now - timedelta(seconds=1)).isoformat()
        self.assertTrue(encounter_is_expired({"state": "open", "expires_at": expired}, now))
        self.assertFalse(encounter_is_expired({"state": "caught", "expires_at": expired}, now))
        self.assertFalse(encounter_is_expired({"state": "open", "expires_at": "bad"}, now))
        self.assertTrue(encounter_returns_after_timeout({"state":"battle","battle":{}}))
        self.assertFalse(encounter_returns_after_timeout({"kind":"gym","state":"battle","battle":{}}))
        self.assertFalse(encounter_returns_after_timeout({"state":"battle","battle":{"action_count":1}}))

    def test_bundled_generation_one_catalog_is_complete(self):
        path = Path(__file__).parents[1] / "gen1.json"
        self.assertEqual(PokemonCatalog(path).load(), 151)
        self.assertEqual((SPECIES[29].name,SPECIES[32].name),("Nidoran","Nidoran"))
        self.assertEqual(set(range(1, 152)), {key for key in SPECIES if key <= 151})
        self.assertTrue(all(SPECIES[key].abilities for key in range(1,152)))
        self.assertEqual(SPECIES[81].gender_rate,-1)

    def test_old_runtime_cache_keeps_bundled_learnsets(self):
        with tempfile.TemporaryDirectory() as folder:
            bundled=Path(__file__).parents[1] / "gen1.json"
            runtime=Path(folder) / "catalog.json"
            item=PokemonCatalog.to_cached(SPECIES[19]);item["learnset"]=[[1,"tackle"]];item["moves"]=["tackle"]
            runtime.write_text(json.dumps({"schema":1,"species":[item]}),encoding="utf-8")
            PokemonCatalog(runtime,bundled).load()
            self.assertGreater(len(SPECIES[19].learnset),1)
            self.assertEqual(SPECIES[19].moves,("tackle","tail_whip"))

    def test_old_owned_moves_migrate_in_place(self):
        pokemon=OwnedPokemon.create("legacy",4,10,seed=2)
        raw=pokemon.raw();raw["moves"]=["scratch","ember"];raw["move_pp"]={"scratch":7,"ember":1}
        migrated=authentic_moves_raw(raw)
        self.assertEqual(migrated["instance_id"],"legacy")
        self.assertEqual(migrated["moves"],["scratch","growl","ember"])
        self.assertEqual((migrated["move_pp"]["growl"],migrated["move_pp"]["scratch"],migrated["move_pp"]["ember"]),(40,7,1))

    def test_catalog_cache_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.json"
            item = SPECIES[25]
            payload = {"schema": 1, "species": [PokemonCatalog.to_cached(item)]}
            path.write_text(json.dumps(payload), encoding="utf-8")
            self.assertEqual(PokemonCatalog(path).load(), 1)
            self.assertEqual(SPECIES[25], item)

    def test_terminal_battle_embed_hides_active_controls(self):
        current=battle();current.trainer_name="SickProdigy";current.state="won";current.result="The wild Pokemon fainted. Gained 80 XP."
        embed=Pokemon.battle_embed(Pokemon.__new__(Pokemon),current)
        self.assertIn("SickProdigy defeated",embed.title)
        self.assertNotIn("Moves",[field.name for field in embed.fields])
        self.assertIsNone(embed.footer.text)

    def test_terminal_battle_embed_uses_state_specific_titles(self):
        current=battle();current.trainer_name="SickProdigy";wild=SPECIES[current.wild_species_id]
        current.state="caught";current.caught_count=5
        caught_embed=Pokemon.battle_embed(Pokemon.__new__(Pokemon),current)
        self.assertEqual(caught_embed.title,f"Gotcha! {wild.name} was caught by SickProdigy!")
        self.assertIn("Caught: **5**",caught_embed.fields[0].value)
        current.state="ran"
        escaped=Pokemon.battle_embed(Pokemon.__new__(Pokemon),current)
        self.assertEqual(escaped.title,"SickProdigy got away safely!")
        self.assertEqual(escaped.fields,[])
        self.assertIsNone(escaped.thumbnail.url)
        current.escape_reason="move:Roar";current.result=f"{wild.name} used Roar. {wild.name} escaped!"
        forced=Pokemon.battle_embed(Pokemon.__new__(Pokemon),current)
        self.assertEqual(forced.title,f"{wild.name} escaped!");self.assertIn("used Roar",forced.description)
        current.escape_reason="";current.state="lost"
        current.result=f"{wild.name} escaped! Your party has no conscious Pokemon. Go to a Pokemon Center to heal."
        embed=Pokemon.battle_embed(Pokemon.__new__(Pokemon),current)
        self.assertEqual(embed.title,f"{wild.name} escaped from SickProdigy!")
        self.assertIn("Pokemon Center",embed.description)

    def test_install_message_uses_registered_admin_group(self):
        metadata=json.loads((Path(__file__).parents[1] / "info.json").read_text(encoding="utf-8"))
        self.assertIn("[p]pokemonset channel #channel",metadata["install_msg"])
        self.assertNotIn("[p]pokemon set channel",metadata["install_msg"])
        self.assertEqual(metadata["version"],Pokemon.__version__)

    def test_expected_command_surfaces_are_separate_and_documented(self):
        player_names={command.qualified_name for command in Pokemon.pokemon.walk_commands()}
        self.assertEqual(set(Pokemon.pokemon.aliases),{"pkmn","poke"})
        admin_names={command.qualified_name for command in Pokemon.pokemon_set.walk_commands()}
        owner_names={command.qualified_name for command in Pokemon.pokemon_owner_set.walk_commands()}
        self.assertEqual(set(Pokemon.pokemon_set.aliases),{"pokeset","pkmnset"})
        self.assertEqual(set(Pokemon.pokemon_owner_set.aliases),{"pokeownerset","pkmnownerset"})
        self.assertNotIn("pokemon heal",player_names)
        self.assertFalse(any(name.startswith("pokemon set") for name in player_names))
        self.assertIn("pokemon center",player_names)
        self.assertIn("pokemon trade",player_names)
        self.assertIn("pokemon trade cancel",player_names)
        self.assertIn("pokemon trade collection",player_names)
        self.assertIn("pokemon trade give",player_names)
        self.assertIn("pokemon collection release",player_names)
        self.assertIn("pokemon mart",player_names)
        self.assertIn("pokemon achievements",player_names)
        self.assertIn("pokemon research",player_names)
        self.assertIn("pokemon buy",player_names)
        self.assertIn("pokemon use potion",player_names)
        self.assertIn("pokemon use revive",player_names)
        self.assertIn("pokemon use stone",player_names)
        self.assertIn("pokemon pokedex",player_names)
        self.assertIn("pokemon gym challenge",player_names)
        self.assertIn("pokemon party add",player_names)
        self.assertIn("pokemon moves",player_names)
        self.assertIn("pokemon profilestyle",player_names)
        self.assertIn("pokemon menustyle",player_names)
        self.assertIn("pokemonset pace",admin_names)
        self.assertIn("pokemonownerset pace",owner_names)
        self.assertIn("pokemonset notifications",admin_names)
        self.assertIn("pokemonset notificationrole",admin_names)
        self.assertIn("pokemonset quiethours",admin_names)
        self.assertIn("pokemonset battleexpiry",admin_names)
        self.assertIn("pokemonset encountertime",admin_names)
        self.assertIn("pokemonownerset encountertime",owner_names)
        self.assertIn("pokemonownerset encounterlimits",owner_names)
        self.assertIn("pokemonownerset viprole",owner_names)
        self.assertIn("pokemonownerset vipclear",owner_names)
        self.assertIn("pokemonownerset vippack",owner_names)
        self.assertNotIn("pokemonset martprice",admin_names)
        self.assertIn("pokemonownerset martprice",owner_names)
        self.assertIn("pokemonset concurrency",admin_names)
        self.assertIn("pokemonownerset globalconcurrency",owner_names)
        self.assertIn("pokemonownerset concurrency",owner_names)
        self.assertIn("pokemonownerset timer",owner_names)
        self.assertIn("pokemonownerset timermin",owner_names)
        self.assertIs(Pokemon.pokemon_owner_set.get_command("globalstatus"),Pokemon.pokemon_owner_set.get_command("settings"))
        self.assertIs(Pokemon.pokemon_owner_set.get_command("globalstatus"),Pokemon.pokemon_owner_set.get_command("status"))
        self.assertIn("pokemonset centercooldown",admin_names)
        self.assertIn("pokemonownerset centercooldown",owner_names)
        self.assertNotIn("pokemonset rarity",admin_names)
        self.assertIn("pokemonownerset rarity",owner_names)
        self.assertNotIn("pokemonset catalogsync",admin_names)
        self.assertIn("pokemonownerset catalogsync",owner_names)
        self.assertNotIn("pokemonset resetplayer",admin_names)
        self.assertIn("pokemonownerset resetplayer",owner_names)
        self.assertIn("pokemonset mode",admin_names)
        self.assertIn("pokemonset timer",admin_names)
        self.assertIs(Pokemon.pokemon_set.get_command("settings"),Pokemon.pokemon_set.get_command("status"))
        self.assertIn("Server administration",Pokemon.pokemon.help)
        self.assertEqual(Pokemon.pokemon_set.get_command("channel").help,"Enable wild encounters in a channel.")
        player_commands=list(Pokemon.pokemon.walk_commands())
        self.assertEqual([command.qualified_name for command in player_commands if not command.help],[])
        for command in player_commands:
            summary=command.help.strip().splitlines()[0]
            self.assertLessEqual(len(summary),70,command.qualified_name)
            self.assertTrue(summary.endswith("."),command.qualified_name)


class GymProgressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()

    def test_kanto_gyms_are_ordered_and_complete(self):
        self.assertEqual([gym.key for gym in KANTO_GYMS],["boulder","cascade","thunder","rainbow","soul","marsh","volcano","earth"])
        self.assertEqual(next_gym([]).leader,"Brock")
        self.assertEqual(next_gym([]).team,((74,12),(95,14)))
        self.assertEqual((next_gym(["boulder"]).leader,next_gym(["boulder"]).team),("Misty",((120,18),(121,21))))
        self.assertIsNone(next_gym([gym.key for gym in KANTO_GYMS]))
        self.assertTrue({gym.key for gym in (*KANTO_GYMS,*JOHTO_GYMS)}<=COMPLETED_GYMS)

    def test_badge_case_and_profile_show_journey(self):
        user=SimpleNamespace(display_name="SickProdigy",display_avatar=SimpleNamespace(url="https://example.com/avatar.png"))
        conf={"badges":["boulder"],"collection":[],"party":[],"balls":10,"pokedex_seen":[],"pokedex_caught":[]}
        profile=trainer_profile_embed(user,conf,300)
        self.assertIn("SickProdigy",profile.title)
        self.assertIn("1/40",profile.fields[0].name)
        self.assertIn("Misty",profile.footer.text);self.assertNotIn("Locked",profile.footer.text)
        self.assertEqual([field.name for field in profile.fields],["Badge Case · 1/40","Pokedex","Collection","Partner"])
        self.assertFalse(profile.fields[1].inline);self.assertFalse(profile.fields[2].inline)
        self.assertIn("Next badge: Cascade Badge",profile.fields[0].value)
        status=gym_status_embed(user,conf,"!poke gym challenge","attachment://gym-leader-misty.png")
        self.assertEqual(status.fields[1].value,"Misty · Cerulean City");self.assertNotIn("Poke Balls",status.fields[1].value);self.assertNotIn("Staryu",status.fields[1].value);self.assertNotIn("Starmie",status.fields[1].value);self.assertIn("!poke gym challenge",status.footer.text)
        self.assertEqual(status.thumbnail.url,"attachment://gym-leader-misty.png")
        locked=gym_status_embed(user,{**conf,"badges":["boulder","cascade"]},"!poke gym challenge")
        self.assertEqual(locked.fields[2].value,"Thunder Badge");self.assertEqual(locked.fields[1].value,"Lt. Surge · Vermilion City");self.assertNotIn("Locked",locked.fields[1].name)


class PokedexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()

    def test_generation_entries_are_sorted_and_complete(self):
        entries=generation_entries(1)
        self.assertEqual([item.id for item in entries],list(range(1,152)))

    def test_pagination_filters_and_search(self):
        session=PokedexSession(1,{25,26},{25})
        self.assertEqual(session.pages,11)
        session.filter_name="caught"
        self.assertEqual([item.id for item in session.entries()],[25])
        self.assertTrue(session.search("Pikachu"))
        self.assertEqual(session.selected_id,25)
        self.assertFalse(session.search("Sandshrew"))
        self.assertTrue(session.search("26"))
        self.assertEqual(session.selected_id,26)

    def test_unlock_levels_do_not_leak_hidden_details(self):
        unseen=PokedexSession(1,set(),set(),selected_id=25)
        unseen_text=render_pokedex(unseen).description
        self.assertNotIn("Pikachu",unseen_text)
        self.assertNotIn("Electric",unseen_text)
        seen=PokedexSession(1,{25},set(),selected_id=25,stats={"25":{"seen":3,"battled":2,"defeated":1,"caught":0,"escaped":1}})
        seen_text=render_pokedex(seen).description
        self.assertIn("Seen: 3 | Battled: 2 | Defeated: 1 | Caught: 0 | Escaped: 1",seen_text)
        self.assertIn("Electric",seen_text)
        self.assertNotIn("Catch rate",seen_text)
        caught=PokedexSession(1,{25},{25},selected_id=25)
        caught_text=render_pokedex(caught).description
        self.assertIn("Catch rate",caught_text)
        self.assertIn("Speed",caught_text)

    def test_retro_list_uses_names_without_redundant_status_symbols(self):
        session=PokedexSession(1,{25,26},{25},page=1)
        text=render_pokedex(session).description
        self.assertIn("| #025  PIKACHU",text)
        self.assertIn("| #026  RAICHU",text)
        unseen_text=render_pokedex(PokedexSession(1,set(),set())).description
        self.assertIn("| #001  ???",unseen_text)
        self.assertNotIn("| O #",text)
        self.assertNotIn("| o #",text)
        session.selected_id=25
        self.assertIn("| CAUGHT",render_pokedex(session).description)
        self.assertNotIn("O CAUGHT",render_pokedex(session).description)

    def test_styles_are_modular_and_fall_back_to_retro(self):
        self.assertEqual(set(POKEDEX_STYLES),{"retro","compact"})
        self.assertEqual(resolve_style("missing").key,"retro")
        session=PokedexSession(1,{25},{25},style="compact",selected_id=25)
        self.assertIn("Pikachu",render_pokedex(session).title)


    def test_gift_transfer_is_idempotent_and_repairs_both_parties(self):
        first=OwnedPokemon.create("first",1,5,seed=1).raw();second=OwnedPokemon.create("second",4,5,seed=2).raw();keeper=OwnedPokemon.create("keeper",7,5,seed=3).raw();recipient_mon=OwnedPokemon.create("recipient",25,5,seed=4).raw()
        offerer={"collection":[first,second,keeper],"party":["first","second"]};recipient={"collection":[recipient_mon],"party":["recipient"]}
        offerer,recipient=Pokemon.gift_collections_after(offerer,recipient,[first,second]);self.assertEqual([raw["instance_id"] for raw in offerer["collection"]],["keeper"]);self.assertEqual(offerer["party"],["keeper"]);self.assertEqual(len(recipient["collection"]),3)
        offerer,recipient=Pokemon.gift_collections_after(offerer,recipient,[first,second]);self.assertEqual(len(recipient["collection"]),3)

    def test_trade_transfer_repairs_party_and_reservations_are_exact(self):
        outgoing=OwnedPokemon.create("outgoing",4,5,seed=1).raw();incoming=OwnedPokemon.create("incoming",7,6,seed=2).raw();spare=OwnedPokemon.create("spare",1,4,seed=3).raw()
        updated=Pokemon.trade_collection_after({"collection":[outgoing,spare],"party":["outgoing"]},"outgoing",incoming)
        self.assertEqual({raw["instance_id"] for raw in updated["collection"]},{"incoming","spare"});self.assertEqual(updated["party"],["incoming"])
        updated=Pokemon.trade_collection_after({"collection":[outgoing,spare],"party":["spare","outgoing"]},"outgoing",incoming)
        self.assertEqual(updated["party"],["spare"])
        trades={"1":{"state":"offered","offered_id":"outgoing","requested_id":"incoming"},"2":{"state":"completed","offered_id":"spare","requested_id":"done"}}
        self.assertTrue(Pokemon.trade_reserved(trades,"outgoing"));self.assertFalse(Pokemon.trade_reserved(trades,"spare"));self.assertFalse(Pokemon.trade_reserved(trades,"outgoing",1))

class CogAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_battle_result_attachment_is_keyed_to_psyduck_and_electabuzz(self):
        player=OwnedPokemon.create("psyduck",54,30,seed=7)
        current=Battle(88,100,1,2,3,player,125,30,80,0,seed=9)
        current.state="won";current.action_count=7;current.trainer_name="SickProdigy"
        cog=Pokemon.__new__(Pokemon);cog.bot=SimpleNamespace(get_user=lambda _user_id:None)
        cog.renderer=SimpleNamespace(battle=AsyncMock(return_value=io.BytesIO(b"image")))
        embed,files=await cog.rendered_battle(current)
        filename="battle-88-7-won-54-125.png"
        self.assertEqual(embed.title,"SickProdigy defeated Electabuzz!")
        self.assertEqual(embed.image.url,f"attachment://{filename}")
        self.assertEqual(files[0].filename,filename)
        cog.renderer.battle.assert_awaited_once_with(current,avatar_data=None)

    async def test_victory_embed_attachment_and_renderer_use_the_same_switched_winner(self):
        first=OwnedPokemon.create("first",4,20,seed=1);second=OwnedPokemon.create("second",7,20,seed=2);current=Battle(89,100,1,2,3,first,125,30,1,20,seed=9,trainer_name="SickProdigy")
        current.initialize_party([first,second]);current.player_hp=0;current._finish_if_needed();current.switch_to(1);current.wild_hp=0;current._finish_if_needed()
        cog=Pokemon.__new__(Pokemon);cog.bot=SimpleNamespace(get_user=lambda _user_id:None);cog.renderer=SimpleNamespace(battle=AsyncMock(return_value=io.BytesIO(b"image")))
        embed,files=await cog.rendered_battle(current);filename=f"battle-89-{current.action_count}-won-7-125.png"
        self.assertEqual(embed.fields[0].name,"Squirtle HP");self.assertEqual(embed.image.url,f"attachment://{filename}");self.assertEqual(files[0].filename,filename)
        self.assertEqual(current.victory_player_id,"second");cog.renderer.battle.assert_awaited_once_with(current,avatar_data=None)

    async def test_active_gym_battle_uses_the_trainer_avatar(self):
        current=battle();current.battle_kind="gym";current.gym_key="boulder";avatar=SimpleNamespace(with_size=lambda size:SimpleNamespace(read=AsyncMock(return_value=b"avatar")));user=SimpleNamespace(display_avatar=avatar)
        cog=Pokemon.__new__(Pokemon);cog.bot=SimpleNamespace(get_user=lambda user_id:user);cog.renderer=SimpleNamespace(battle=AsyncMock(return_value=io.BytesIO(b"image")))
        await cog.rendered_battle(current)
        cog.renderer.battle.assert_awaited_once_with(current,avatar_data=b"avatar")

    async def test_pokedex_registration_names_the_trainer(self):
        pokemon=OwnedPokemon.create("registration",39,3,seed=2)
        cog=Pokemon.__new__(Pokemon);cog.renderer=SimpleNamespace(pokedex_registration=AsyncMock(return_value=io.BytesIO(b"png")))
        embed,files=await cog.rendered_pokedex_registration(pokemon,"  SickProdigy  ",42)
        self.assertEqual(embed.description,"New Pokemon data was added to SickProdigy's Pokedex.")
        cog.renderer.pokedex_registration.assert_awaited_once_with(pokemon,"SickProdigy",42,649)
        self.assertEqual(len(files),1)

    async def test_owner_can_preview_registration_without_mutating_progress(self):
        pokemon=OwnedPokemon.create("registration",108,22,seed=2)
        conf={"collection":[pokemon.raw()],"pokedex_caught":[25,108]}
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda _user:StoredSection(conf))
        cog.rendered_pokedex_registration=AsyncMock(return_value=(discord.Embed(title="Lickitung was registered!"),[]))
        author=SimpleNamespace(display_name="SickProdigy");ctx=SimpleNamespace(author=author,send=AsyncMock())
        await Pokemon.preview_registration.callback(cog,ctx,species_name="Lickitung")
        cog.rendered_pokedex_registration.assert_awaited_once_with(pokemon,"SickProdigy",2,len(SPECIES))
        sent=ctx.send.await_args.kwargs
        self.assertEqual(sent["embed"].footer.text,"Owner preview only - no Pokemon progress was changed.")
        self.assertEqual(conf["pokedex_caught"],[25,108])


    async def test_owner_card_preview_builds_terminal_scene_without_mutating_party(self):
        first=OwnedPokemon.create("first",25,7,seed=2);second=OwnedPokemon.create("second",66,8,seed=3);first.current_hp=4
        conf={"collection":[first.raw(),second.raw()],"party":["first","second"],"pokedex_caught":[25,66]}
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda _user:StoredSection(conf));cog.rendered_battle=AsyncMock(return_value=(discord.Embed(title="Victory!"),[]))
        author=SimpleNamespace(id=7,display_name="SickProdigy");ctx=SimpleNamespace(author=author,guild=SimpleNamespace(id=8),channel=SimpleNamespace(id=9),send=AsyncMock())
        await cog._preview_card(ctx,"victory","Pikachu")
        battle=cog.rendered_battle.await_args.args[0]
        self.assertEqual((battle.state,battle.wild_species_id,battle.participants),("won",25,["first","second"]))
        cog.vip_capacity=AsyncMock(return_value=486)
        await cog._preview_card(ctx,"caught","Pikachu")
        self.assertEqual(cog.rendered_battle.await_args.args[0].collection_usage,"2/486")
        self.assertEqual(len(conf["collection"]),2)
        self.assertEqual(conf["collection"][0]["current_hp"],4)
        self.assertEqual(ctx.send.await_args.kwargs["embed"].footer.text,"Owner preview only - no Pokemon progress was changed.")


    async def test_timed_mode_tracks_recent_trainer_for_spawn_level_without_activity_points(self):
        conf={"enabled":True,"spawn_mode":"timed","channels":[10]}
        trainer=OwnedPokemon.create("trainer",4,6,seed=1)
        cog=Pokemon.__new__(Pokemon);cog.activity={};cog.recent_users={};cog.recent_trainers={};cog.recent_content={}
        cog.config=SimpleNamespace(
            guild=lambda guild:StoredSection(conf),
            user_from_id=lambda user_id:StoredSection({"collection":[trainer.raw()], "party":[trainer.instance_id]}),
        )
        message=SimpleNamespace(guild=SimpleNamespace(id=42),channel=SimpleNamespace(id=10),author=SimpleNamespace(id=7,bot=False),content="hello trainers")

        await cog.record_activity(message)
        region, area = await cog.spawn_area(42, random.Random(1))

        self.assertEqual((region, area.low, area.high), ("kanto", 4, 8))
        self.assertEqual(cog.activity,{})
        self.assertIn(7, next(iter(cog.recent_trainers[42].values())))

    async def test_activity_weight_follows_guild_minutes_and_skips_nonplayers(self):
        cog = Pokemon.__new__(Pokemon)
        profiles = {7: {"party":["ace"], "collection":[{"instance_id":"ace","level":99}]},
                    8: {"party":["lead"], "collection":[{"instance_id":"lead","level":10}]}, 9:{}}
        cog.config = SimpleNamespace(user_from_id=lambda uid:StoredSection(profiles[uid]),
                                     guild=lambda _:StoredSection({"enabled":True,"channels":[10]}))
        message = SimpleNamespace(guild=SimpleNamespace(id=42), channel=SimpleNamespace(id=11),
                                  author=SimpleNamespace(id=7,bot=False))
        with patch("pokemon.pokemon.time.monotonic",return_value=7200):
            await cog.record_activity(message)
            await cog.record_activity(message)
            cog.remember_area_trainer(42,7,7140)
            cog.remember_area_trainer(42,8,7140)
            cog.remember_area_trainer(42,9,7140)
            cog.remember_area_trainer(42,8,3599)
            def check_weights(entries):
                self.assertCountEqual(entries, [7,7,8,9])
                entries[:] = [9,7,8,7]
            rng = SimpleNamespace(shuffle=check_weights)
            _, area = await cog.spawn_area(42,rng)
            self.assertEqual((area.low,area.high), (97,100))
            _, area = await cog.spawn_area(42,rng,[5,10])
            self.assertEqual((area.low,area.high), (5,10))
            _, area = await cog.spawn_area(43,random.Random(1))
            self.assertEqual((area.low,area.high), (2,5))

    async def test_completed_member_commands_count_as_activity_without_repeat_farming(self):
        conf={"enabled":True,"spawn_mode":"activity","channels":[10],"active_encounter":None,"threshold_min":8,"threshold_max":15,"threshold":12,"spawn_cooldown":120,"last_spawn_at":None,"activity":0}
        policy={"minimum_threshold":8,"minimum_cooldown":120}
        cog=Pokemon.__new__(Pokemon);cog.activity={};cog.recent_users={};cog.recent_content={}
        cog.config=SimpleNamespace(guild=lambda guild:StoredSection(conf),all=AsyncMock(return_value=policy))
        message=SimpleNamespace(guild=SimpleNamespace(id=42),channel=SimpleNamespace(id=10),author=SimpleNamespace(id=7,bot=False),content="!poke profile")
        await cog.on_command_completion(SimpleNamespace(message=message))
        self.assertEqual(cog.activity[42],1)
        await cog.on_command_completion(SimpleNamespace(message=message))
        self.assertEqual(cog.activity[42],1)
        message.author.bot=True;message.content="A bot response"
        await cog.on_command_completion(SimpleNamespace(message=message))
        self.assertEqual(cog.activity[42],1)

    async def test_bare_pokemon_onboards_new_trainers_then_uses_help(self):
        section=StoredSection({"collection":[],"starter_chosen":False})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda user:section)
        cog.rendered_starter_choice=AsyncMock(side_effect=lambda user,selected=0,setup_hint=None:(Pokemon.starter_embed(user,selected,setup_hint),[]))
        ctx=SimpleNamespace(author=SimpleNamespace(id=42,display_name="Trainer"),clean_prefix="!",send=AsyncMock(),send_help=AsyncMock())
        await Pokemon.pokemon.callback(cog,ctx)
        sent=ctx.send.await_args.kwargs
        self.assertEqual(sent["embed"].title,"Choose Bulbasaur?")
        self.assertNotIn("Type",[field.name for field in sent["embed"].fields])
        self.assertTrue(sent["embed"].image.url.endswith("/1.png"))
        self.assertEqual(sent["embed"].footer.text,"Trainer: Trainer")
        self.assertIsInstance(sent["view"],StarterView)
        self.assertEqual([item.label for item in sent["view"].children],["◀","Choose Bulbasaur","▶"])
        self.assertEqual(sent["view"].cycle(1),4)
        self.assertEqual(sent["view"].choose.label,"Choose Charmander")
        charmander=cog.starter_embed(ctx.author,sent["view"].selected,"!pokemonset")
        self.assertEqual(charmander.title,"Choose Charmander?")
        self.assertTrue(charmander.image.url.endswith("/4.png"))
        ctx.send.reset_mock();section.value={"collection":[{"instance_id":"owned"}],"starter_chosen":True,"menu_style":"retro"}
        cog.rendered_main_menu=AsyncMock(return_value=(discord.Embed(title="Trainer’s Pokemon Menu"),[]))
        await Pokemon.pokemon.callback(cog,ctx)
        returning=ctx.send.await_args.kwargs
        self.assertEqual(returning["embed"].title,"Trainer’s Pokemon Menu")
        self.assertIsInstance(returning["view"],MainMenuView)
        self.assertEqual(len(returning["view"].children),8)
        self.assertIn("Next",[item.label for item in returning["view"].children])
        ctx.send_help.assert_not_awaited()

    async def test_main_menu_is_owner_scoped_and_toggles_style(self):
        conf={"collection":[],"party":[],"menu_style":"retro"};section=StoredSection(conf)
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(user=lambda user:section);cog.rendered_main_menu=AsyncMock(return_value=(discord.Embed(title="Modern menu"),[]))
        view=MainMenuView(cog,42);denied=SimpleNamespace(user=SimpleNamespace(id=7),response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(denied));denied.response.send_message.assert_awaited_once()
        response=SimpleNamespace(edit_message=AsyncMock(),send_message=AsyncMock(),defer=AsyncMock());interaction=SimpleNamespace(user=SimpleNamespace(id=42,display_name="Trainer"),response=response,edit_original_response=AsyncMock())
        await cog.open_menu_section(interaction,"style")
        self.assertEqual(section.value["menu_style"],"modern")
        interaction.edit_original_response.assert_awaited_once();self.assertIsInstance(interaction.edit_original_response.await_args.kwargs["view"],MainMenuView)
        await cog.open_menu_section(interaction,"trade")
        guidance=response.send_message.await_args.args[0]
        self.assertIn("`poke trade`",guidance);self.assertIn("`poke trade @trainer <your collection number> <their collection number>`",guidance)
        self.assertIn("`poke trade collection @trainer`",guidance)

    async def test_party_views_use_owner_avatar_thumbnail(self):
        avatar_url="https://example.com/party-owner.png";user=SimpleNamespace(id=42,display_name="Trainer",display_avatar=SimpleNamespace(url=avatar_url))
        section=StoredSection({"collection":[],"party":[]});renderer=SimpleNamespace(party_card=AsyncMock(return_value=io.BytesIO(b"card")))
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda member:section);cog.renderer=renderer
        response=SimpleNamespace(send_message=AsyncMock());interaction=SimpleNamespace(user=user,response=response)
        await cog.open_menu_section(interaction,"party")
        self.assertEqual(response.send_message.await_args.kwargs["embed"].thumbnail.url,avatar_url)
        ctx=SimpleNamespace(author=user,send=AsyncMock())
        await Pokemon.party.callback(cog,ctx)
        self.assertEqual(ctx.send.await_args.kwargs["embed"].thumbnail.url,avatar_url)

    async def test_starter_picker_is_one_time_and_encounter_scoped(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        conf={"collection":[],"party":[],"starter_chosen":False,"pokedex_seen":[],"pokedex_caught":[]}
        section=StoredSection(conf);encounters=StoredEncounters();encounters.value={"9":{"state":"open"}}
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={}
        cog.config=SimpleNamespace(user=lambda user:section,encounters=encounters)
        cog.rendered_starter=AsyncMock(return_value=(discord.Embed(title="Trainer received Charmander!"),[]))
        cog.rendered_starter_choice=AsyncMock(return_value=(Pokemon.starter_embed(SimpleNamespace(display_name="Trainer")),[]))
        response=SimpleNamespace(defer=AsyncMock(),edit_message=AsyncMock())
        interaction=SimpleNamespace(user=SimpleNamespace(id=42,display_name="Trainer"),response=response,followup=SimpleNamespace(send=AsyncMock()))
        await cog.claim(interaction,9)
        response.defer.assert_awaited_once()
        sent=interaction.followup.send.await_args.kwargs
        self.assertTrue(sent["ephemeral"])
        self.assertIsInstance(sent["view"],StarterView)
        self.assertEqual([item.label for item in sent["view"].children],["◀","Choose Bulbasaur","▶"])
        self.assertEqual(sent["view"].cycle(-1),501)
        await cog.choose_starter(interaction,4,9)
        self.assertTrue(section.value["starter_chosen"])
        self.assertEqual((section.value["collection"][0]["species_id"],section.value["collection"][0]["level"]),(4,1))
        edited=response.edit_message.await_args.kwargs
        self.assertEqual(edited["embed"].title,"Trainer received Charmander!")
        self.assertEqual(edited["attachments"],[])
        self.assertIsNone(edited["view"])
        cog.rendered_starter.assert_awaited_once_with(unittest.mock.ANY,"Trainer",9)
        self.assertIsNone(await cog.grant_starter(interaction.user,7))
        self.assertEqual(len(section.value["collection"]),1)

    async def test_claim_acknowledges_before_battle_rendering(self):
        owned=OwnedPokemon.create("starter",25,7,seed=1)
        conf=json.loads(json.dumps(USER));conf.update({"collection":[owned.raw()],"party":[owned.instance_id],"starter_chosen":True})
        section=StoredSection(conf);encounters=StoredEncounters();encounters.value={"9":{"state":"open","species_id":79,"level":1,"level_locked":True,"gender":"male","shiny":False,"guild_id":1,"channel_id":55,"message_id":99}}
        response=SimpleNamespace(defer=AsyncMock(),send_message=AsyncMock(),edit_message=AsyncMock())
        interaction=SimpleNamespace(user=SimpleNamespace(id=42,display_name="Trainer"),response=response,edit_original_response=AsyncMock())
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={}
        cog.config=SimpleNamespace(user=lambda user:section,encounters=encounters,guild_from_id=lambda guild_id:SimpleNamespace(battle_timeout=StoredValue(900)))
        async def render(current):
            response.defer.assert_awaited_once()
            return discord.Embed(title="Battle"),[]
        cog.rendered_battle=AsyncMock(side_effect=render)
        await cog.claim(interaction,9)
        response.defer.assert_awaited_once();response.edit_message.assert_not_awaited()
        interaction.edit_original_response.assert_awaited_once()
        self.assertNotIn("message_sync_pending",encounters.value["9"]);self.assertEqual(encounters.value["9"]["state"],"battle")

    async def test_overdue_encounter_rejects_claim_before_cleanup(self):
        encounters = StoredEncounters()
        encounters.value = {"9": {"state": "open", "expires_at": "2020-01-01T00:00:00+00:00"}}
        cog = Pokemon.__new__(Pokemon)
        cog.locks, cog.battles = {}, {}
        cog.config = SimpleNamespace(encounters=encounters)
        reply = AsyncMock()
        actor = SimpleNamespace(user=SimpleNamespace(id=42), response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=reply))
        await cog.claim(actor, 9)
        reply.assert_awaited_once_with("This encounter timed out.", ephemeral=True)
        self.assertFalse(cog.battles)
        self.assertTrue(encounter_is_expired(encounters.value["9"], datetime.now(timezone.utc)))

    async def test_two_trainers_claim_same_encounter_once(self):
        encounters = StoredEncounters()
        encounters.value = {"9": {"state": "open", "species_id": 79, "level": 1, "level_locked": True,
                                  "guild_id": 1, "channel_id": 55, "message_id": 99,
                                  "expires_at": (datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()}}
        cog = Pokemon.__new__(Pokemon)
        cog.locks, cog.battles = {}, {}
        profiles, actors = {}, []
        for uid in (41, 42):
            lead = OwnedPokemon.create(str(uid), 25, 7, seed=1)
            profiles[uid] = StoredSection(dict(USER, collection=[lead.raw()], party=[lead.instance_id], pokedex_stats={}))
            actors.append(SimpleNamespace(user=SimpleNamespace(id=uid), response=SimpleNamespace(
                defer=AsyncMock(), send_message=AsyncMock()), edit_original_response=AsyncMock()))
        cog.config = SimpleNamespace(user=lambda actor: profiles[actor.id], encounters=encounters,
                                     guild_from_id=lambda _: SimpleNamespace(battle_timeout=StoredValue(900)))
        cog.rendered_battle = AsyncMock(return_value=(discord.Embed(title="Battle"), []))
        await asyncio.gather(*(cog.claim(actor, 9) for actor in actors))
        winner = encounters.value["9"]["battle"]["user_id"]
        self.assertEqual(cog.battles[9].user_id, winner)
        for actor in actors:
            if actor.user.id == winner:
                actor.edit_original_response.assert_awaited_once()
            else:
                actor.response.send_message.assert_awaited_once()
                self.assertTrue(actor.response.send_message.await_args.kwargs["ephemeral"])
                self.assertIn("updating", actor.response.send_message.await_args.args[0])
                self.assertFalse(profiles[actor.user.id].value["pokedex_stats"])
        cog.rendered_battle.assert_awaited_once()

    async def test_collection_sort_and_party_replacement_hide_instance_ids(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        tentacool=OwnedPokemon.create("catch-22",72,5,seed=2);charmander=OwnedPokemon.create("377af4fb",4,1,seed=1)
        conf={"collection":[tentacool.raw(),charmander.raw()],"party":["377af4fb","catch-22"]};section=StoredSection(conf)
        self.assertEqual([raw["instance_id"] for raw in Pokemon.sorted_collection(conf)],["377af4fb","catch-22"])
        charmander_entry=charmander.raw();charmander_entry["party_slot"]=1;tentacool_entry=tentacool.raw();tentacool_entry["party_slot"]=2
        browser=CollectionBrowserView(SimpleNamespace(),42,1,1,[(1,charmander_entry),(2,tentacool_entry)])
        selector=next(item for item in browser.children if isinstance(item,discord.ui.Select))
        self.assertEqual([option.label for option in selector.options],["1. Charmander · Lv.1 · P1","2. Tentacool · Lv.5 · P2"])
        self.assertNotIn("377af4fb"," ".join(option.label for option in selector.options))
        sort_selector=next(item for item in browser.children if isinstance(item,discord.ui.Select) and item is not selector)
        self.assertEqual([option.label for option in sort_selector.options],["A–Z","Z–A","Highest level","Lowest level"])
        self.assertEqual([raw["instance_id"] for raw in Pokemon.sorted_collection(conf,"level_desc")],["catch-22","377af4fb"])
        self.assertEqual([raw["instance_id"] for raw in Pokemon.sorted_collection(conf,"level_asc")],["377af4fb","catch-22"])
        self.assertEqual([raw["instance_id"] for raw in Pokemon.sorted_collection(conf,"name_desc")],["catch-22","377af4fb"])
        paging_cog=SimpleNamespace(rendered_collection=AsyncMock(return_value=(discord.Embed(title="Collection"),[],2,3,[])))
        paging=CollectionBrowserView(paging_cog,42,1,3,[],"name_asc");paging_response=SimpleNamespace(edit_message=AsyncMock());paging_interaction=SimpleNamespace(user=SimpleNamespace(id=42),response=paging_response)
        await paging.refresh(paging_interaction,2,"level_desc")
        paging_cog.rendered_collection.assert_awaited_once_with(paging_interaction.user,2,sort="level_desc")
        self.assertEqual(paging_response.edit_message.await_args.kwargs["view"].sort,"level_desc")
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda user:section);cog.locks={}
        response=SimpleNamespace(edit_message=AsyncMock());interaction=SimpleNamespace(user=SimpleNamespace(id=42),response=response)
        await cog.place_collection_pokemon(interaction,"catch-22","377af4fb")
        self.assertEqual(section.value["party"],["catch-22","377af4fb"])
        message=response.edit_message.await_args.kwargs["content"]
        self.assertIn("Tentacool",message);self.assertIn("Charmander",message);self.assertNotIn("catch-22",message)
        moving=PartyPlacementView(cog,42,"catch-22",section.value["party"],{"catch-22":tentacool.raw(),"377af4fb":charmander.raw()})
        self.assertEqual([item.label for item in moving.children],["Move to 2: Charmander · Lv.1","Remove from party to release"]);self.assertTrue(moving.children[-1].disabled)
        source_message=SimpleNamespace(edit=AsyncMock());choice_response=SimpleNamespace(edit_message=AsyncMock());choice=SimpleNamespace(user=SimpleNamespace(id=42),message=source_message,response=choice_response)
        await cog.collection_party_choice(choice,"catch-22")
        self.assertEqual(choice_response.edit_message.await_args.kwargs["content"],"Manage **Tentacool · Lv.5**. Choose a party position or release it.")
        self.assertEqual([item.label for item in choice_response.edit_message.await_args.kwargs["view"].children],["Move to 2: Charmander · Lv.1","Remove from party to release","Back to collection"])
        cleanup_response=SimpleNamespace(defer=AsyncMock(),edit_message=AsyncMock());cleanup=SimpleNamespace(user=SimpleNamespace(id=42),response=cleanup_response,edit_original_response=AsyncMock())
        cog.rendered_collection=AsyncMock(return_value=(discord.Embed(title="Updated collection"),[],2,3,[]))
        await cog.place_collection_pokemon(cleanup,"catch-22","377af4fb",source_message,page=2,sort="level_desc")
        cleanup_response.defer.assert_awaited_once();source_message.edit.assert_awaited_once();cleanup.edit_original_response.assert_awaited_once();cleanup_response.edit_message.assert_not_awaited()
        cog.rendered_collection.assert_awaited_once_with(cleanup.user,2,sort="level_desc")
        refreshed=source_message.edit.await_args.kwargs
        self.assertEqual((refreshed["view"].page,refreshed["view"].sort),(2,"level_desc"))
        self.assertIn("Tentacool",refreshed["content"]);self.assertIn("Charmander",refreshed["content"])

    async def test_move_choice_replaces_a_move_and_clears_persisted_prompt(self):
        pokemon=OwnedPokemon.create("full",19,23,seed=4)
        pokemon.moves=("tackle","tail_whip","quick_attack","hyper_fang");pokemon.pending_moves=["focus_energy"]
        section=StoredSection({"collection":[pokemon.raw()]})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda user:section,trades=StoredValue({}));cog.locks={};cog.battles={}
        cog.rendered_progression=AsyncMock(return_value=(discord.Embed(title="Rattata learned Focus Energy!"),[]))
        response=SimpleNamespace(edit_message=AsyncMock(),send_message=AsyncMock())
        interaction=SimpleNamespace(user=SimpleNamespace(id=42),response=response)
        await cog.resolve_move_choice(interaction,"full","focus_energy","tail_whip")
        saved=OwnedPokemon.from_raw(section.value["collection"][0])
        self.assertEqual(saved.moves,("tackle","focus_energy","quick_attack","hyper_fang"))
        self.assertEqual(saved.pending_moves,[])
        self.assertEqual(saved.move_pp["focus_energy"],30)
        response.edit_message.assert_awaited_once()
        self.assertIsNone(response.edit_message.await_args.kwargs["view"])

    async def test_profile_can_show_another_members_selected_card(self):
        section=StoredSection({"trainer_card_style":"gold","collection":[],"party":[],"badges":[],"pokedex_seen":[],"pokedex_caught":[]})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda user:section)
        cog.rendered_trainer_card=AsyncMock(return_value=(discord.Embed(title="Other Trainer"),[]))
        author=SimpleNamespace(id=42,display_name="Trainer");other=SimpleNamespace(id=7,display_name="Other")
        ctx=SimpleNamespace(author=author,send=AsyncMock())
        await Pokemon.profile.callback(cog,ctx,other)
        cog.rendered_trainer_card.assert_awaited_once_with(other,section.value)
        self.assertEqual(ctx.send.await_args.kwargs["embed"].title,"Other Trainer")

    async def test_collection_release_requires_confirmation_and_removes_exact_boxed_pokemon(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        party=OwnedPokemon.create("party",4,5,seed=1);boxed=OwnedPokemon.create("boxed",7,4,seed=2)
        section=StoredSection({"collection":[party.raw(),boxed.raw()],"party":["party"]});trades=StoredValue({})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,trades=trades)
        user=SimpleNamespace(id=42);ctx=SimpleNamespace(author=user,send=AsyncMock())
        await Pokemon.collection_release.callback(cog,ctx,2)
        self.assertIsInstance(ctx.send.await_args.kwargs["view"],ReleasePokemonView)
        response=SimpleNamespace(edit_message=AsyncMock(),send_message=AsyncMock());interaction=SimpleNamespace(user=user,response=response)
        await cog.release_collection_pokemon(interaction,"boxed","Squirtle")
        self.assertEqual([raw["instance_id"] for raw in section.value["collection"]],["party"]);response.edit_message.assert_awaited_once()

    async def test_collection_release_rejects_party_and_trade_reserved_pokemon(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        party=OwnedPokemon.create("party",4,5,seed=1);boxed=OwnedPokemon.create("boxed",7,4,seed=2)
        section=StoredSection({"collection":[party.raw(),boxed.raw()],"party":["party"]});trades=StoredValue({})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,trades=trades)
        ctx=SimpleNamespace(author=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.collection_release.callback(cog,ctx,1);self.assertIn("Remove",ctx.send.await_args.args[0])
        trades.value={"gift":{"state":"offered","offered_ids":["boxed"]}}
        await Pokemon.collection_release.callback(cog,ctx,2);self.assertIn("reserved",ctx.send.await_args.args[0])

    async def test_vip_profile_marks_embed_and_rendered_card(self):
        conf={"trainer_card_style":"retro","collection":[],"party":[],"badges":[],"pokedex_seen":[],"pokedex_caught":[],"balls":0,"items":{}}
        cog=Pokemon.__new__(Pokemon);cog.is_vip=AsyncMock(return_value=True);cog.renderer=SimpleNamespace(trainer_card=AsyncMock(return_value=io.BytesIO(b"card")))
        user=SimpleNamespace(id=42,display_name="VIP Trainer",display_avatar=SimpleNamespace(url=None))
        embed,files=await cog.rendered_trainer_card(user,conf)
        self.assertIn("VIP Trainer Profile",embed.title);self.assertIn("SickGaming VIP",embed.description);self.assertTrue(cog.renderer.trainer_card.await_args.args[1]["vip"]);self.assertEqual(len(files),1)

    async def test_bag_command_uses_trainer_name(self):
        section=StoredSection({"balls":8,"items":{"great_ball":6,"ultra_ball":1,"potion":10,"revive":2}})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda user:section);cog.renderer=SimpleNamespace(bag_card=AsyncMock(return_value=io.BytesIO(b"card")))
        ctx=SimpleNamespace(author=SimpleNamespace(id=42,display_name="SickProdigy"),send=AsyncMock())
        await Pokemon.pokemon_bag.callback(cog,ctx)
        sent=ctx.send.await_args.kwargs;self.assertEqual(sent["embed"].title,"SickProdigy’s Poke Bag");self.assertIsNone(sent["embed"].description);self.assertEqual(len(sent["files"]),1)
        self.assertIsInstance(sent["view"],FieldBagView);self.assertEqual([item.label for item in sent["view"].children],["Potion x10","Revive x2","Take held item"])
        self.assertTrue(all(item.disabled for item in sent["view"].children[2:] if hasattr(item,"item_key")))
        items,trainer=cog.renderer.bag_card.await_args.args;self.assertEqual(trainer,"SickProdigy");self.assertIn(("great_ball","Great Ball",6),items);self.assertNotIn(("moon_stone","Moon Stone",0),items)

    def test_field_medicine_targets_only_eligible_party_pokemon(self):
        healthy=OwnedPokemon.create("healthy",4,5,seed=1);hurt=OwnedPokemon.create("hurt",7,6,seed=2);fainted=OwnedPokemon.create("fainted",25,7,seed=3);boxed=OwnedPokemon.create("boxed",1,8,seed=4)
        hurt.current_hp=1;fainted.current_hp=0;boxed.current_hp=1
        conf={"collection":[healthy.raw(),hurt.raw(),fainted.raw(),boxed.raw()],"party":["healthy","hurt","fainted"]}
        self.assertEqual([item[1] for item in Pokemon.field_medicine_targets(conf,"potion")],["hurt"])
        self.assertEqual([item[1] for item in Pokemon.field_medicine_targets(conf,"revive")],["fainted"])
        view=FieldMedicineView(SimpleNamespace(),42,"potion",Pokemon.field_medicine_targets(conf,"potion"))
        selector=next(item for item in view.children if isinstance(item,discord.ui.Select));self.assertEqual(selector.options[0].label,"2. Squirtle · Lv.6")

    def test_field_stones_target_only_eligible_party_pokemon(self):
        pikachu=OwnedPokemon.create("pikachu",25,10,seed=1);eevee=OwnedPokemon.create("eevee",133,12,seed=2);boxed=OwnedPokemon.create("boxed",25,14,seed=3)
        conf={"collection":[pikachu.raw(),eevee.raw(),boxed.raw()],"party":["pikachu","eevee"],"items":{"thunder_stone":1}}
        targets=Pokemon.field_stone_targets(conf,"thunder_stone");self.assertEqual([(item[0],item[1],item[4]) for item in targets],[(1,"pikachu","Raichu"),(2,"eevee","Jolteon")])
        view=FieldStoneView(SimpleNamespace(),42,"thunder_stone",targets);selector=next(item for item in view.children if isinstance(item,discord.ui.Select))
        self.assertEqual(selector.options[0].label,"1. Pikachu · Lv.10");self.assertEqual(selector.options[0].description,"Evolves into Raichu")

    async def test_owner_reset_requires_confirmation_and_releases_battle(self):
        section=StoredSection({"collection":[{"instance_id":"starter"}],"starter_chosen":True})
        encounters=StoredEncounters();encounters.value={"9":{"guild_id":1,"channel_id":55,"message_id":99,"battle":{"user_id":42,"encounter_id":9}}}
        active=StoredValue(9);message=SimpleNamespace(edit=AsyncMock());channel=SimpleNamespace(fetch_message=AsyncMock(return_value=message))
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={9:SimpleNamespace()};cog.bot=SimpleNamespace(get_channel=lambda channel_id:channel)
        trades=StoredValue({});cog.config=SimpleNamespace(user_from_id=lambda user_id:section,encounters=encounters,trades=trades,guild_from_id=lambda guild_id:SimpleNamespace(active_encounter=active))
        user=SimpleNamespace(id=42,mention="<@42>");ctx=SimpleNamespace(author=SimpleNamespace(id=1),clean_prefix="!",send=AsyncMock())
        await Pokemon.reset_player.callback(cog,ctx,user,"no")
        self.assertTrue(section.value["starter_chosen"]);self.assertIn("9",encounters.value)
        await Pokemon.reset_player.callback(cog,ctx,user,"confirm")
        self.assertEqual(section.value,{});self.assertEqual(encounters.value,{})
        self.assertIsNone(active.value);self.assertNotIn(9,cog.battles)
        message.edit.assert_awaited_once_with(content="This battle ended because the trainer profile was reset.",view=None)
        self.assertIn("choose a new starter",ctx.send.await_args.args[0])

    async def test_ball_inventory_preserves_legacy_poke_ball_storage(self):
        conf={"balls":10,"items":{"great_ball":3,"ultra_ball":1}}
        self.assertEqual([Pokemon.ball_inventory(conf,key) for key in ("poke_ball","great_ball","ultra_ball")],[10,3,1])
        Pokemon.consume_ball(conf,"poke_ball");Pokemon.consume_ball(conf,"great_ball");Pokemon.consume_ball(conf,"ultra_ball")
        self.assertEqual((conf["balls"],conf["items"]["great_ball"],conf["items"]["ultra_ball"]),(9,2,0))

    async def test_mart_defaults_and_aliases_match_payday_scale(self):
        self.assertEqual({key:mart_prices()[key] for key in ("poke_ball","great_ball","ultra_ball","potion","revive")},{"poke_ball":50,"great_ball":150,"ultra_ball":300,"potion":75,"revive":400})
        self.assertTrue(all(mart_prices()[key]==5000 for key in STONE_EVOLUTIONS if key!="moon_stone"));self.assertEqual(mart_prices()["moon_stone"],25000)
        self.assertEqual((mart_item_key("pokeball"),mart_item_key("Poke Ball"),mart_item_key("great-ball"),mart_item_key("thunder"),mart_item_key("missing")),("poke_ball","poke_ball","great_ball","thunder_stone",None));self.assertEqual(mart_purchase("Fire Stone 2"),("fire_stone",2));self.assertEqual(mart_purchase("Moon Stone"),("moon_stone",1))
        conf={"balls":1,"items":{"potion":2}};grant_mart_item(conf,"poke_ball",3);grant_mart_item(conf,"potion",2)
        self.assertEqual((conf["balls"],conf["items"]["potion"]),(4,4))

    async def test_mart_purchase_withdraws_bank_credits_and_grants_items(self):
        section=StoredSection({"badges":["boulder"],"balls":10,"items":{"great_ball":3}});prices=StoredValue({key:value[2] for key,value in MART_ITEMS.items()})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(mart_prices=prices,user=lambda user:section)
        ctx=SimpleNamespace(author=SimpleNamespace(id=7),guild=SimpleNamespace(id=42),send=AsyncMock())
        with patch("pokemon.pokemon.bank.get_currency_name",AsyncMock(return_value="credits")),patch("pokemon.pokemon.bank.can_spend",AsyncMock(return_value=True)),patch("pokemon.pokemon.bank.withdraw_credits",AsyncMock()) as withdraw,patch("pokemon.pokemon.bank.get_balance",AsyncMock(return_value=700)):
            await Pokemon.pokemon_buy.callback(cog,ctx,purchase="great ball 2")
        withdraw.assert_awaited_once_with(ctx.author,300)
        self.assertEqual(section.value["items"]["great_ball"],5)
        self.assertIn("2 Great Balls",ctx.send.await_args.args[0])

    async def test_pay_day_credit_settles_once_and_offsets_mart_payment(self):
        current=battle();current.state="won";current.effects["pay_day"]=75
        conf={"pokedex_caught":[],"pokedex_stats":{},"recorded_battles":[],"items":{},"balls":0}
        cog=Pokemon.__new__(Pokemon);cog.record_battle_result(conf,current);cog.record_battle_result(conf,current)
        self.assertEqual(conf["pay_day_credit"],75)
        section=StoredSection(conf);cog.locks={};cog.config=SimpleNamespace(mart_prices=StoredValue({key:value[2] for key,value in MART_ITEMS.items()}),user=lambda user:section)
        user=SimpleNamespace(id=7);guild=SimpleNamespace(id=42)
        with patch("pokemon.pokemon.bank.get_currency_name",AsyncMock(return_value="credits")),patch("pokemon.pokemon.bank.can_spend",AsyncMock(return_value=True)),patch("pokemon.pokemon.bank.withdraw_credits",AsyncMock()) as withdraw,patch("pokemon.pokemon.bank.get_balance",AsyncMock(return_value=100)):
            success,_=await cog.purchase_mart_item(user,guild,"poke_ball",2)
        self.assertTrue(success);withdraw.assert_awaited_once_with(user,25);self.assertEqual(section.value["pay_day_credit"],0)

    async def test_pay_day_credit_and_inventory_survive_failed_purchase(self):
        original={"balls":10,"items":{},"pay_day_credit":75}
        section=SimpleNamespace(all=AsyncMock(return_value=original),set=AsyncMock(side_effect=RuntimeError("storage failed")))
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(mart_prices=StoredValue({key:value[2] for key,value in MART_ITEMS.items()}),user=lambda user:section)
        user=SimpleNamespace(id=7)
        with patch("pokemon.pokemon.bank.get_currency_name",AsyncMock(return_value="credits")),patch("pokemon.pokemon.bank.can_spend",AsyncMock(return_value=True)),patch("pokemon.pokemon.bank.withdraw_credits",AsyncMock()),patch("pokemon.pokemon.bank.deposit_credits",AsyncMock()) as refund:
            with self.assertLogs("red.sick-cogs.Pokemon",level="ERROR"):
                success,_=await cog.purchase_mart_item(user,SimpleNamespace(id=42),"poke_ball",2)
        self.assertFalse(success);refund.assert_awaited_once_with(user,25);self.assertEqual(original,{"balls":10,"items":{},"pay_day_credit":75})

    async def test_stone_purchase_and_use_preserve_level_and_moves(self):
        pikachu=OwnedPokemon.create("pikachu",25,10,seed=3);before_moves=pikachu.moves;section=StoredSection({"collection":[pikachu.raw()],"party":["pikachu"],"items":{"thunder_stone":1},"pokedex_seen":[25],"pokedex_caught":[25]})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,trades=StoredValue({}));cog.rendered_progression=AsyncMock(return_value=(discord.Embed(title="Pikachu evolved!",description="Evolution complete."),[]))
        ctx=SimpleNamespace(author=SimpleNamespace(id=7),send=AsyncMock())
        await Pokemon.use_stone.callback(cog,ctx,"thunder","1")
        evolved=OwnedPokemon.from_raw(section.value["collection"][0]);self.assertEqual((evolved.species_id,evolved.level,evolved.moves),(26,10,before_moves));self.assertEqual(section.value["items"]["thunder_stone"],0);self.assertIn(26,section.value["pokedex_caught"]);cog.rendered_progression.assert_awaited_once()

    async def test_bag_stone_evolves_selected_party_pokemon_and_shows_result(self):
        pikachu=OwnedPokemon.create("pikachu",25,10,seed=3);section=StoredSection({"collection":[pikachu.raw()],"party":["pikachu"],"items":{"thunder_stone":1},"pokedex_seen":[25],"pokedex_caught":[25]})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,trades=StoredValue({}));cog.rendered_progression=AsyncMock(return_value=(discord.Embed(title="Pikachu evolved!",description="Evolution complete."),[]))
        response=SimpleNamespace(edit_message=AsyncMock(),send_message=AsyncMock());interaction=SimpleNamespace(user=SimpleNamespace(id=7),response=response)
        await cog.use_field_stone_interaction(interaction,"thunder_stone","pikachu")
        evolved=OwnedPokemon.from_raw(section.value["collection"][0]);self.assertEqual(evolved.species_id,26);self.assertEqual(section.value["items"]["thunder_stone"],0)
        sent=response.edit_message.await_args.kwargs;self.assertEqual(sent["embed"].title,"Pikachu evolved!");self.assertIsInstance(sent["view"],FieldEvolutionResultView);response.send_message.assert_not_awaited()

    async def test_mart_refunds_when_inventory_persistence_fails(self):
        section=SimpleNamespace(all=AsyncMock(return_value={"balls":10,"items":{}}),set=AsyncMock(side_effect=RuntimeError("storage failed")));prices=StoredValue({key:value[2] for key,value in MART_ITEMS.items()})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(mart_prices=prices,user=lambda user:section)
        ctx=SimpleNamespace(author=SimpleNamespace(id=7),guild=SimpleNamespace(id=42),send=AsyncMock())
        with patch("pokemon.pokemon.bank.get_currency_name",AsyncMock(return_value="credits")),patch("pokemon.pokemon.bank.can_spend",AsyncMock(return_value=True)),patch("pokemon.pokemon.bank.withdraw_credits",AsyncMock()),patch("pokemon.pokemon.bank.deposit_credits",AsyncMock()) as refund:
            await Pokemon.pokemon_buy.callback(cog,ctx,purchase="poke ball 2")
        refund.assert_awaited_once_with(ctx.author,100)
        ctx.send.assert_awaited_once_with("The purchase failed. Your payment was returned.")

    async def test_bot_owner_can_adjust_mart_price(self):
        prices=StoredValue({key:value[2] for key,value in MART_ITEMS.items()});cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(mart_prices=prices);ctx=SimpleNamespace(send=AsyncMock())
        await Pokemon.mart_price.callback(cog,ctx,"ultraball",450)
        self.assertEqual(prices.value["ultra_ball"],450)
        self.assertIn("Bot-wide Poke Mart price",ctx.send.await_args.args[0]);self.assertIn("from **300** to **450 credits**",ctx.send.await_args.args[0])

    async def test_pokedex_goals_award_once_at_collection_and_victory_milestones(self):
        current=battle();current.state="won"
        conf={"pokedex_caught":[1,2,3,4,5],"pokedex_stats":{"1":{"defeated":4}},"recorded_battles":[],"achievement_rewards":[],"balls":2,"items":{"potion":1}}
        cog=Pokemon.__new__(Pokemon);rewards=cog.record_battle_result(conf,current)
        self.assertEqual((conf["balls"],conf["items"]["potion"]),(11,6))
        self.assertEqual(set(conf["achievement_rewards"]),{"collection:5","victories:5","type:grass:3","type:poison:3"});self.assertEqual(len(rewards),4)
        self.assertEqual(cog.record_battle_result(conf,current),[]);self.assertEqual((conf["balls"],conf["items"]["potion"]),(11,6))

    def test_encounter_and_type_specialist_goals_award_once(self):
        conf={"pokedex_caught":[1,2,3],"pokedex_stats":{"1":{"battled":10}},"achievement_rewards":[],"balls":0,"items":{}}
        rewards=Pokemon.grant_achievement_rewards(conf)
        self.assertEqual(conf["balls"],7)
        self.assertIn("encounters:10",conf["achievement_rewards"])
        self.assertIn("type:grass:3",conf["achievement_rewards"])
        self.assertIn("type:poison:3",conf["achievement_rewards"])
        self.assertEqual(len(rewards),3)
        self.assertEqual(Pokemon.grant_achievement_rewards(conf),[])

    def test_daily_research_rewards_three_bounded_tasks_once(self):
        conf={"pokedex_stats":{},"pokedex_caught":[],"recorded_battles":[],"achievement_rewards":[],"balls":0,"items":{}}
        cog=Pokemon.__new__(Pokemon);rewards=[]
        for encounter_id,state in ((101,"won"),(102,"won"),(103,"caught")):
            current=battle();current.encounter_id=encounter_id;current.state=state
            rewards.extend(cog.record_battle_result(conf,current))
        self.assertEqual(conf["balls"],2)
        self.assertEqual(conf["items"]["potion"],2)
        self.assertEqual(conf["items"]["great_ball"],1)
        self.assertEqual(set(conf["daily_research"]["claimed"]),{"encounters","victories","catches"})
        self.assertEqual(cog.grant_daily_research(conf),[])
        self.assertTrue(all(" — " not in reward for reward in rewards))
        self.assertTrue(all(reward.startswith("Research - ") for reward in rewards))

    def test_daily_research_resets_with_new_utc_day_baseline(self):
        conf={"pokedex_stats":{"1":{"battled":4,"defeated":2,"caught":1}}}
        first=Pokemon.ensure_daily_research(conf,datetime(2026,10,7,tzinfo=timezone.utc))
        self.assertEqual(first["baseline"],{"encounters":4,"victories":2,"catches":1})
        first["claimed"]=["encounters"]
        second=Pokemon.ensure_daily_research(conf,datetime(2026,10,8,tzinfo=timezone.utc))
        self.assertEqual(second["claimed"],[])
        self.assertEqual(second["baseline"],{"encounters":4,"victories":2,"catches":1})

    async def test_achievements_and_research_cards_show_progress(self):
        conf={"pokedex_caught":[1,2,3],"pokedex_stats":{"1":{"battled":2,"defeated":1,"caught":1}},"achievement_rewards":[],"daily_research":{}}
        section=StoredSection(conf);cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(user=lambda user:section)
        ctx=SimpleNamespace(author=SimpleNamespace(id=7,display_name="Trainer"),send=AsyncMock())
        await Pokemon.achievements.callback(cog,ctx)
        achievement=ctx.send.await_args.kwargs["embed"]
        self.assertEqual(achievement.title,"Trainer's Accomplishments")
        self.assertIn("3/5",achievement.fields[0].value)
        ctx.send.reset_mock();await Pokemon.professor_research.callback(cog,ctx)
        research=ctx.send.await_args.kwargs["embed"]
        self.assertEqual(research.title,"Professor Research · Daily Tasks")
        self.assertEqual(len(research.fields),3)

    async def test_battle_potion_consumes_inventory_and_wild_turn(self):
        current=battle();maximum=current.max_hp(current.player);current.player_hp=max(1,maximum-8);current.party_hp[current.player.instance_id]=current.player_hp
        conf={"collection":[current.player.raw()],"party":[current.player.instance_id],"items":{"potion":1,"revive":0}};section=StoredSection(conf)
        cog=Pokemon.__new__(Pokemon);cog.battles={1:current};cog.locks={};cog.config=SimpleNamespace(user=lambda user:section);cog.save_battle=AsyncMock();cog.clear_guild=AsyncMock();cog.mark_encounter_message_synced=AsyncMock();cog.rendered_battle=AsyncMock(return_value=(discord.Embed(),[]))
        interaction=SimpleNamespace(user=SimpleNamespace(id=current.user_id),response=SimpleNamespace(defer=AsyncMock()),edit_original_response=AsyncMock())
        previous_turn=current.turn;await cog.use_battle_item(interaction,1,"potion",0)
        self.assertEqual(section.value["items"]["potion"],0);self.assertEqual(current.turn,previous_turn+1);self.assertIn("Used a Potion",current.last_action)
        cog.save_battle.assert_awaited_once();interaction.response.defer.assert_awaited_once();interaction.edit_original_response.assert_awaited_once()

    async def test_potion_and_revive_consume_inventory_atomically(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        pokemon=OwnedPokemon.create("medicine",7,10,seed=4)
        maximum=Battle.stat(pokemon,"hp");pokemon.current_hp=1
        section=StoredSection({"collection":[pokemon.raw()],"party":["medicine"],"items":{"potion":1,"revive":1}})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section)
        ctx=SimpleNamespace(author=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.use_potion.callback(cog,ctx,"1")
        restored=OwnedPokemon.from_raw(section.value["collection"][0])
        self.assertEqual(restored.current_hp,min(maximum,21))
        self.assertEqual(section.value["items"]["potion"],0)
        restored.current_hp=0;section.value["collection"][0]=restored.raw()
        await Pokemon.use_revive.callback(cog,ctx,"medicine")
        revived=OwnedPokemon.from_raw(section.value["collection"][0])
        self.assertEqual(revived.current_hp,max(1,maximum//2))
        self.assertEqual(section.value["items"]["revive"],0)

    async def test_field_medicine_is_blocked_during_active_battle(self):
        pokemon=OwnedPokemon.create("medicine",7,10,seed=4);pokemon.current_hp=1;section=StoredSection({"collection":[pokemon.raw()],"party":["medicine"],"items":{"potion":1}})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={1:SimpleNamespace(user_id=42,state="active")};cog.config=SimpleNamespace(user=lambda user:section)
        success,message=await cog.apply_field_medicine(SimpleNamespace(id=42),"potion","medicine")
        self.assertFalse(success);self.assertIn("active battle",message);self.assertEqual(section.value["items"]["potion"],1)

    def test_legacy_underleveled_evolution_move_repair_is_targeted(self):
        rapidash=OwnedPokemon.create("rapidash",78,40,seed=4);rapidash.catalog_version="bundled-gen1-rby-v1";rapidash.level=3;rapidash.moves=("stomp","tail_whip","growl","ember");rapidash.move_pp={key:1 for key in rapidash.moves}
        repaired=OwnedPokemon.from_raw(repair_underleveled_evolution_moves(rapidash.raw()))
        self.assertEqual(repaired.moves,("ember",));self.assertEqual(repaired.move_pp,{"ember":1})
        rapidash.moves=("ember","agility");self.assertEqual(repair_underleveled_evolution_moves(rapidash.raw())["moves"],["ember","agility"])

    async def test_schema_twenty_one_adds_biomes_and_prior_migrations(self):
        schema=AsyncMock(return_value=13);schema.set=AsyncMock();timer_minimum=AsyncMock(return_value=60);timer_minimum.set=AsyncMock()
        encounter_minimum=StoredValue(60);encounter_maximum=StoredValue(900);encounter_default=StoredValue(120);prices=StoredValue({**mart_prices(),"moon_stone":5000})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(schema=schema,minimum_timer=timer_minimum,minimum_encounter_timeout=encounter_minimum,maximum_encounter_timeout=encounter_maximum,encounter_timeout=encounter_default,all_guilds=AsyncMock(return_value={}),all_users=AsyncMock(return_value={}),encounters=StoredValue({}),mart_prices=prices)
        await cog._migrate();timer_minimum.set.assert_awaited_once_with(60);self.assertEqual(schema.set.await_args_list[-1].args,(21,));self.assertEqual((encounter_minimum.value,encounter_maximum.value,encounter_default.value),(60,900,120));self.assertEqual(prices.value["moon_stone"],25000)

    async def test_schema_twenty_one_preserves_custom_moon_stone_price(self):
        schema=AsyncMock(return_value=17);schema.set=AsyncMock();prices=StoredValue({**mart_prices(),"moon_stone":42000})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(schema=schema,mart_prices=prices,all_guilds=AsyncMock(return_value={}))
        await cog._migrate();self.assertEqual(prices.value["moon_stone"],42000);self.assertEqual(schema.set.await_args.args,(21,))

    async def test_schema_twenty_one_migrates_existing_guilds_without_retuning(self):
        schema=StoredValue(18);section=StoredSection({"enabled":True,"timer_minutes":47,"encounter_timeout":420,"battle_timeout":780,"max_active_encounters":4})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(schema=schema,all_guilds=AsyncMock(return_value={42:dict(section.value)}),guild_from_id=lambda guild_id:section)
        await cog._migrate()
        self.assertEqual(schema.value,21);self.assertEqual(section.value["notification_mode"],"silent");self.assertEqual(section.value["channel_biomes"],{});self.assertEqual(section.value["spawn_profile"],"custom");self.assertEqual((section.value["timer_minutes"],section.value["encounter_timeout"],section.value["battle_timeout"],section.value["max_active_encounters"]),(47,420,780,4));self.assertIsNone(section.value["notification_role_id"]);self.assertIsNone(section.value["quiet_timezone"])

    async def test_gift_settlement_moves_up_to_three_without_payment(self):
        gifts=[OwnedPokemon.create(f"gift-{index}",species,5,seed=index).raw() for index,species in enumerate((1,4,7),1)];keeper=OwnedPokemon.create("keeper",25,5,seed=9).raw();offerer=StoredSection({"collection":gifts+[keeper],"party":[raw["instance_id"] for raw in gifts]});recipient=StoredSection({"collection":[],"party":[]})
        record={"trade_id":4,"kind":"gift","state":"offered","offerer_id":10,"recipient_id":20,"offered_ids":[raw["instance_id"] for raw in gifts]};trades=StoredValue({"4":record});sections={10:offerer,20:recipient};cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.vip_capacity=AsyncMock(return_value=246);cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:sections[uid])
        settled=await cog.settle_trade(4);self.assertEqual(settled["state"],"completed");self.assertEqual([raw["instance_id"] for raw in offerer.value["collection"]],["keeper"]);self.assertEqual(len(recipient.value["collection"]),3);self.assertEqual(recipient.value["party"],["gift-1"])
        self.assertIsNone(await cog.settle_trade(4));self.assertEqual(len(recipient.value["collection"]),3)

    async def test_gift_triggers_trade_evolution_for_recipient(self):
        kadabra=OwnedPokemon.create("gift-kadabra",64,16,seed=2);keeper=OwnedPokemon.create("keeper",4,5,seed=3);offerer=StoredSection({"collection":[kadabra.raw(),keeper.raw()],"party":["gift-kadabra"]});recipient=StoredSection({"collection":[],"party":[],"pokedex_seen":[],"pokedex_caught":[]})
        record={"trade_id":9,"kind":"gift","state":"offered","offerer_id":10,"recipient_id":20,"offerer_name":"Red","recipient_name":"Blue","offered_ids":["gift-kadabra"],"offered_details":[{"name":"Kadabra","level":16,"gender":"male","shiny":False}]};trades=StoredValue({"9":record});sections={10:offerer,20:recipient};cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.vip_capacity=AsyncMock(return_value=246);cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:sections[uid])
        settled=await cog.settle_trade(9);received=OwnedPokemon.from_raw(recipient.value["collection"][0]);self.assertEqual((received.species_id,received.level,received.moves),(65,16,kadabra.moves));self.assertEqual(settled["evolutions"][0]["to"],65);self.assertIn("Kadabra evolved into Alakazam",Pokemon.trade_embed(settled,True).fields[0].value)

    async def test_gift_acceptance_rechecks_recipient_capacity(self):
        gift=OwnedPokemon.create("gift",1,5,seed=1).raw();held=OwnedPokemon.create("held",4,5,seed=2).raw();offerer=StoredSection({"collection":[gift,held],"party":["gift"]});recipient=StoredSection({"collection":[held],"party":["held"]});record={"trade_id":5,"kind":"gift","state":"offered","offerer_id":10,"recipient_id":20,"offered_ids":["gift"]};trades=StoredValue({"5":record});sections={10:offerer,20:recipient};cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.vip_capacity=AsyncMock(return_value=1);cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:sections[uid])
        with self.assertRaisesRegex(ValueError,"free collection slot"):await cog.settle_trade(5)
        self.assertEqual(trades.value["5"]["state"],"offered");self.assertEqual(len(offerer.value["collection"]),2)

    async def test_trade_settlement_is_idempotent_and_recovers_partial_save(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        offered=OwnedPokemon.create("offered",4,5,seed=1).raw();requested=OwnedPokemon.create("requested",7,6,seed=2).raw();offerer=StoredSection({"collection":[offered],"party":["offered"]});recipient=StoredSection({"collection":[requested],"party":["requested"]})
        record={"trade_id":1,"state":"offered","offerer_id":10,"recipient_id":20,"offered_id":"offered","requested_id":"requested","offerer_name":"Red","recipient_name":"Blue","offered_name":"Charmander","requested_name":"Squirtle","offered_level":5,"requested_level":6}
        trades=StoredValue({"1":record});sections={10:offerer,20:recipient};cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:sections[uid])
        settled=await cog.settle_trade(1);self.assertEqual(settled["state"],"completed")
        self.assertEqual([raw["instance_id"] for raw in offerer.value["collection"]],["requested"]);self.assertEqual(offerer.value["party"],["requested"])
        self.assertEqual([raw["instance_id"] for raw in recipient.value["collection"]],["offered"]);self.assertEqual(recipient.value["party"],["offered"])
        self.assertIsNone(await cog.settle_trade(1));self.assertEqual(len(offerer.value["collection"]),1)
        partial={**record,"trade_id":2,"state":"settling","offered_pokemon":offered,"requested_pokemon":requested};trades.value={"2":partial};offerer.value=Pokemon.trade_collection_after({"collection":[offered],"party":["offered"]},"offered",requested);recipient.value={"collection":[requested],"party":["requested"]}
        recovered=await cog.settle_trade(2,recovering=True);self.assertEqual(recovered["state"],"completed");self.assertEqual([raw["instance_id"] for raw in recipient.value["collection"]],["offered"])

    async def test_trade_and_gift_trigger_kanto_trade_evolution_idempotently(self):
        kadabra=OwnedPokemon.create("kadabra",64,16,seed=1);machoke=OwnedPokemon.create("machoke",67,28,seed=2);kadabra_moves=kadabra.moves;machoke_moves=machoke.moves
        offerer=StoredSection({"collection":[kadabra.raw()],"party":["kadabra"],"pokedex_seen":[],"pokedex_caught":[]});recipient=StoredSection({"collection":[machoke.raw()],"party":["machoke"],"pokedex_seen":[],"pokedex_caught":[]})
        record={"trade_id":8,"state":"offered","offerer_id":10,"recipient_id":20,"offered_id":"kadabra","requested_id":"machoke"};trades=StoredValue({"8":record});sections={10:offerer,20:recipient};cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:sections[uid])
        settled=await cog.settle_trade(8);received_offer=OwnedPokemon.from_raw(recipient.value["collection"][0]);received_request=OwnedPokemon.from_raw(offerer.value["collection"][0])
        self.assertEqual((received_offer.species_id,received_offer.level,received_offer.moves),(65,16,kadabra_moves));self.assertEqual((received_request.species_id,received_request.level,received_request.moves),(68,28,machoke_moves));self.assertEqual(len(settled["evolutions"]),2);self.assertIn(65,recipient.value["pokedex_caught"]);self.assertIn(68,offerer.value["pokedex_caught"]);self.assertIsNone(await cog.settle_trade(8))
        self.assertEqual(TRADE_EVOLUTIONS,{64:65,67:68,75:76,93:94,525:526,533:534})

    async def test_trade_evolution_sends_generated_reveal_card(self):
        evolved=OwnedPokemon.create("kadabra",65,16,seed=2).raw();sections={10:StoredSection({"collection":[]}),20:StoredSection({"collection":[evolved]})};cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user_from_id=lambda uid:sections[uid]);cog.rendered_progression=AsyncMock(return_value=(discord.Embed(title="Kadabra evolved!"),[]))
        interaction=SimpleNamespace(followup=SimpleNamespace(send=AsyncMock()));record={"trade_id":9,"offerer_id":10,"recipient_id":20,"evolutions":[{"instance_id":"kadabra","from":64,"to":65}]}
        await cog.send_trade_evolution_cards(interaction,record);cog.rendered_progression.assert_awaited_once();interaction.followup.send.assert_awaited_once()


    async def test_pokedex_numeric_argument_opens_entry_and_explicit_page_still_pages(self):
        section=StoredSection({"pokedex_seen":[56],"pokedex_caught":[],"pokedex_stats":{"56":{"seen":1}}});cog=Pokemon.__new__(Pokemon)
        cog.config=SimpleNamespace(user=lambda user:section);cog.selected_pokedex_style=AsyncMock(return_value="retro")
        ctx=SimpleNamespace(author=SimpleNamespace(id=10),send=AsyncMock())
        await Pokemon.pokedex.callback(cog,ctx,"056",None)
        self.assertEqual(ctx.send.await_args.kwargs["embed"].footer.text,"Generation 1 · Entry #056")
        await Pokemon.pokedex.callback(cog,ctx,"page",5)
        self.assertIn("Page 5/11",ctx.send.await_args.kwargs["embed"].footer.text)

    async def test_interactive_trade_lobby_requires_both_locks_and_confirmations(self):
        record={"trade_id":3,"state":"lobby","offerer_id":10,"recipient_id":20,"offerer_name":"Red","recipient_name":"Blue","offered_id":"a","requested_id":"b","offered_name":"Charmander","requested_name":"Squirtle","offered_level":5,"requested_level":6}
        trades=StoredValue({"3":record});cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(trades=trades);cog.accept_trade=AsyncMock()
        first=SimpleNamespace(user=SimpleNamespace(id=10),response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock()))
        second=SimpleNamespace(user=SimpleNamespace(id=20),response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock()))
        await cog.toggle_trade_lock(first,3,"offerer");self.assertEqual(trades.value["3"]["state"],"lobby")
        await cog.toggle_trade_lock(second,3,"recipient");self.assertEqual(trades.value["3"]["state"],"review")
        await cog.final_accept_lobby(first,3);self.assertTrue(trades.value["3"]["offerer_confirmed"]);cog.accept_trade.assert_not_awaited()
        await cog.final_accept_lobby(second,3);self.assertEqual(trades.value["3"]["state"],"offered");cog.accept_trade.assert_awaited_once_with(second,3)

    async def test_bare_trade_command_opens_joinable_lobby(self):
        trades=StoredValue({});next_trade=StoredValue(1);message=SimpleNamespace(id=99);author=SimpleNamespace(id=10,display_name="Red",bot=False)
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(trades=trades,next_trade=next_trade)
        ctx=SimpleNamespace(author=author,guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=2),send=AsyncMock(return_value=message))
        await Pokemon.trade.callback(cog,ctx)
        record=trades.value["1"];self.assertEqual(record["state"],"lobby");self.assertIsNone(record["recipient_id"]);self.assertEqual(record["message_id"],99)
        self.assertIsInstance(ctx.send.await_args.kwargs["view"],TradeLobbyView)

    async def test_trade_view_limits_acceptance_to_recipient(self):
        view=TradeView(SimpleNamespace(),7,10,20);outsider=SimpleNamespace(user=SimpleNamespace(id=30),response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(outsider));outsider.response.send_message.assert_awaited_once()
        recipient=SimpleNamespace(user=SimpleNamespace(id=20));self.assertTrue(await view.interaction_check(recipient))

    async def test_trade_command_persists_exact_offer_and_expiry_removes_controls(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        offered=OwnedPokemon.create("offered",4,5,seed=1).raw();requested=OwnedPokemon.create("requested",7,6,seed=2).raw();sections={10:StoredSection({"collection":[offered],"party":["offered"]}),20:StoredSection({"collection":[requested],"party":["requested"]})};trades=StoredValue({});next_trade=StoredValue(1)
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(trades=trades,next_trade=next_trade,user=lambda user:sections[user.id]);message=SimpleNamespace(id=99);author=SimpleNamespace(id=10,display_name="Red",mention="<@10>",bot=False);member=SimpleNamespace(id=20,display_name="Blue",mention="<@20>",bot=False);ctx=SimpleNamespace(author=author,guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=2),send=AsyncMock(return_value=message))
        await Pokemon.trade.callback(cog,ctx,member,1,1);record=trades.value["1"]
        self.assertEqual((record["offered_id"],record["requested_id"],record["message_id"]),("offered","requested",99));self.assertIsInstance(ctx.send.await_args.kwargs["view"],TradeView)
        edited=SimpleNamespace(edit=AsyncMock());channel=SimpleNamespace(fetch_message=AsyncMock(return_value=edited));cog.bot=SimpleNamespace(get_channel=lambda channel_id:channel)
        await cog.expire_trades(datetime.fromisoformat(record["expires_at"])+timedelta(seconds=1));self.assertEqual(trades.value["1"]["state"],"expired");edited.edit.assert_awaited_once_with(content="This Pokemon trade offer expired.",view=None)

    async def test_trade_delivery_failure_releases_reservations(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        offered=OwnedPokemon.create("offered",4,5,seed=1).raw();requested=OwnedPokemon.create("requested",7,6,seed=2).raw();sections={10:StoredSection({"collection":[offered],"party":["offered"]}),20:StoredSection({"collection":[requested],"party":["requested"]})};trades=StoredValue({});cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(trades=trades,next_trade=StoredValue(1),user=lambda user:sections[user.id]);author=SimpleNamespace(id=10,display_name="Red",mention="<@10>",bot=False);member=SimpleNamespace(id=20,display_name="Blue",mention="<@20>",bot=False);ctx=SimpleNamespace(author=author,guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=2),send=AsyncMock(side_effect=RuntimeError("delivery failed")))
        with self.assertRaises(RuntimeError):await Pokemon.trade.callback(cog,ctx,member,1,1)
        self.assertEqual(trades.value["1"]["state"],"delivery_failed");self.assertFalse(Pokemon.trade_reserved(trades.value,"offered"));self.assertFalse(Pokemon.trade_reserved(trades.value,"requested"))

    async def test_trade_collection_browser_is_read_only_and_trainer_scoped(self):
        member=SimpleNamespace(id=20,display_name="Blue");section=StoredSection({"collection":[{"instance_id":"one"}]});cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda user:section);cog.rendered_collection=AsyncMock(return_value=(discord.Embed(title="Collection"),[],1,2,[]));ctx=SimpleNamespace(author=SimpleNamespace(id=10),send=AsyncMock())
        await Pokemon.trade_collection.callback(cog,ctx,member,1);sent=ctx.send.await_args.kwargs;view=sent["view"];self.assertIsInstance(view,TradeCollectionView);self.assertTrue(view.previous.disabled);self.assertFalse(view.next.disabled);cog.rendered_collection.assert_awaited_once_with(member,1,manage=False)
        outsider=SimpleNamespace(user=SimpleNamespace(id=30),response=SimpleNamespace(send_message=AsyncMock()));self.assertFalse(await view.interaction_check(outsider));outsider.response.send_message.assert_awaited_once_with("This trade browser belongs to another trainer.",ephemeral=True)

    async def test_trade_command_cancel_retires_original_controls(self):
        record={"state":"offered","trade_id":1,"offerer_id":10,"recipient_id":20,"channel_id":2,"message_id":99};trades=StoredValue({"1":record});edited=SimpleNamespace(edit=AsyncMock());channel=SimpleNamespace(fetch_message=AsyncMock(return_value=edited))
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(trades=trades);cog.bot=SimpleNamespace(get_channel=lambda channel_id:channel);ctx=SimpleNamespace(author=SimpleNamespace(id=10),send=AsyncMock())
        await Pokemon.trade_cancel.callback(cog,ctx,1);self.assertEqual(trades.value["1"]["state"],"cancelled");edited.edit.assert_awaited_once_with(content="Trade #1 was cancelled.",view=None)

    async def test_player_deletion_cancels_pending_trades(self):
        record={"state":"offered","offerer_id":10,"recipient_id":20,"channel_id":2,"message_id":99};trades=StoredValue({"1":record});section=StoredSection({"collection":[]});encounters=StoredValue({});edited=SimpleNamespace(edit=AsyncMock());channel=SimpleNamespace(fetch_message=AsyncMock(return_value=edited));cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.bot=SimpleNamespace(get_channel=lambda channel_id:channel);cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:section,encounters=encounters)
        await cog.reset_player_data(10);self.assertEqual(trades.value["1"]["state"],"cancelled_deleted_user");self.assertEqual(section.value,{});edited.edit.assert_awaited_once_with(content="This Pokemon trade was cancelled because a trainer's data was deleted.",view=None)

    async def test_player_deletion_terminally_cancels_unrecovered_settlement(self):
        settling={"state":"settling","offerer_id":10,"recipient_id":20,"offered_id":"a","requested_id":"b","offered_pokemon":{"instance_id":"a"},"requested_pokemon":{"instance_id":"b"}};trades=StoredValue({"2":settling});section=StoredSection({"collection":[{"instance_id":"a"}]});encounters=StoredValue({});cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.bot=SimpleNamespace(get_channel=lambda channel_id:None);cog.config=SimpleNamespace(trades=trades,user_from_id=lambda uid:section,encounters=encounters);cog.recover_trades=AsyncMock()
        await cog.reset_player_data(10);self.assertEqual(trades.value["2"]["state"],"cancelled_deleted_user");self.assertEqual(section.value,{});cog.recover_trades.assert_awaited_once()
        await Pokemon.recover_trades(cog);self.assertEqual(section.value,{})

    async def test_configured_center_restores_party_only(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        party=OwnedPokemon.create("party",4,10,seed=3);party.current_hp=0;party.status="burn";party.move_pp={key:0 for key in party.moves}
        boxed=OwnedPokemon.create("boxed",7,10,seed=4);boxed.current_hp=1
        section=StoredSection({"collection":[party.raw(),boxed.raw()],"party":["party"],"items":{},"center_last_at":None})
        center=StoredValue(55);guild_section=StoredSection({**GUILD,"center_channel":55})
        message=SimpleNamespace(edit=AsyncMock());cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(
            user=lambda user:section,
            guild=lambda guild:SimpleNamespace(center_channel=center,all=guild_section.all),
            all=AsyncMock(return_value={"center_cooldown":1800}),
        );cog.rendered_center=AsyncMock(side_effect=lambda user,party,complete=False:(discord.Embed(title="Complete" if complete else "Healing"),[]))
        ctx=SimpleNamespace(author=SimpleNamespace(id=42,display_name="Trainer"),guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=55),send=AsyncMock(return_value=message))
        with patch("pokemon.pokemon.asyncio.sleep",new=AsyncMock()) as sleep:
            await Pokemon.pokemon_center.callback(cog,ctx)
        sleep.assert_awaited_once_with(5);self.assertEqual(cog.rendered_center.await_count,2)
        before=cog.rendered_center.await_args_list[0].args[1][0];after=cog.rendered_center.await_args_list[1].args[1][0]
        self.assertEqual(before.current_hp,0);self.assertEqual(after.current_hp,Battle.stat(after,"hp"))
        self.assertNotIn("view",message.edit.await_args.kwargs)
        healed=OwnedPokemon.from_raw(section.value["collection"][0]);still_boxed=OwnedPokemon.from_raw(section.value["collection"][1])
        self.assertEqual(healed.current_hp,Battle.stat(healed,"hp"))
        self.assertEqual(healed.status,"")
        self.assertTrue(all(value>0 for value in healed.move_pp.values()))
        self.assertEqual(still_boxed.current_hp,1)
        await Pokemon.pokemon_center.callback(cog,ctx)
        self.assertIn("already in perfect health",ctx.send.await_args.args[0])
        damaged=OwnedPokemon.from_raw(section.value["collection"][0]);damaged.current_hp-=1;section.value["collection"][0]=damaged.raw()
        await Pokemon.pokemon_center.callback(cog,ctx)
        self.assertIn("ready again in 30m",ctx.send.await_args.args[0])

    def test_center_needed_for_hp_status_or_pp_but_not_healthy_party(self):
        pokemon=OwnedPokemon.create("health-check",25,5,seed=2);self.assertFalse(pokemon_needs_center(pokemon))
        pokemon.current_hp=pokemon_max_hp(pokemon)-1;self.assertTrue(pokemon_needs_center(pokemon))
        pokemon.current_hp=pokemon_max_hp(pokemon);pokemon.status="poison";self.assertTrue(pokemon_needs_center(pokemon))
        pokemon.status="";move=next(iter(pokemon.move_pp));pokemon.move_pp[move]-=1;self.assertTrue(pokemon_needs_center(pokemon))

    async def test_owner_can_adjust_center_cooldown(self):
        cooldown=StoredValue(1800);cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(center_cooldown=cooldown);ctx=SimpleNamespace(send=AsyncMock())
        await Pokemon.center_cooldown.callback(cog,ctx,45)
        self.assertEqual(cooldown.value,2700)
        self.assertIn("Bot-wide inherited Pokemon Center cooldown",ctx.send.await_args.args[0]);self.assertIn("from **30m** to **45m**",ctx.send.await_args.args[0])

    async def test_finished_battle_persists_hp_and_status(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        player=OwnedPokemon.create("persistent",4,10,seed=4)
        current=Battle(9,42,1,2,3,player,10,5,20,0)
        current.initialize_party([player]);current.player_hp=3;current.player_status="poison";current.state="won"
        section=StoredSection({"collection":[player.raw()],"badges":[]})
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user_from_id=lambda user_id:section)
        await cog.sync_battle_player(current)
        stored=OwnedPokemon.from_raw(section.value["collection"][0])
        self.assertEqual((stored.current_hp,stored.status),(3,"poison"))

    async def test_server_spawn_levels_and_gym_display(self):
        cog = Pokemon.__new__(Pokemon)
        guild = SimpleNamespace(wild_levels=SimpleNamespace(set=AsyncMock()), all=AsyncMock(return_value={"wild_levels":[10,25]}))
        cog.config = SimpleNamespace(guild=lambda _:guild)
        ctx = SimpleNamespace(guild=object(), clean_prefix="-", send=AsyncMock())
        for low, high in (("0",5), ("50",20), ("5",101), ("auto",5), ("10",None)):
            await Pokemon.spawn_levels.callback(cog, ctx, low, high)
        guild.wild_levels.set.assert_not_awaited()
        await Pokemon.spawn_levels.callback(cog, ctx, "10", 25)
        guild.wild_levels.set.assert_awaited_once_with([10,25])
        _, area = await cog.spawn_area(1, random.Random(1), [10,25])
        self.assertEqual((area.low,area.high), (10,25))
        embed, files, view = await cog.gym_status_card(SimpleNamespace(id=42), {"badges":[]}, guild=ctx.guild)
        self.assertIn("Server range Lv. 10–25", embed.fields[-1].value)
        self.assertEqual(view.children, [view.challenge])
        for file in files:
            file.close()
        await Pokemon.spawn_levels.callback(cog, ctx, "auto")
        guild.wild_levels.set.assert_awaited_with(None)

    async def test_gym_status_uses_server_prefix_and_challenge_button(self):
        conf={"badges":[],"collection":[],"party":[]};section=StoredSection(conf);cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user=lambda user:section)
        ctx=SimpleNamespace(author=SimpleNamespace(id=42),clean_prefix="!",send=AsyncMock())
        ctx.guild = None
        await Pokemon.gym.callback(cog,ctx)
        self.assertEqual(len(ctx.send.await_args.kwargs["view"].children), 1)
        sent=ctx.send.await_args.kwargs;self.assertIn("!poke gym challenge",sent["embed"].footer.text);self.assertEqual(sent["view"].challenge.label,"Challenge Brock")
        self.assertEqual(sent["embed"].thumbnail.url,"attachment://gym-leader-boulder.png");self.assertEqual(sent["files"][0].filename,"gym-leader-boulder.png");self.assertEqual(sent["embed"].image.url,"attachment://gym-badges.png");self.assertEqual(sent["files"][1].filename,"gym-badges.png");sent["files"][0].close();sent["files"][1].close()

    async def test_unfinished_next_gym_is_locked_in_ui_and_authoritative_path(self):
        conf={"badges":["boulder","cascade"],"collection":[],"party":[]};section=StoredSection(conf)
        guild_section=SimpleNamespace(all=AsyncMock(return_value={"active_encounter":None,"max_active_encounters":1}))
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={};cog.config=SimpleNamespace(user=lambda user:section,guild=lambda guild:guild_section,all=AsyncMock(return_value={"maximum_concurrency":3}))
        cog.guild_encounters=AsyncMock(return_value={})
        ctx=SimpleNamespace(author=SimpleNamespace(id=42),guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=2),clean_prefix="!",send=AsyncMock())
        with patch("pokemon.pokemon.COMPLETED_GYMS",{"boulder","cascade"}),patch("pokemon.gyms.COMPLETED_GYMS",{"boulder","cascade"}):
            await Pokemon.gym.callback(cog,ctx);self.assertNotIn(ctx.send.await_args.kwargs["view"].challenge, ctx.send.await_args.kwargs["view"].children);self.assertIn("Locked",ctx.send.await_args.kwargs["embed"].fields[1].name)
            ctx.send.reset_mock();await cog.start_gym_challenge(ctx.author,ctx.guild,ctx.channel,ctx.send);self.assertIn("under development",ctx.send.await_args.args[0])

    async def test_enter_johto_refreshes_gym_and_preserves_team(self):
        user = SimpleNamespace(id=42)
        team = [{"instance_id":"lead", "level":60}]
        section = StoredSection({"badges":[g.key for g in KANTO_GYMS], "collection":team, "party":["lead"]})
        cog = Pokemon.__new__(Pokemon)
        cog.config = SimpleNamespace(user=lambda _:section)
        cog.battles, cog.locks = {}, {}
        view = GymChallengeView(cog, user.id, None, section.value)
        enter = next(button for button in view.children if getattr(button, "label", "") == "Enter Johto")
        interaction = SimpleNamespace(user=user, guild=None, channel_id=10, response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock())
        await enter.callback(interaction)
        updated = interaction.edit_original_response.await_args.kwargs
        self.assertEqual(updated["view"].challenge.label, "Challenge Falkner")
        self.assertEqual(section.value["gym_region"], "johto")
        self.assertEqual((section.value["collection"], section.value["party"]), (team, ["lead"]))
        self.assertEqual(selected_area(section.value).high, 62)
        for file in updated["attachments"]:
            file.close()
        for kind, value, expected in (("region","hoenn","johto"), ("area","Summit","johto"), ("region","kanto","kanto")):
            _, error = await cog.update_journey(user, kind, value, expected)
            self.assertTrue(error)
        await cog.update_journey(user, "region", "kanto")
        _, error = await cog.update_journey(user, "area", "Opening Route")
        self.assertTrue(error)
        self.assertEqual(selected_area(section.value).high, 62)

    async def test_gym_challenge_view_is_trainer_scoped(self):
        view=GymChallengeView(SimpleNamespace(),42,"Brock")
        self.assertEqual(view.challenge.label,"Challenge Brock")
        denied=SimpleNamespace(user=SimpleNamespace(id=7),response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(denied));denied.response.send_message.assert_awaited_once_with("This Gym challenge belongs to another trainer.",ephemeral=True)

    async def test_gym_challenge_starts_next_restart_safe_battle(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        player=OwnedPokemon.create("starter",7,14,seed=4)
        conf={"collection":[player.raw()],"party":["starter"],"badges":[]}
        active=StoredValue(None);timeout=StoredValue(1800);next_encounter_value=StoredValue(12)
        cog=Pokemon.__new__(Pokemon)
        cog.battles={};cog.locks={};user_section=StoredSection(conf)
        guild_section=SimpleNamespace(all=AsyncMock(return_value={"active_encounter":None,"max_active_encounters":1}),active_encounter=active,battle_timeout=timeout,spawn_profile=StoredValue("balanced"))
        cog.config=SimpleNamespace(
            user=lambda user:user_section,
            guild=lambda guild:guild_section,
            next_encounter=next_encounter_value,
            all=AsyncMock(return_value={"maximum_concurrency":3}),
        )
        cog.rendered_battle=AsyncMock(return_value=(discord.Embed(title="Gym"),[]))
        cog.put_encounter=AsyncMock()
        message=SimpleNamespace(id=99)
        ctx=SimpleNamespace(
            author=SimpleNamespace(id=42),
            guild=SimpleNamespace(id=1),
            channel=SimpleNamespace(id=2),
            send=AsyncMock(return_value=message),
        )
        await Pokemon.gym_challenge.callback(cog,ctx)
        battle=cog.battles[12]
        self.assertEqual((battle.battle_kind,battle.gym_key,battle.message_id),("gym","boulder",99))
        self.assertEqual((battle.wild_species_id,battle.wild_level,battle.opponent_total,battle.opponent_index),(74,12,2,0))
        self.assertEqual(next_encounter_value.value,13)
        self.assertIsNone(active.value)
        raw=cog.put_encounter.await_args.args[1]
        self.assertEqual((raw["kind"],raw["gym_key"],raw["battle"]["battle_kind"]),("gym","boulder","gym"))
        self.assertEqual([item["species_id"] for item in raw["battle"]["opponent_party"]],[74,95])

    async def test_every_gym_starts_its_complete_restart_safe_team(self):
        for gym in (*KANTO_GYMS,*JOHTO_GYMS):
            region_gyms=REGION_GYMS[gym.region];index=region_gyms.index(gym)
            with self.subTest(leader=gym.leader):
                PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
                player=OwnedPokemon.create("gym-starter",1,22,seed=5)
                conf={"collection":[player.raw()],"party":["gym-starter"],"gym_region":gym.region,"badges":([item.key for item in KANTO_GYMS] if gym.region=="johto" else [])+[item.key for item in region_gyms[:index]]}
                active=StoredValue(None);timeout=StoredValue(1800);next_encounter_value=StoredValue(22)
                cog=Pokemon.__new__(Pokemon);cog.battles={};cog.locks={};user_section=StoredSection(conf)
                guild_section=SimpleNamespace(all=AsyncMock(return_value={"active_encounter":None,"max_active_encounters":1}),active_encounter=active,battle_timeout=timeout,spawn_profile=StoredValue("balanced"))
                cog.config=SimpleNamespace(user=lambda user:user_section,guild=lambda guild:guild_section,next_encounter=next_encounter_value,all=AsyncMock(return_value={"maximum_concurrency":3}))
                cog.rendered_battle=AsyncMock(return_value=(discord.Embed(title=f"{gym.leader} Gym"),[]));cog.put_encounter=AsyncMock()
                message=SimpleNamespace(id=109)
                ctx=SimpleNamespace(author=SimpleNamespace(id=42),guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=2),send=AsyncMock(return_value=message))
                await Pokemon.gym_challenge.callback(cog,ctx)
                battle=cog.battles[22];raw=cog.put_encounter.await_args.args[1]
                self.assertEqual((battle.battle_kind,battle.gym_key,battle.wild_species_id,battle.wild_level,battle.opponent_total),("gym",gym.key,*gym.team[0],len(gym.team)))
                self.assertEqual([(item["species_id"],item["level"]) for item in raw["battle"]["opponent_party"]],list(gym.team))
                self.assertIn(gym.team[0][0],user_section.value["pokedex_seen"]);self.assertEqual(next_encounter_value.value,23)
                self.assertEqual(battle.content_generation,2 if gym.region=="johto" else 1)
                self.assertEqual(battle.catalog_version,"bundled-gen2-gba-modern-v3" if gym.region=="johto" else "bundled-gen1-gba-modern-v2")

    async def test_gym_badge_settlement_is_idempotent(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        player=OwnedPokemon.create("gym-player",7,25,seed=4)
        battle=Battle(9,42,1,2,3,player,120,18,50,1,battle_kind="gym",gym_key="cascade")
        battle.initialize_opponents(((120,18),(121,21)));battle.opponent_index=1;battle.wild_species_id=121;battle.wild_level=21;battle.opponents_defeated=[120,121]
        battle.state="won";battle.result="Victory."
        stored={"collection":[player.raw()],"badges":["boulder"]}
        section=SimpleNamespace(
            all=AsyncMock(side_effect=lambda:dict(stored)),
            set=AsyncMock(side_effect=lambda value:stored.update(value)),
        )
        cog=Pokemon.__new__(Pokemon)
        cog.config=SimpleNamespace(user_from_id=lambda user_id:section)
        await cog.sync_battle_player(battle)
        await cog.sync_battle_player(battle)
        self.assertEqual(stored["badges"],["boulder","cascade"])
        self.assertEqual(battle.result.count("Cascade Badge"),1)
        self.assertEqual(stored["pokedex_seen"],[120,121])
        self.assertEqual((stored["pokedex_stats"]["120"]["battled"],stored["pokedex_stats"]["120"]["defeated"]),(1,1))
        self.assertEqual((stored["pokedex_stats"]["121"]["battled"],stored["pokedex_stats"]["121"]["defeated"]),(1,1))
        stored["badges"]=["boulder"];lost=Battle(10,42,1,2,3,player,120,18,50,1,battle_kind="gym",gym_key="cascade");lost.state="lost";lost.result="Gym challenge lost."
        await cog.sync_battle_player(lost);self.assertEqual(stored["badges"],["boulder"])

    async def test_full_kanto_journey_awards_each_badge_once(self):
        PokemonCatalog(Path(__file__).parents[1] / "gen1.json").load()
        player=OwnedPokemon.create("journey-player",9,70,seed=4)
        stored={"collection":[player.raw()],"party":[player.instance_id],"badges":[]}
        section=SimpleNamespace(all=AsyncMock(side_effect=lambda:dict(stored)),set=AsyncMock(side_effect=lambda value:stored.update(value)))
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(user_from_id=lambda user_id:section)
        for index,gym in enumerate(KANTO_GYMS):
            with self.subTest(leader=gym.leader):
                self.assertEqual(next_gym(stored["badges"]),gym)
                current=Battle(100+index,42,1,2,3,player,*gym.team[0],pokemon_max_hp(player),1,battle_kind="gym",gym_key=gym.key)
                current.initialize_opponents(gym.team)
                for opponent in gym.team:
                    current=Battle.from_raw(current.raw());current.wild_hp=0;current._finish_if_needed()
                await cog.sync_battle_player(current)
                await cog.sync_battle_player(Battle.from_raw(current.raw()))
                self.assertEqual(stored["badges"],[item.key for item in KANTO_GYMS[:index+1]])
                self.assertEqual(current.result.count(gym.badge),1)
                self.assertEqual("Johto Gyms and Mart stock unlocked!" in current.result,index==7)
        self.assertIsNone(next_gym(stored["badges"]))
        self.assertEqual(stored["pokedex_stats"]["109"]["defeated"],2)
        user=SimpleNamespace(display_name="Trainer",display_avatar=SimpleNamespace(url="https://example.com/avatar.png"))
        status=gym_status_embed(user,stored)
        self.assertIn("All eight",status.fields[1].value)
        self.assertIn("complete",trainer_profile_embed(user,stored,246).footer.text)

    async def test_gym_view_allows_medicine_bag_and_rejects_poke_balls(self):
        current=battle();current.battle_kind="gym";current.gym_key="boulder"
        cog=Pokemon.__new__(Pokemon);cog.battles={1:current};cog.locks={}
        view=BattleView(cog,1)
        self.assertEqual([item.label for item in view.children],["Fight","Pokemon","Bag","Run"])
        interaction=SimpleNamespace(user=SimpleNamespace(id=current.user_id),response=SimpleNamespace(defer=AsyncMock()),followup=SimpleNamespace(send=AsyncMock()))
        await cog.throw_ball(interaction,1)
        interaction.followup.send.assert_awaited_once_with("Poke Balls cannot be used in a trainer battle.",ephemeral=True)

    async def test_server_settings_lists_channels_and_spawn_progress(self):
        conf={"enabled":True,"channels":[10,20],"center_channel":30,"max_active_encounters":4,"concurrency_owner_override":False,"threshold_min":8,"threshold_max":15,"threshold":12,"spawn_cooldown":120,"last_spawn_at":None,"generations":[1],"active_encounter":None,"activity":0,"pace":"normal","battle_timeout":1800,"spawn_mode":"activity"}
        policy={"minimum_threshold":8,"minimum_cooldown":120,"maximum_concurrency":2,"allowed_generations":[1],"encounter_timeout":900,"rarity_profile":"friendly","allow_special_species":False}
        cog=Pokemon.__new__(Pokemon);cog.activity={42:5};cog.config=SimpleNamespace(guild=lambda guild:StoredSection(conf),all=AsyncMock(return_value=policy))
        ctx=SimpleNamespace(guild=SimpleNamespace(id=42,get_role=lambda role_id:None),send=AsyncMock())
        await Pokemon.spawn_status.callback(cog,ctx)
        message=ctx.send.await_args.args[0]
        self.assertIn("Pace: **normal**",message)
        self.assertIn("Spawn channels: <#10>, <#20>",message)
        self.assertIn("Activity: **5/12**",message)
        self.assertIn("Concurrency limit: **2** (server selected 4; bot-wide ceiling 2)",message)
        self.assertIn("Active encounters: **0/2**",message)
        self.assertIn("Needs 7 more activity points",message)
        self.assertIn("Rarity: **friendly**",message)
        self.assertIn("Expired unattended cards: **delete**",message)

    async def test_encounter_delivery_is_silent_by_default_and_role_mentions_are_bounded(self):
        cog=Pokemon.__new__(Pokemon);role=SimpleNamespace(id=7,mention="<@&7>");guild=SimpleNamespace(get_role=lambda role_id:role if role_id==7 else None);channel=SimpleNamespace(guild=guild)
        silent=cog.encounter_delivery(channel,{})
        self.assertTrue(silent["silent"]);self.assertIsNone(silent.get("content"))
        alert=cog.encounter_delivery(channel,{"notification_mode":"role","notification_role_id":7})
        self.assertFalse(alert["silent"]);self.assertEqual(alert["content"],"<@&7>");self.assertEqual(alert["allowed_mentions"].roles,[role]);self.assertFalse(alert["allowed_mentions"].everyone)
        missing=cog.encounter_delivery(channel,{"notification_mode":"role","notification_role_id":8})
        self.assertTrue(missing["silent"]);self.assertIsNone(missing.get("content"))
        quiet=cog.encounter_delivery(channel,{"notification_mode":"role","notification_role_id":7,"quiet_timezone":"UTC","quiet_start":22*60,"quiet_end":8*60},datetime(2026,10,7,23,tzinfo=timezone.utc))
        self.assertTrue(quiet["silent"]);self.assertIsNone(quiet.get("content"))

    async def test_notification_commands_persist_mode_and_quiet_hours(self):
        mode=StoredValue("silent");role=StoredValue(None);section=SimpleNamespace(notification_mode=mode,notification_role_id=role)
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section);ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.encounter_notifications.callback(cog,ctx,"role");self.assertEqual(mode.value,"role");self.assertIn("changed from **silent** to **role**",ctx.send.await_args.args[0]);self.assertIn("remain silent",ctx.send.await_args.args[0])
        ctx.send.reset_mock();await Pokemon.encounter_notifications.callback(cog,ctx,"role");self.assertIn("remains **role**",ctx.send.await_args.args[0])
        quiet_section=StoredSection({"quiet_timezone":None,"quiet_start":None,"quiet_end":None});cog.config=SimpleNamespace(guild=lambda guild:quiet_section)
        await Pokemon.encounter_quiet_hours.callback(cog,ctx,"America/New_York","22:00","08:00")
        self.assertEqual((quiet_section.value["quiet_timezone"],quiet_section.value["quiet_start"],quiet_section.value["quiet_end"]),("America/New_York",1320,480))
        await Pokemon.encounter_quiet_hours.callback(cog,ctx,"off");self.assertIsNone(quiet_section.value["quiet_timezone"])

    async def test_channel_command_reports_already_enabled_state(self):
        channels=StoredValue([10]);enabled=StoredValue(True);next_spawn=StoredValue(None);section=SimpleNamespace(channels=channels,enabled=enabled,spawn_mode=StoredValue("timed"),next_spawn_at=next_spawn,timer_minutes=StoredValue(60),all=AsyncMock(return_value={"timer_minutes":60,"timer_owner_override":False}))
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section,all=AsyncMock(return_value={"minimum_timer":60}))
        ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock());channel=SimpleNamespace(id=10,mention="<#10>")
        await Pokemon.set_channel.callback(cog,ctx,channel)
        ctx.send.assert_awaited_once_with("Wild encounters were already enabled in <#10>.")

    async def test_channel_biome_command_is_optional_and_channel_scoped(self):
        channels=StoredValue([10]);biomes=StoredValue({});section=SimpleNamespace(channels=channels,channel_biomes=biomes)
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section)
        ctx=SimpleNamespace(guild=SimpleNamespace(id=42),clean_prefix="!",send=AsyncMock());channel=SimpleNamespace(id=10,mention="<#10>")
        await Pokemon.set_biome.callback(cog,ctx,channel,"forest")
        self.assertEqual(biomes.value,{"10":"forest"});self.assertIn("changed from **mixed** to **forest**",ctx.send.await_args.args[0])
        await Pokemon.set_biome.callback(cog,ctx,channel,"mixed")
        self.assertEqual(biomes.value,{})

    async def test_timed_mode_defaults_to_balanced_and_spawns_in_configured_channel(self):
        self.assertEqual((GUILD["spawn_mode"],GUILD["spawn_profile"],GUILD["timer_minutes"],GUILD["encounter_timeout"],GUILD["battle_timeout"],GUILD["max_active_encounters"]),("timed","balanced",30,900,900,2))
        now=datetime.now(timezone.utc);channel=SimpleNamespace(id=20)
        conf={"enabled":True,"spawn_mode":"timed","channels":[20],"timer_minutes":60,"next_spawn_at":(now-timedelta(minutes=1)).isoformat(),"active_encounter":None}
        next_spawn=StoredValue(conf["next_spawn_at"]);section=SimpleNamespace(next_spawn_at=next_spawn)
        cog=Pokemon.__new__(Pokemon);cog.spawn=AsyncMock();cog.bot=SimpleNamespace(get_channel=lambda channel_id:channel if channel_id==20 else None)
        cog.config=SimpleNamespace(all=AsyncMock(return_value={"maximum_concurrency":3}),all_guilds=AsyncMock(return_value={42:conf}),guild_from_id=lambda guild_id:section)
        await cog.process_timed_spawns(now)
        cog.spawn.assert_awaited_once_with(channel)

    async def test_timed_spawning_uses_free_channels_and_honors_concurrency(self):
        now=datetime.now(timezone.utc);channels={10:SimpleNamespace(id=10),20:SimpleNamespace(id=20)}
        conf={"enabled":True,"spawn_mode":"timed","channels":[10,20],"timer_minutes":5,"next_spawn_at":(now-timedelta(seconds=1)).isoformat(),"max_active_encounters":2}
        store=StoredEncounters();store.value={"1":{"guild_id":42,"channel_id":10,"state":"battle"}}
        section=SimpleNamespace(next_spawn_at=StoredValue(conf["next_spawn_at"]))
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.spawn=AsyncMock();cog.bot=SimpleNamespace(get_channel=lambda channel_id:channels.get(channel_id))
        cog.config=SimpleNamespace(all=AsyncMock(return_value={"maximum_concurrency":3}),all_guilds=AsyncMock(return_value={42:conf}),guild_from_id=lambda guild_id:section,encounters=store)
        await cog.process_timed_spawns(now)
        cog.spawn.assert_awaited_once_with(channels[20])
        cog.spawn.reset_mock();conf["max_active_encounters"]=1
        await cog.process_timed_spawns(now)
        cog.spawn.assert_not_awaited()

    async def test_spawn_profiles_apply_values_and_owner_overrides(self):
        self.assertEqual(SPAWN_PROFILES["active"],{"timer_minutes":10,"encounter_minutes":5,"battle_minutes":15,"concurrency":3})
        self.assertEqual(SPAWN_PROFILES["normal"],{"timer_minutes":30,"encounter_minutes":15,"battle_minutes":15,"concurrency":2})
        self.assertEqual(SPAWN_PROFILES["relaxed"],{"timer_minutes":60,"encounter_minutes":20,"battle_minutes":20,"concurrency":1})
        conf={**GUILD};section=StoredSection(conf);policy={"minimum_timer":15,"maximum_concurrency":5,"minimum_encounter_timeout":60,"maximum_encounter_timeout":900}
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section,all=AsyncMock(return_value=policy));ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.pace.callback(cog,ctx,"normal")
        self.assertEqual((section.value["spawn_profile"],section.value["timer_minutes"],section.value["encounter_timeout"],section.value["battle_timeout"],section.value["max_active_encounters"]),("normal",30,900,900,2))
        self.assertFalse(section.value["timer_owner_override"]);self.assertFalse(section.value["encounter_owner_override"]);self.assertFalse(section.value["concurrency_owner_override"])
        await Pokemon.owner_pace.callback(cog,ctx,"active")
        self.assertEqual((section.value["spawn_profile"],section.value["timer_minutes"],section.value["encounter_timeout"],section.value["battle_timeout"],section.value["max_active_encounters"]),("active",10,300,900,3))
        self.assertTrue(section.value["timer_owner_override"]);self.assertTrue(section.value["encounter_owner_override"]);self.assertTrue(section.value["concurrency_owner_override"])
        await Pokemon.owner_pace.callback(cog,ctx,"relaxed");self.assertEqual(effective_encounter_timeout(section.value,policy),1200)

    async def test_admin_profile_respects_bot_wide_policy_without_partial_write(self):
        conf={**GUILD};section=StoredSection(conf);policy={"minimum_timer":15,"maximum_concurrency":2,"minimum_encounter_timeout":60,"maximum_encounter_timeout":900}
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section,all=AsyncMock(return_value=policy));ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.pace.callback(cog,ctx,"active")
        self.assertEqual((section.value["timer_minutes"],section.value["max_active_encounters"]),(15,2))
        self.assertIn("bot-wide limits applied",ctx.send.await_args.args[0])
        await Pokemon.pace.callback(cog,ctx,"relaxed")
        self.assertEqual(section.value["encounter_timeout"],900)
        self.assertIn("15m",ctx.send.await_args.args[0])

    def test_effective_timer_honors_floor_and_owner_override(self):
        self.assertEqual(effective_timer_minutes({"timer_minutes":10},{"minimum_timer":30}),30)
        self.assertEqual(effective_timer_minutes({"timer_minutes":10,"timer_owner_override":True},{"minimum_timer":30}),10)

    def test_effective_center_cooldown_uses_server_override_or_inherited_default(self):
        self.assertEqual(effective_center_cooldown({"center_cooldown":None},{"center_cooldown":1800}),1800)
        self.assertEqual(effective_center_cooldown({"center_cooldown":900},{"center_cooldown":1800}),900)
        self.assertEqual(effective_center_cooldown({"center_cooldown":1},{"center_cooldown":1800}),60)

    async def test_server_admin_can_override_and_restore_center_cooldown(self):
        cooldown=StoredValue(None);policy={"center_cooldown":1800}
        section=SimpleNamespace(center_cooldown=cooldown,all=AsyncMock(side_effect=lambda:{**GUILD,"center_cooldown":cooldown.value}))
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section,all=AsyncMock(return_value=policy));ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.server_center_cooldown.callback(cog,ctx,"15");self.assertEqual(cooldown.value,900);self.assertIn("15m server override",ctx.send.await_args.args[0])
        ctx.send.reset_mock();await Pokemon.server_center_cooldown.callback(cog,ctx,"inherit");self.assertIsNone(cooldown.value);self.assertIn("inherited bot-wide default of **30m**",ctx.send.await_args.args[0])

    async def test_server_concurrency_respects_owner_ceiling_and_owner_override(self):
        slots=StoredValue(1);override=StoredValue(False);section=SimpleNamespace(max_active_encounters=slots,concurrency_owner_override=override,spawn_profile=StoredValue("balanced"))
        ceiling=StoredValue(2);cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section,maximum_concurrency=ceiling)
        ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.spawn_concurrency.callback(cog,ctx,3)
        ctx.send.assert_awaited_once_with("Use 1–2 active encounters.")
        await Pokemon.spawn_concurrency.callback(cog,ctx,2)
        self.assertEqual((slots.value,override.value,section.spawn_profile.value),(2,False,"custom"))
        ctx.send.reset_mock();await Pokemon.owner_spawn_concurrency.callback(cog,ctx,5)
        self.assertEqual((slots.value,override.value),(5,True))
        self.assertIn("Bot-owner override for this server",ctx.send.await_args.args[0])

    async def test_owner_sets_global_concurrency_ceiling(self):
        ceiling=StoredValue(3);cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(maximum_concurrency=ceiling);ctx=SimpleNamespace(send=AsyncMock())
        await Pokemon.global_concurrency.callback(cog,ctx,2)
        self.assertEqual(ceiling.value,2)
        self.assertIn("Bot-wide server-admin concurrency ceiling",ctx.send.await_args.args[0]);self.assertIn("from **3** to **2**",ctx.send.await_args.args[0])

    async def test_global_status_reports_only_complete_bot_wide_policy(self):
        policy={"encounter_timeout":120,"minimum_encounter_timeout":60,"maximum_encounter_timeout":900,"center_cooldown":1800,"minimum_threshold":8,"minimum_cooldown":120,"maximum_concurrency":3,"minimum_timer":30,"allowed_generations":[1],"rarity_profile":"friendly","allow_special_species":False,"pokedex_default_style":"retro","mart_prices":{"poke_ball":50,"great_ball":150,"ultra_ball":300,"potion":75,"revive":400}}
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(all=AsyncMock(return_value=policy));ctx=SimpleNamespace(send=AsyncMock())
        await Pokemon.global_status.callback(cog,ctx);text=ctx.send.await_args.args[0]
        for expected in ("Pokemon bot-wide policy","Fresh-install defaults: admin timer floor **15m** · wild lifetime **15m** · Center cooldown **30m** · admin concurrency ceiling **5**","server administrators **30–10,080m**","bot-owner override **1–10,080m**","Encounter lifetime: bot-wide default **2m** · server range **1–15m**","Inherited free-Center cooldown: current **30m**","server-admin overrides **1–1,440m**","VIP benefits: guild **not set** · role **not set** · storage **240/480** + **6** party","Activity-mode floors: **8 points**","Concurrency limits: server-admin ceiling **3**","Allowed generations: **1**","Default Pokedex style: **Retro**","Poke Ball: **50**","Revive: **400**"):self.assertIn(expected,text)
        self.assertNotIn("current server",text.casefold());self.assertNotIn("spawn channels",text.casefold());self.assertLessEqual(len(text),2000)

    async def test_sub_hour_timer_uses_owner_command_group(self):
        minimum=StoredValue(60);cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(minimum_timer=minimum);ctx=SimpleNamespace(send=AsyncMock())
        await Pokemon.spawn_timer.callback(cog,ctx,59)
        ctx.send.assert_awaited_once_with("Use 60–10080 minutes.")

        timer=StoredValue(60);next_spawn=StoredValue(None);mode=StoredValue("timed");override=StoredValue(False);section=SimpleNamespace(timer_minutes=timer,next_spawn_at=next_spawn,spawn_mode=mode,timer_owner_override=override,spawn_profile=StoredValue("balanced"),all=AsyncMock(side_effect=lambda:{"timer_minutes":timer.value,"timer_owner_override":override.value}))
        cog.config=SimpleNamespace(guild=lambda guild:section,minimum_timer=minimum,all=AsyncMock(return_value={"minimum_timer":30}))
        owner_ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.minimum_spawn_timer.callback(cog,owner_ctx,30);self.assertEqual(minimum.value,30);owner_ctx.send.reset_mock()
        await Pokemon.spawn_timer.callback(cog,owner_ctx,30);self.assertEqual((timer.value,override.value,section.spawn_profile.value),(30,False,"custom"));owner_ctx.send.reset_mock()
        await Pokemon.owner_spawn_timer.callback(cog,owner_ctx,5)
        self.assertEqual((timer.value,override.value),(5,True));self.assertIsNotNone(next_spawn.value)
        self.assertIn("Bot-owner override for this server",owner_ctx.send.await_args.args[0]);self.assertIn("from **30m** to **5m**",owner_ctx.send.await_args.args[0]);self.assertIn("Other servers and bot-wide timer limits are unchanged",owner_ctx.send.await_args.args[0])

    def test_effective_encounter_timeout_inherits_and_clamps(self):
        policy={"encounter_timeout":600,"minimum_encounter_timeout":60,"maximum_encounter_timeout":900}
        self.assertEqual(effective_encounter_timeout({"encounter_timeout":None},policy),600)
        self.assertEqual(effective_encounter_timeout({"encounter_timeout":120},policy),120)
        self.assertEqual(effective_encounter_timeout({"encounter_timeout":30},policy),60)
        self.assertEqual(effective_encounter_timeout({"encounter_timeout":1200},policy),900)

    async def test_server_encounter_lifetime_can_override_and_inherit(self):
        timeout=StoredValue(None);section=SimpleNamespace(encounter_timeout=timeout,encounter_owner_override=StoredValue(False),spawn_profile=StoredValue("balanced"));policy={"encounter_timeout":600,"minimum_encounter_timeout":60,"maximum_encounter_timeout":900}
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(all=AsyncMock(return_value=policy),guild=lambda guild:section);ctx=SimpleNamespace(guild=SimpleNamespace(id=42),send=AsyncMock())
        await Pokemon.server_encounter_time.callback(cog,ctx,"2");self.assertEqual((timeout.value,section.spawn_profile.value),(120,"custom"))
        await Pokemon.server_encounter_time.callback(cog,ctx,"default");self.assertIsNone(timeout.value);self.assertIn("inherited bot-wide default",ctx.send.await_args.args[0])

    async def test_bot_owner_controls_encounter_default_and_server_range(self):
        timeout=StoredValue(900);minimum=StoredValue(60);maximum=StoredValue(900);policy={"encounter_timeout":900,"minimum_encounter_timeout":60,"maximum_encounter_timeout":900}
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(all=AsyncMock(return_value=policy),encounter_timeout=timeout,minimum_encounter_timeout=minimum,maximum_encounter_timeout=maximum);ctx=SimpleNamespace(send=AsyncMock())
        await Pokemon.encounter_time.callback(cog,ctx,2);self.assertEqual(timeout.value,120);self.assertIn("Bot-wide default",ctx.send.await_args.args[0])
        await Pokemon.encounter_limits.callback(cog,ctx,5,10);self.assertEqual((minimum.value,maximum.value,timeout.value),(300,600,300))

    async def test_forced_shiny_spawn_is_bot_owner_only(self):
        conf={"active_encounter":None,"last_spawn_at":None}
        cog=Pokemon.__new__(Pokemon);cog.spawn=AsyncMock();cog.config=SimpleNamespace(guild=lambda guild:StoredSection(conf),all=AsyncMock(return_value={"maximum_concurrency":3}))
        channel=SimpleNamespace(id=20);ctx=SimpleNamespace(author=SimpleNamespace(id=7),guild=SimpleNamespace(id=42),channel=channel,send=AsyncMock())
        cog.bot=SimpleNamespace(is_owner=AsyncMock(return_value=False))
        await Pokemon.force_spawn.callback(cog,ctx,"shiny")
        ctx.send.assert_awaited_once_with("Only the bot owner can force a shiny encounter.")
        cog.spawn.assert_not_awaited()

        ctx.send.reset_mock();cog.bot.is_owner=AsyncMock(return_value=True)
        await Pokemon.force_spawn.callback(cog,ctx,"shiny")
        cog.spawn.assert_awaited_once_with(channel,force_shiny=True,automatic=False)

    async def test_normal_manual_spawn_does_not_force_shiny(self):
        conf={"active_encounter":None,"last_spawn_at":None}
        channel=SimpleNamespace(id=20);ctx=SimpleNamespace(author=SimpleNamespace(id=7),guild=SimpleNamespace(id=42),channel=channel,send=AsyncMock())
        cog=Pokemon.__new__(Pokemon);cog.spawn=AsyncMock();cog.config=SimpleNamespace(guild=lambda guild:StoredSection(conf),all=AsyncMock(return_value={"maximum_concurrency":3}));cog.bot=SimpleNamespace(is_owner=AsyncMock(return_value=False))
        await Pokemon.force_spawn.callback(cog,ctx)
        cog.spawn.assert_awaited_once_with(channel,force_shiny=False,automatic=False)

    async def test_pokedex_style_preference_follows_default_and_persists_override(self):
        preference=StoredValue("default")
        default=StoredValue("compact")
        cog=Pokemon.__new__(Pokemon)
        cog.config=SimpleNamespace(
            user=lambda user:SimpleNamespace(pokedex_style=preference),
            pokedex_default_style=default,
        )
        user=SimpleNamespace(id=42)
        self.assertEqual(await cog.selected_pokedex_style(user),"compact")
        await cog.set_pokedex_style(user,"retro")
        self.assertEqual(preference.value,"retro")
        self.assertEqual(await cog.selected_pokedex_style(user),"retro")
        with self.assertRaises(ValueError):
            await cog.set_pokedex_style(user,"missing")

    async def test_pokedex_command_handles_empty_progress_without_mutating_it(self):
        conf={"pokedex_seen":[],"pokedex_caught":[]}
        snapshot=dict(conf)
        cog=Pokemon.__new__(Pokemon)
        cog.config=SimpleNamespace(user=lambda user:SimpleNamespace(all=AsyncMock(return_value=conf)))
        cog.selected_pokedex_style=AsyncMock(return_value="retro")
        message=SimpleNamespace(edit=AsyncMock())
        ctx=SimpleNamespace(author=SimpleNamespace(id=42),send=AsyncMock(return_value=message))
        await Pokemon.pokedex.callback(cog,ctx,1)
        self.assertEqual(conf,snapshot)
        kwargs=ctx.send.await_args.kwargs
        self.assertIsInstance(kwargs["view"],PokedexView)
        self.assertIn("POKEDEX",kwargs["embed"].title)

    async def test_pokedex_render_failure_does_not_mutate_progress(self):
        conf={"pokedex_seen":[25],"pokedex_caught":[25]}
        snapshot={key:list(value) for key,value in conf.items()}
        cog=Pokemon.__new__(Pokemon)
        cog.config=SimpleNamespace(user=lambda user:SimpleNamespace(all=AsyncMock(return_value=conf)))
        cog.selected_pokedex_style=AsyncMock(return_value="retro")
        ctx=SimpleNamespace(author=SimpleNamespace(id=42),send=AsyncMock())
        with patch("pokemon.pokemon.render_pokedex",side_effect=RuntimeError("render failed")):
            with self.assertRaises(RuntimeError):
                await Pokemon.pokedex.callback(cog,ctx,1)
        self.assertEqual(conf,snapshot)
        ctx.send.assert_not_awaited()

    async def test_pokedex_view_is_owner_scoped(self):
        cog=SimpleNamespace(set_pokedex_style=AsyncMock())
        view=PokedexView(cog,PokedexSession(42,{25},{25}))
        allowed=SimpleNamespace(user=SimpleNamespace(id=42),response=SimpleNamespace(send_message=AsyncMock()))
        denied=SimpleNamespace(user=SimpleNamespace(id=7),response=SimpleNamespace(send_message=AsyncMock()))
        self.assertTrue(await view.interaction_check(allowed))
        self.assertFalse(await view.interaction_check(denied))
        denied.response.send_message.assert_awaited_once()
        self.assertEqual(len(view.children),7)
        self.assertNotIn("Display style",[getattr(item,"placeholder",None) for item in view.children])

    async def test_expired_card_command_updates_server_policy(self):
        setting=StoredValue("delete");section=SimpleNamespace(expired_card_mode=setting)
        cog=Pokemon.__new__(Pokemon);cog.config=SimpleNamespace(guild=lambda guild:section)
        ctx=SimpleNamespace(guild=SimpleNamespace(id=1),send=AsyncMock())
        await Pokemon.expired_cards.callback(cog,ctx,"keep")
        self.assertEqual(setting.value,"keep")
        self.assertIn("This server",ctx.send.await_args.args[0]);self.assertIn("from **delete** to **keep**",ctx.send.await_args.args[0])

    async def test_expired_unattended_cards_delete_or_keep_dimmed_result(self):
        raw={"guild_id":1,"channel_id":55,"message_id":99,"species_id":25}
        message=SimpleNamespace(delete=AsyncMock(),edit=AsyncMock());channel=SimpleNamespace(fetch_message=AsyncMock(return_value=message))
        section=SimpleNamespace(expired_card_mode=StoredValue("delete"))
        cog=Pokemon.__new__(Pokemon);cog.bot=SimpleNamespace(get_channel=lambda channel_id:channel);cog.config=SimpleNamespace(guild_from_id=lambda guild_id:section)
        cog.rendered_expired_encounter=AsyncMock(return_value=(discord.Embed(title="The wild Pikachu got away!"),[object()]))
        await cog.expire_unclaimed_message(raw)
        message.delete.assert_awaited_once();message.edit.assert_not_awaited()
        message.delete.reset_mock();message.edit.reset_mock()
        await cog.expire_unclaimed_message(raw,"keep")
        message.delete.assert_not_awaited();message.edit.assert_awaited_once()

    async def test_pending_encounter_message_retries_until_discord_edit_succeeds(self):
        raw={"guild_id":1,"channel_id":55,"message_id":99,"state":"open","message_sync_pending":True}
        store=StoredEncounters();store.value={"7":raw};response=SimpleNamespace(status=500,reason="temporary")
        message=SimpleNamespace(edit=AsyncMock(side_effect=discord.HTTPException(response,"temporary")))
        channel=SimpleNamespace(fetch_message=AsyncMock(return_value=message));cog=Pokemon.__new__(Pokemon);cog.locks={}
        cog.bot=SimpleNamespace(get_channel=lambda channel_id:channel);cog.config=SimpleNamespace(encounters=store)
        now=datetime(2026,10,17,tzinfo=timezone.utc)
        await cog.retry_pending_encounter_messages(now);self.assertTrue(store.value["7"]["message_sync_pending"])
        self.assertEqual(store.value["7"]["message_sync_attempts"],1)
        self.assertEqual(datetime.fromisoformat(store.value["7"]["message_sync_retry_at"]),now+timedelta(seconds=60))
        message.edit.side_effect=None
        await cog.retry_pending_encounter_messages(now+timedelta(seconds=30));self.assertEqual(message.edit.await_count,1)
        await cog.retry_pending_encounter_messages(now+timedelta(seconds=61));self.assertNotIn("message_sync_pending",store.value["7"])
        self.assertNotIn("message_sync_retry_at",store.value["7"]);self.assertEqual(message.edit.await_count,2)
        self.assertIsInstance(message.edit.await_args.kwargs["view"],EncounterView)

    async def test_saved_battle_marks_message_for_reconciliation(self):
        current=battle();store=StoredEncounters();store.value={str(current.encounter_id):{"state":"battle"}}
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(encounters=store,guild_from_id=lambda guild_id:SimpleNamespace(battle_timeout=StoredValue(900)))
        await cog.save_battle(current)
        self.assertTrue(store.value[str(current.encounter_id)]["message_sync_pending"])

    async def test_clear_encounter_disables_original_message(self):
        active=StoredValue(7);raw={"guild_id":1,"channel_id":55,"message_id":99,"species_id":25,"state":"open"}
        store=StoredEncounters();store.value={"7":raw};section=SimpleNamespace(active_encounter=active)
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={7:SimpleNamespace()};cog.bot=SimpleNamespace(get_channel=lambda channel_id:None)
        cog.config=SimpleNamespace(guild=lambda guild:section,guild_from_id=lambda guild_id:section,encounters=store);cog.expire_unclaimed_message=AsyncMock()
        ctx=SimpleNamespace(guild=SimpleNamespace(id=1),channel=SimpleNamespace(id=55),send=AsyncMock())
        await Pokemon.clear_encounter.callback(cog,ctx)
        self.assertIsNone(active.value);self.assertEqual(store.value,{});self.assertNotIn(7,cog.battles)
        cog.expire_unclaimed_message.assert_awaited_once_with(raw)

    async def test_encounter_writes_are_serialized_without_lost_updates(self):
        cog = Pokemon.__new__(Pokemon)
        cog.locks = {}
        store = StoredEncounters()
        cog.config = SimpleNamespace(encounters=store)
        await asyncio.gather(
            cog.put_encounter(1, {"state": "open"}),
            cog.put_encounter(2, {"state": "open"}),
        )
        self.assertEqual(set(store.value), {"1", "2"})

    async def test_battle_view_has_scoped_ids_and_owner_guard(self):
        current = battle()
        cog = SimpleNamespace(battles={1: current}, move_label=lambda key: key)
        view = BattleView(cog, 1)
        ids = {item.custom_id for item in view.children}
        self.assertEqual(len(ids), len(view.children))
        self.assertTrue(all(item.custom_id.startswith("pokemon:1:") for item in view.children))
        self.assertEqual([item.label for item in view.children],["Fight","Pokemon","Bag","Run"])
        second=OwnedPokemon.create("backup",7,5,seed=2);current.initialize_party([current.player,second]);current.player_hp=0;current.party_hp[current.player.instance_id]=0
        forced=BattleView(cog,1);controls={item.label:item for item in forced.children}
        self.assertTrue(controls["Fight"].disabled);self.assertFalse(controls["Pokemon"].disabled)
        fight=FightView(cog,1);party=PartyView(cog,1);bag=BagView(cog,1,{"balls":10,"great_ball":3,"ultra_ball":0,"potion":5,"revive":2})
        self.assertTrue(any("PP" in item.label for item in fight.children))
        self.assertTrue(any(item.label=="Back" for item in fight.children))
        self.assertTrue(any(item.label=="Back" for item in party.children))
        self.assertTrue(all(f"Lv. {pokemon.level}" in item.label for pokemon,item in zip(current.party,[child for child in party.children if child.label!="Back"])))
        self.assertEqual([item.label for item in bag.children],["Poke Ball x10","Great Ball x3","Ultra Ball x0","Potion x5","Revive x2","Back"])
        self.assertTrue(next(item for item in bag.children if item.label=="Ultra Ball x0").disabled)
        allowed = SimpleNamespace(
            user=SimpleNamespace(id=current.user_id),
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        denied = SimpleNamespace(
            user=SimpleNamespace(id=999),
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        self.assertTrue(await view.interaction_check(allowed))
        self.assertFalse(await view.interaction_check(denied))
        denied.response.send_message.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
