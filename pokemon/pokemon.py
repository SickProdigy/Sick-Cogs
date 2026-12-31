import io
import copy
import asyncio
import logging
import random
import time
import unicodedata
from functools import wraps
from datetime import datetime,timedelta,timezone
from pathlib import Path
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
import discord
from discord.ext import tasks
from redbot.core import Config,bank,commands
from redbot.core.utils.views import SetApiView
from redbot.core.data_manager import cog_data_path
from .themes import BATTLE_STYLES, battle_style
from .archive_sprites import ArchiveSprites
from .news import SHINY_DEFAULTS, SHINY_MULTIPLIERS, describe_odds, event_odds, PokemonNews,weekend_status,shiny_status,event_description,initial_state
from .catalog import CatalogError,PokemonCatalog
from .catalog_versions import CATALOG_VERSIONS
from .navigation import MENU_PAGES,MART_DEPARTMENTS,MART_REGION,menu_page,mart_catalog,mart_department,mart_page
from .regions import REGION_LABELS,REGIONS,region_generations,generation_selection_label
from .data import ENCOUNTER_LOCATIONS,SPECIES_HABITATS,EVOLUTIONS,MOVE_EVOLUTIONS,MOVES,MOVE_ACQUISITION,REGIONAL_CONTENT,SPECIES,legacy_moves_for_level,direct_moves_for_level,experience_to_next,generation_for,move_source_species,moves_for_level,sprite
from .models import Battle,BattleError,OwnedPokemon,pokemon_max_hp
from .daycare import MAX_EGGS,daycare_state,breeding_pair,advance_daycare
from .evolution import HELD_ITEMS,HELD_TRADE_EVOLUTIONS,PAIRED_TRADES,TRADE_EVOLUTIONS,STONE_EVOLUTIONS,stone_target,evolution_hint,level_evolution
from .gyms import COMPLETED_GYMS,GYMS,REGION_GYMS,party_level_range,scaled_wild_level,selected_area,story_badges,story_region,campaign_unlocked,campaign_lock_message,earned_badges,gym_portrait_key,gym_region,gym_leader_image,gym_leader_path,gym_status_embed,next_gym,trainer_profile_embed
from .pokedex import POKEDEX_STYLES,PokedexSession,PokedexView,render_pokedex,resolve_style
from .league import TRAINERS,TRAINER_LOADOUTS,LEAGUE_ROUTES,LEAGUE_TRAINERS,league_state,league_unlocked,clear_league_run,settle_league
from .renderer import BattleRenderer,ENCOUNTER_BACKDROPS,RenderError
from .views import STARTERS,LeagueChallengeView,HeldItemView,BagView,BattleView,CollectionBrowserView,CollectionReturnView,EncounterView,FieldBagView,FieldMedicineView,FieldStoneView,FieldEvolutionResultView,FightView,MedicineView,MoveLearnView,PartyPlacementView,PartyView,StarterView,MainMenuView,TradeView,TradeLobbyView,TradeSelectionView,GymChallengeView,TradeCollectionView,ReleasePokemonView,MartView,CommandDirectoryView

log=logging.getLogger("red.sick-cogs.Pokemon")
BATTLE_RENDER_GRACE=0.5
BATTLE_RENDER_LIMIT=5.0
TRAINER_AVATAR_TIMEOUT=1.0
CONFIG_IDENTIFIER=813604927242
GUILD={"spawn_stats":{},"wild_levels":None,"announcement_channel_id":None,"announcement_state":{},"enabled":False,"channels":[],"activity":0,"threshold":12,"threshold_min":8,"threshold_max":15,"active_encounter":None,"encounter_timeout":900,"encounter_owner_override":False,"battle_timeout":900,"spawn_cooldown":120,"last_spawn_at":None,"generations":[1],"pace":"normal","center_channel":None,"center_cooldown":None,"spawn_mode":"timed","spawn_profile":"balanced","timer_minutes":30,"next_spawn_at":None,"expired_card_mode":"delete","max_active_encounters":2,"concurrency_owner_override":False,"timer_owner_override":False,"notification_mode":"silent","notification_role_id":None,"quiet_timezone":None,"quiet_start":None,"quiet_end":None,"channel_biomes":{}}
USER={"battle_style":"gba","collection":[],"party":[],"balls":10,"starter_chosen":False,"starter_species":None,"transactions":{},"pokedex_seen":[],"pokedex_caught":[],"pokedex_style":"default","trainer_card_style":"retro","gym_region":"kanto","league":{},"badges":[],"items":{"potion":5,"revive":2,"great_ball":3,"ultra_ball":1},"center_last_at":None,"pay_day_credit":0,"daycare":{"parents":[],"eggs":[],"progress":0,"sequence":0},"pokedex_stats":{},"recorded_battles":[],"achievement_rewards":[],"daily_research":{},"menu_style":"retro","vip_reward_month":None}
HM_MOVES={"cut","fly","surf","strength","flash","rock_smash","waterfall","dive"}
MACHINE_MOVES=sorted({key for entry in MOVE_ACQUISITION.values() for key in entry["machine"]})
TUTOR_MOVES=sorted({key for entry in MOVE_ACQUISITION.values() for key in entry["tutor"]})
MART_ITEMS={
    "poke_ball":("Poke Ball","balls",50),
    "great_ball":("Great Ball","great_ball",150),
    "ultra_ball":("Ultra Ball","ultra_ball",300),
    "potion":("Potion","potion",75),
    "revive":("Revive","revive",400),
    "fire_stone":("Fire Stone","fire_stone",5000),
    "water_stone":("Water Stone","water_stone",5000),
    "thunder_stone":("Thunder Stone","thunder_stone",5000),
    "leaf_stone":("Leaf Stone","leaf_stone",5000),
    "moon_stone":("Moon Stone","moon_stone",25000),
    "sun_stone":("Sun Stone","sun_stone",5000),
    **{key:(key.replace("_"," ").title(),key,5000) for key in ("dawn_stone","dusk_stone","shiny_stone")},
    **{key:(label,key,100 if key.endswith("_berry") else 5000) for key,label in HELD_ITEMS.items()},
    **{("hm_" if key in HM_MOVES else "tm_")+key:(("HM " if key in HM_MOVES else "TM ")+MOVES[key].name,("hm_" if key in HM_MOVES else "tm_")+key,5000 if key in HM_MOVES else 1000) for key in MACHINE_MOVES},
    **{"tutor_"+key:("Tutor "+MOVES[key].name,"tutor_"+key,1000) for key in TUTOR_MOVES},
    "heart_scale":("Heart Scale","heart_scale",1000),
}
MART_ALIASES={"pokeball":"poke_ball","poke":"poke_ball","greatball":"great_ball","great":"great_ball","ultraball":"ultra_ball","ultra":"ultra_ball","firestone":"fire_stone","waterstone":"water_stone","thunderstone":"thunder_stone","leafstone":"leaf_stone","moonstone":"moon_stone","fire":"fire_stone","water":"water_stone","thunder":"thunder_stone","leaf":"leaf_stone","moon":"moon_stone","sun":"sun_stone","sunstone":"sun_stone","metalcoat":"metal_coat","kingsrock":"kings_rock","king's_rock":"kings_rock","dragonscale":"dragon_scale","up_grade":"upgrade"}
BAG_PAGE_SIZE=6

def bag_entries(conf,page=0):
    """Share owned-only pages between the Bag image and its controls."""
    stored=conf.get("items",{})
    entries=[(key,label,max(0,int(conf.get("balls",0) if key=="poke_ball" else stored.get(key,0)))) for key,(label,_,_) in MART_ITEMS.items()]
    entries=[entry for entry in entries if entry[2]>0]
    pages=max(1,(len(entries)+BAG_PAGE_SIZE-1)//BAG_PAGE_SIZE);page=max(0,min(pages-1,page))
    return entries[page*BAG_PAGE_SIZE:(page+1)*BAG_PAGE_SIZE],page,pages

GLOBAL={**{f"shiny_{event}_multiplier": value for event, value in SHINY_DEFAULTS.items()},"archive_provider":{"origin":"","enabled":False},"shiny_holiday_enabled":False,"shiny_weekend_enabled":False,"pokemon_news_sequence":0,"pokemon_news_queue":[],"schema":21,"next_encounter":1,"encounters":{},"pokedex_default_style":"retro","encounter_timeout":900,"minimum_encounter_timeout":60,"maximum_encounter_timeout":900,"allowed_generations":[1,2,3,4,5],"minimum_threshold":8,"minimum_cooldown":120,"rarity_profile":"friendly","allow_special_species":False,"mart_prices":{key:value[2] for key,value in MART_ITEMS.items()},"center_cooldown":1800,"maximum_concurrency":5,"minimum_timer":15,"next_trade":1,"trades":{},"vip_guild_id":None,"vip_role_id":None,"vip_monthly_pack":{"balls":20,"great_ball":5,"ultra_ball":2,"potion":10,"revive":3}}
BOX_SIZE=30
MAX_BOXES=8
PARTY_SIZE=6
STORAGE_CAPACITY=BOX_SIZE*MAX_BOXES
VIP_STORAGE_CAPACITY=STORAGE_CAPACITY*2
MAX_COLLECTION=STORAGE_CAPACITY+PARTY_SIZE
VIP_MAX_COLLECTION=VIP_STORAGE_CAPACITY+PARTY_SIZE
VIP_CACHE_SECONDS=300
CENTER_TREATMENT_SECONDS=5
TRADE_TIMEOUT_SECONDS=900
SERVER_TIMER_MINUTES=(1,10080)
DEFAULT_SERVER_TIMER_MINUTES=30
OWNER_TIMER_MINUTES=(1,10080)
SPAWN_PROFILES={
    "active":{"timer_minutes":10,"encounter_minutes":5,"battle_minutes":15,"concurrency":3},
    "normal":{"timer_minutes":30,"encounter_minutes":15,"battle_minutes":15,"concurrency":2},
    "relaxed":{"timer_minutes":60,"encounter_minutes":20,"battle_minutes":20,"concurrency":1},
}
COLLECTION_PAGE_SIZE=9
RECENT_TRAINER_SECONDS=3600
PACE={"active":(5,9,60),"normal":(8,15,120),"relaxed":(18,30,300)}
SPECIAL_SPECIES={144,145,146,150,151,243,244,245,249,250,251}
COLLECTION_REWARDS={5:{"balls":5},10:{"great_ball":5},25:{"ultra_ball":3},50:{"balls":10,"great_ball":5,"ultra_ball":5},100:{"balls":20,"great_ball":10,"ultra_ball":10}}
VICTORY_REWARDS={5:{"potion":5},10:{"revive":3},25:{"potion":10,"revive":5},50:{"potion":15,"revive":8},100:{"potion":25,"revive":12}}
ENCOUNTER_REWARDS={10:{"balls":3},25:{"balls":5},50:{"great_ball":3},100:{"great_ball":5},250:{"ultra_ball":3},500:{"ultra_ball":5}}
TYPE_REWARDS={3:{"balls":2},5:{"great_ball":1},10:{"ultra_ball":1}}
DAILY_RESEARCH_TASKS=(
    ("encounters",3,{"balls":2},"Complete 3 encounters"),
    ("victories",2,{"potion":2},"Defeat 2 Pokemon"),
    ("catches",1,{"great_ball":1},"Catch 1 Pokemon"),
)
RARITY_PROFILES={
    "friendly":{"common":100,"uncommon":65,"rare":35,"very_rare":15},
    "standard":{"common":100,"uncommon":45,"rare":18,"very_rare":5},
    "challenging":{"common":100,"uncommon":30,"rare":8,"very_rare":1},
}
BIOMES={
    "mixed":{},
    "forest":{"grass":6,"bug":6,"poison":3,"normal":2,"fairy":2},
    "cave":{"rock":6,"ground":6,"poison":3,"ghost":3,"dark":3,"flying":2},
    "shoreline":{"water":7,"ice":4,"flying":3,"electric":2},
    "mountain":{"rock":6,"ground":5,"flying":4,"ice":3,"dragon":2},
    "grassland":{"normal":5,"grass":5,"flying":4,"ground":3,"fire":2},
    "urban":{"normal":5,"electric":5,"poison":4,"steel":4,"fighting":3,"psychic":2},
}

def pace_for_settings(minimum,maximum,cooldown):
    for name,values in PACE.items():
        if values==(minimum,maximum,cooldown):return name
    return "custom"

def selected_pace(conf):
    """Keep each mode's saved tuning without rewriting existing configuration."""
    name=conf.get("pace","normal") if conf.get("spawn_mode","timed")=="activity" else conf.get("spawn_profile","normal")
    return "normal" if name=="balanced" else name

def activity_weight(active_users):
    return 1+min(2,max(0,active_users-1))

def record_spawn(stats, status, shiny, timestamp):
    """Keep lifetime buckets and only the latest window of each event type."""
    stats.setdefault("since", timestamp)
    kind = "holiday" if status.get("holiday") else "weekend" if status["active"] else "normal"
    counts = stats.setdefault(kind, {})
    counts["total"] = counts.get("total", 0) + 1
    counts["shiny"] = counts.get("shiny", 0) + int(shiny)
    if status["active"]:
        start = int(status["start"].timestamp())
        if start > counts.get("start", 0):
            counts.update(start=start, event_total=0, event_shiny=0)
        if start == counts["start"]:
            counts["event_total"] += 1
            counts["event_shiny"] += int(shiny)


def spawn_summary(stats, status):
    def row(label, total, shiny):
        rate = f" ({shiny / total:.2%})" if total else ""
        return f"**{label}** · {total:,} wild · {shiny:,} shiny{rate}"

    kinds = ("normal", "weekend", "holiday")
    total = sum(stats.get(k, {}).get("total", 0) for k in kinds)
    shiny = sum(stats.get(k, {}).get("shiny", 0) for k in kinds)
    lines = [row("Server total", total, shiny)]
    if status["active"]:
        kind = "holiday" if status.get("holiday") else "weekend"
        current = stats.get(kind, {})
        if current.get("start") != int(status["start"].timestamp()):
            current = {}
        lines.append(row(f"This {kind}", current.get("event_total", 0), current.get("event_shiny", 0)))
    for kind in kinds:
        counts = stats.get(kind, {})
        lines.append(row(kind.title(), counts.get("total", 0), counts.get("shiny", 0)))
    if total:
        lines.append(f"Automatic spawns since <t:{stats['since']}:f>. Manual spawns excluded.")
    else:
        lines.append("Tracking starts with the first automatic spawn. Manual spawns are excluded.")
    return "\n".join(lines)


def encounter_shiny(rng,odds=4096):
    return rng.randrange(odds)==0


def encounter_needs_level_migration(raw):
    return not raw.get("level_locked") or int(raw.get("level", 0)) < 1

def encounter_state(raw):
    # Older saves used the battle engine's active label at the encounter level.
    state=raw.get("state")
    return "battle" if state=="active" and raw.get("battle",{}).get("state")=="active" else state

def active_guild_encounters(encounters,guild_id):
    return {int(key):raw for key,raw in encounters.items() if int(raw.get("guild_id",0))==int(guild_id) and encounter_state(raw) in {"open","battle"}}

def effective_concurrency(conf,policy):
    selected=max(1,min(5,int(conf.get("max_active_encounters",1))))
    if conf.get("concurrency_owner_override"):return selected
    return min(selected,max(1,min(5,int(policy.get("maximum_concurrency",5)))))

def effective_encounter_timeout(conf,policy):
    selected=conf.get("encounter_timeout")
    if conf.get("encounter_owner_override") and selected is not None:return max(60,min(1200,int(selected)))
    minimum=max(60,min(900,int(policy.get("minimum_encounter_timeout",60))))
    maximum=max(minimum,min(900,int(policy.get("maximum_encounter_timeout",900))))
    if selected is None:selected=policy.get("encounter_timeout",900)
    return max(minimum,min(maximum,int(selected)))

def effective_timer_minutes(conf,policy):
    requested=max(SERVER_TIMER_MINUTES[0],min(SERVER_TIMER_MINUTES[1],int(conf.get("timer_minutes",DEFAULT_SERVER_TIMER_MINUTES))))
    if conf.get("timer_owner_override",False):return requested
    floor=max(SERVER_TIMER_MINUTES[0],min(SERVER_TIMER_MINUTES[1],int(policy.get("minimum_timer",GLOBAL["minimum_timer"]))))
    return max(requested,floor)

def effective_center_cooldown(conf,policy):
    selected=conf.get("center_cooldown")
    if selected is None:selected=policy.get("center_cooldown",GLOBAL["center_cooldown"])
    return max(60,min(86400,int(selected)))

def jittered_spawn_due(now,minutes,rng=None):
    rng=rng or random.SystemRandom()
    seconds=max(60,int(minutes)*60)
    return now+timedelta(seconds=max(60,round(seconds*rng.uniform(.8,1.2))))

def parse_quiet_clock(value):
    parts=str(value).split(":")
    if len(parts)!=2 or not all(part.isdigit() for part in parts):raise ValueError("Use 24-hour HH:MM times.")
    hour,minute=map(int,parts)
    if not 0<=hour<=23 or not 0<=minute<=59:raise ValueError("Use 24-hour HH:MM times.")
    return hour*60+minute

def format_quiet_clock(minutes):
    minutes=int(minutes)%1440
    return f"{minutes//60:02d}:{minutes%60:02d}"

def quiet_hours_active(conf,now=None):
    zone_name=conf.get("quiet_timezone");start=conf.get("quiet_start");end=conf.get("quiet_end")
    if not zone_name or start is None or end is None:return False
    try:local=(now or datetime.now(timezone.utc)).astimezone(ZoneInfo(str(zone_name)))
    except (ZoneInfoNotFoundError,ValueError,TypeError):return False
    current=local.hour*60+local.minute;start=int(start);end=int(end)
    return start<=current<end if start<end else current>=start or current<end

def encounter_gender(species,rng):
    if species.gender_rate<0:return "genderless"
    return "female" if rng.randrange(8)<species.gender_rate else "male"

def rarity_tier(species):
    if species.catch_rate>=190:return "common"
    if species.catch_rate>=90:return "uncommon"
    if species.catch_rate>=45:return "rare"
    return "very_rare"

def first_pokedex_registration(conf,species_id):
    return int(species_id) not in {int(value) for value in conf.get("pokedex_caught",[]) if str(value).isdigit()}

def store_caught_pokemon(conf,pokemon,capacity):
    if any(raw.get("instance_id")==pokemon.instance_id for raw in conf.get("collection",[])):return True
    if len(conf.get("collection",[]))>=capacity:return False
    conf.setdefault("collection",[]).append(pokemon.raw());return True

def mart_item_key(value):
    key="".join(character for character in unicodedata.normalize("NFKD",str(value).casefold()) if not unicodedata.combining(character)).replace("-","_").replace(" ","_")
    if key+"_stone" in STONE_EVOLUTIONS:return key+"_stone"
    return MART_ALIASES.get(key,key) if MART_ALIASES.get(key,key) in MART_ITEMS else None

def mart_purchase(value):
    parts=str(value).strip().split();quantity=1
    if len(parts)>1 and parts[-1].isdigit():quantity=int(parts.pop())
    return mart_item_key(" ".join(parts)),quantity

def mart_prices(configured=None):
    configured=configured or {}
    return {key:max(1,int(configured.get(key,details[2]))) for key,details in MART_ITEMS.items()}

def grant_mart_item(conf,key,quantity):
    storage=MART_ITEMS[key][1]
    if storage=="balls":conf["balls"]=int(conf.get("balls",0))+quantity
    else:
        items=conf.setdefault("items",{});items[storage]=int(items.get(storage,0))+quantity;conf["items"]=items

def pokemon_needs_center(pokemon):
    maximum=pokemon_max_hp(pokemon);current=maximum if pokemon.current_hp is None else max(0,min(maximum,int(pokemon.current_hp)))
    if current<maximum or bool(pokemon.status):return True
    return any(int(pokemon.move_pp.get(key,MOVES[key].pp))<MOVES[key].pp for key in pokemon.moves)

def evolve_owned_raw(raw,target_species):
    pokemon=OwnedPokemon.from_raw(raw);source=pokemon.species_id;pokemon.species_id=int(target_species)
    if generation_for(pokemon.species_id)>generation_for(source):
        pokemon.catalog_version=CATALOG_VERSIONS.for_generation(generation_for(pokemon.species_id),bundled=pokemon.species_id<=649).key
    abilities=SPECIES[pokemon.species_id].abilities
    if abilities:pokemon.ability=abilities[0]
    return pokemon.raw(),{"instance_id":pokemon.instance_id,"from":source,"to":pokemon.species_id}

def trade_evolve_raw(raw, partner=None):
    source=int(raw.get("species_id",0));item=raw.get("held_item","")
    item_target=HELD_TRADE_EVOLUTIONS.get((source,item));target=None if item=="everstone" else item_target or TRADE_EVOLUTIONS.get(source)
    pair = PAIRED_TRADES.get(source)
    if pair and partner and int(partner["species_id"]) == pair[0] and "everstone" not in (item, partner.get("held_item")):
        target = pair[1]
    result,event=evolve_owned_raw(raw,target) if target else (dict(raw),None)
    result["friendship"]=70
    if item_target:result["held_item"]=""
    return result,event

def register_owned_species(conf,raw):
    species_id=int(raw["species_id"]);conf["pokedex_seen"]=sorted({int(value) for value in conf.get("pokedex_seen",[])}|{species_id});conf["pokedex_caught"]=sorted({int(value) for value in conf.get("pokedex_caught",[])}|{species_id})

def evolution_lines(events):
    return ["{} evolved into {}!".format(SPECIES[event["from"]].name,SPECIES[event["to"]].name) for event in events or []]

def achievement_totals(conf):
    caught_species={int(value) for value in conf.get("pokedex_caught",[]) if str(value).isdigit()}
    types={}
    for species_id in caught_species:
        species=SPECIES.get(species_id)
        if not species:continue
        for pokemon_type in set(species.types):types[pokemon_type]=types.get(pokemon_type,0)+1
    stats=conf.get("pokedex_stats",{})
    return {
        "collection":len(caught_species),
        "victories":sum(int(value.get("defeated",0)) for value in stats.values()),
        "encounters":sum(int(value.get("battled",0)) for value in stats.values()),
        "catches":sum(int(value.get("caught",0)) for value in stats.values()),
        "types":types,
    }

def grant_supply_items(conf,reward):
    items=conf.setdefault("items",{});parts=[]
    for item,amount in reward.items():
        if item=="balls":conf["balls"]=int(conf.get("balls",0))+amount;label="Poke Balls"
        else:items[item]=int(items.get(item,0))+amount;label=item.replace("_"," ").title()+("s" if amount!=1 else "")
        parts.append(f"{amount} {label}")
    conf["items"]=items
    return parts

def vip_pack_values(configured=None):
    configured=configured or {}
    return {key:max(0,int(configured.get(key,GLOBAL["vip_monthly_pack"][key]))) for key in GLOBAL["vip_monthly_pack"]}

def reward_summary(reward):
    labels={"balls":"Poke Balls","great_ball":"Great Balls","ultra_ball":"Ultra Balls","potion":"Potions","revive":"Revives"}
    return ", ".join(f"{amount} {labels.get(item,item.replace(chr(95),chr(32)).title())}" for item,amount in reward.items())

def biome_weight(species,biome="mixed"):
    affinities=BIOMES.get(str(biome).casefold(),{})
    return max((affinities.get(kind,1) for kind in species.types),default=1)

def spawn_weight(species,profile="friendly",biome="mixed"):
    weights=RARITY_PROFILES.get(profile,RARITY_PROFILES["friendly"])
    return weights[rarity_tier(species)]*biome_weight(species,biome)

EVOLUTION_LEVELS={evolved:level for evolved,level in EVOLUTIONS.values()}
EVOLUTION_LEVELS.update({int(sid):int(level) for sid,level in REGIONAL_CONTENT["spawn_min_levels"].items()})

def wild_level_label(levels):
    return f"Lv. {levels[0]}–{levels[1]} server-wide" if levels else "Automatic by active trainers’ highest party levels"


def minimum_spawn_level(species_id):
    return EVOLUTION_LEVELS.get(int(species_id),1)

SPECIAL_SPECIES=set(SPECIAL_SPECIES)|set(REGIONAL_CONTENT["special_species"])

def available_species(generations,allow_special=False,level=None):
    maximum=max(1,int(level)) if level is not None else 100
    return [item for item in SPECIES.values() if item.id not in STARTERS and (allow_special or item.id not in SPECIAL_SPECIES) and generation_for(item.id) in generations and minimum_spawn_level(item.id)<=maximum]

def effective_generations(selected,allowed):
    effective=sorted(set(selected)&set(allowed))
    return effective

def bounded_pace(minimum,maximum,cooldown,policy):
    floor=max(5,int(policy.get("minimum_threshold",8)))
    minimum=max(floor,int(minimum));maximum=max(minimum,int(maximum))
    return minimum,maximum,max(int(policy.get("minimum_cooldown",120)),int(cooldown))

def encounter_is_expired(raw,now):
    try:due=datetime.fromisoformat(raw.get("expires_at",""))
    except (TypeError,ValueError):return False
    return encounter_state(raw) in {"open","battle"} and due<=now

def encounter_returns_after_timeout(raw):
    battle=raw.get("battle",{})
    return raw.get("kind","wild")=="wild" and encounter_state(raw)=="battle" and int(battle.get("action_count",0))==0

def migrate_ball_items(data):
    items=dict(data.get("items",{}));items.setdefault("great_ball",3);items.setdefault("ultra_ball",1);data["items"]=items
    return data

def migrated_pokedex_stats(data):
    stats={str(key):dict(value) for key,value in data.get("pokedex_stats",{}).items() if str(key).isdigit() and isinstance(value,dict)}
    caught_counts={}
    for raw in data.get("collection",[]):
        key=str(raw.get("species_id",""));caught_counts[key]=caught_counts.get(key,0)+1
    for species_id in data.get("pokedex_seen",[]):
        key=str(species_id);entry=stats.setdefault(key,{});entry["seen"]=max(1,int(entry.get("seen",0)))
    for species_id in data.get("pokedex_caught",[]):
        key=str(species_id);entry=stats.setdefault(key,{});entry["seen"]=max(1,int(entry.get("seen",0)));entry["caught"]=max(1,caught_counts.get(key,0),int(entry.get("caught",0)))
    for entry in stats.values():
        for field in ("seen","battled","defeated","caught","escaped"):entry[field]=max(0,int(entry.get(field,0)))
    return stats

def authentic_moves_raw(raw):
    pokemon=OwnedPokemon.from_raw(raw);old_pp=dict(pokemon.move_pp)
    pokemon.moves=moves_for_level(pokemon.species_id,pokemon.level)
    pokemon.move_pp={key:min(MOVES[key].pp,max(0,int(old_pp.get(key,MOVES[key].pp)))) for key in pokemon.moves}
    return pokemon.raw()

def repair_underleveled_evolution_moves(raw):
    pokemon=OwnedPokemon.from_raw(raw)
    legacy="-gba-modern-" not in pokemon.catalog_version and pokemon.species_id<=251
    source = move_source_species(pokemon.species_id, pokemon.level, legacy=legacy)
    if source == pokemon.species_id:return raw
    direct=legacy_moves_for_level if legacy else direct_moves_for_level
    if tuple(pokemon.moves)!=direct(pokemon.species_id,pokemon.level):return raw
    old_pp=dict(pokemon.move_pp);pokemon.moves=direct(source,pokemon.level)
    pokemon.move_pp={key:min(MOVES[key].pp,max(0,int(old_pp.get(key,MOVES[key].pp)))) for key in pokemon.moves}
    return pokemon.raw()


def battle_input(handler):
    """Reserve this encounter before the first await. Never queue a second turn."""
    @wraps(handler)
    async def acknowledged(self, interaction, eid, *args, **kwargs):
        if not hasattr(self, "_pending_battle_inputs"):
            self._pending_battle_inputs = set()
        pending = self._pending_battle_inputs
        if eid in pending:
            await interaction.response.send_message(
                "This encounter is updating. Wait for the card to refresh.", ephemeral=True
            )
            return
        pending.add(eid)
        try:
            # Component defer keeps the original message available for later edits.
            # If Discord rejects the click, do not apply or charge for the action.
            await interaction.response.defer()
            return await handler(self, interaction, eid, *args, **kwargs)
        finally:
            pending.remove(eid)

    return acknowledged


class Pokemon(PokemonNews,commands.Cog):
    """Catch globally owned Pokemon in opt-in guild channels."""
    archive_sprites = None
    __version__="1.5.21";__author__="SickProdigy"
    def __init__(self,bot):
        self.bot=bot;self.config=Config.get_conf(self,identifier=CONFIG_IDENTIFIER,force_registration=True)
        self.config.register_guild(**GUILD);self.config.register_user(**USER);self.config.register_global(**GLOBAL)
        self.battles={};self.locks={};self.activity={};self.recent_users={};self.recent_trainers={};self.recent_content={};self.vip_cache={};self.catalog=PokemonCatalog(cog_data_path(self)/"catalog.json",Path(__file__).with_name("gen1.json"));self.renderer=BattleRenderer(cog_data_path(self)/"sprites");self.cleanup_loop.start()
    async def cog_load(self):
        try:self.catalog.load()
        except CatalogError:log.exception("Pokemon catalog cache could not be loaded")
        settings = await self.config.archive_provider()
        if settings["enabled"]:
            self.set_archive_client(self.archive_client(settings["origin"]))
        await self._migrate()
        await self.recover_trades()
        for key,raw in (await self.config.encounters()).items():
            raw=await self.recover_league_encounter(key,raw)
            if raw.get("battle") and encounter_state(raw)=="battle":
                battle=Battle.from_raw(raw["battle"]);self.battles[battle.encounter_id]=battle
                if battle.state=="active":
                    for view in (BattleView,FightView,PartyView,BagView):self.bot.add_view(view(self,battle.encounter_id),message_id=battle.message_id)
                    for item_key in ("potion","revive"):self.bot.add_view(MedicineView(self,battle.encounter_id,item_key),message_id=battle.message_id)
                    # Reconcile even if an older build already cleared its retry flag.
                    async with self.lock("encounters"):
                        records=await self.config.encounters();current=records.get(key)
                        if current and encounter_state(current)=="battle":
                            current["message_sync_pending"]=True;current.pop("message_sync_retry_at",None)
                            await self.config.encounters.set(records)
            elif raw.get("state")=="open":self.bot.add_view(EncounterView(self,int(key)),message_id=raw.get("message_id"))
        for key,raw in (await self.config.trades()).items():
            if raw.get("state") in {"lobby","review"} and raw.get("message_id"):
                self.bot.add_view(TradeLobbyView(self,int(key),raw),message_id=int(raw["message_id"]))
            elif raw.get("state")=="offered" and raw.get("message_id"):
                self.bot.add_view(TradeView(self,int(key),int(raw["offerer_id"]),int(raw["recipient_id"])),message_id=int(raw["message_id"]))
        self.pokemon_news_loop.start()
        log.info("Loaded Pokemon %s with %s sprites", self.__version__, "archive" if settings["enabled"] else "public")
    async def recover_league_encounter(self,key,raw):
        snapshot=raw.get("battle") or {}
        if snapshot.get("effects",{}).get("league_route") not in LEAGUE_ROUTES:return raw
        battle=Battle.from_raw(snapshot)
        async with self.lock(("user",battle.user_id)):
            conf=await self.config.user_from_id(battle.user_id).all();result=conf.get("league_results",{}).get(str(battle.encounter_id));changed=False
            if result and (battle.state=="active" or encounter_state(raw)=="battle"):
                battle.state=result['state'];battle.result="This League battle is already settled. Your saved League progress and team are preserved.";changed=True
            elif encounter_state(raw)=="expired":
                run=conf.get("league",{}).get(battle.effects['league_route'],{})
                if run.get('active') and str(run.get('battle_id'))==str(battle.encounter_id):
                    battle.state='expired';self.apply_battle_party(conf,battle);self.record_battle_result(conf,battle);await self.config.user_from_id(battle.user_id).set(conf)
            if changed:
                raw=dict(raw);raw.update(state=battle.state,battle=battle.raw(),message_sync_pending=True)
                async with self.lock("encounters"):
                    records=await self.config.encounters()
                    if str(key) in records:records[str(key)]=raw;await self.config.encounters.set(records)
        return raw

    def cog_unload(self):
        self.pokemon_news_loop.cancel();self.cleanup_loop.cancel();self.bot.loop.create_task(self.renderer.close())
    @tasks.loop(seconds=60)
    async def cleanup_loop(self):
        now=datetime.now(timezone.utc);await self.expire_trades(now)
        for key,raw in (await self.config.encounters()).items():
            if encounter_is_expired(raw,now):await self.expire_encounter(int(key),now)
        await self.retry_pending_encounter_messages()
        await self.process_timed_spawns(now)

    async def expire_encounter(self,eid,now):
        # Use the same lock order as moves/claims; recheck after waiting for a turn.
        async with self.lock(("battle",eid)):
            async with self.lock("encounters"):
                encounters=await self.config.encounters();raw=encounters.get(str(eid))
                if not raw or not encounter_is_expired(raw,now):return
                returned=encounter_returns_after_timeout(raw)
                if returned:
                    raw["state"]="open";raw.pop("battle",None)
                    raw["expires_at"]=(now+timedelta(seconds=int(raw.get("encounter_timeout",900)))).isoformat()
                else:raw["state"]="expired"
                raw["message_sync_pending"]=True;raw.pop("message_sync_attempts",None);raw.pop("message_sync_retry_at",None)
                await self.config.encounters.set(encounters)
            self.battles.pop(eid,None)
            if not returned:
                if raw.get("battle"):await self.settle_expired_battle(raw)
                await self.clear_guild(int(raw["guild_id"]),eid)
    async def retry_pending_encounter_messages(self,now=None):
        now=now or datetime.now(timezone.utc)
        pending=await self.config.encounters()
        for key,snapshot in pending.items():
            if not snapshot.get("message_sync_pending"):continue
            async with self.lock(("battle",int(key))):
                raw=(await self.config.encounters()).get(key)
                if not raw or not raw.get("message_sync_pending"):continue
                try:retry_at=datetime.fromisoformat(raw.get("message_sync_retry_at",""))
                except (TypeError,ValueError):retry_at=None
                if retry_at and retry_at>now:continue
                synced=await self.sync_encounter_message(int(key),raw)
                async with self.lock("encounters"):
                    encounters=await self.config.encounters();current=encounters.get(key)
                    if not current or current!=raw:continue
                    if synced:
                        current.pop("message_sync_pending",None);current.pop("message_sync_attempts",None);current.pop("message_sync_retry_at",None)
                    else:
                        attempts=max(0,int(current.get("message_sync_attempts",0)));delay=min(3600,60*(2**min(attempts,6)))
                        current["message_sync_attempts"]=attempts+1;current["message_sync_retry_at"]=(now+timedelta(seconds=delay)).isoformat()
                    await self.config.encounters.set(encounters)
    async def sync_encounter_message(self,eid,raw):
        channel=self.bot.get_channel(int(raw.get("channel_id",0)))
        if not channel:return False
        try:message=await channel.fetch_message(int(raw["message_id"]))
        except discord.NotFound:return True
        except (discord.Forbidden,discord.HTTPException,OSError,asyncio.TimeoutError,KeyError,TypeError,ValueError):return False
        state=encounter_state(raw)
        try:
            if state=="open":
                edit = {}
                if self.archive_sprites:
                    sid = int(raw.get("species_id",0))
                    embed, files = None, []
                    if sid in SPECIES:
                        embed,files = await self.rendered_open_encounter(sid, raw.get("level",1), raw.get("gender","unknown"),
                            raw.get("backdrop",0), raw.get("shiny",False), landmark=raw.get("landmark"))
                    edit = {"embed":embed,"attachments":files}
                await message.edit(content="The previous trainer timed out. This encounter is available again.",view=EncounterView(self,eid),**edit);return True
            if state=="battle":
                battle=self.battles.get(eid) or Battle.from_raw(raw["battle"])
                if battle.state!="active":return False
                self.battles[eid]=battle;embed,files=await self.rendered_battle(battle)
                await message.edit(content=None,embed=embed,attachments=files,view=BattleView(self,eid));return True
            if state=="expired" and not raw.get("battle"):
                mode=await self.config.guild_from_id(int(raw["guild_id"])).expired_card_mode()
                if mode=="delete":await message.delete()
                else:
                    embed,files=await self.rendered_expired_encounter(raw);await message.edit(content=None,embed=embed,attachments=files,view=None)
                return True
            if state=="expired":
                await message.edit(content=None,embed=self.closed_encounter_embed(raw),attachments=[],view=None);return True
            if raw.get("battle"):
                battle=Battle.from_raw(raw["battle"]);embed,files=await self.rendered_battle(battle)
                await message.edit(content=None,embed=embed,attachments=files,view=None);return True
        except discord.NotFound:return True
        except (discord.Forbidden,discord.HTTPException,OSError,asyncio.TimeoutError,KeyError,TypeError,ValueError):return False
        return True
    @staticmethod
    def closed_encounter_embed(raw,staff=False):
        """A terminal card must never retain the previous battle's art or controls."""
        battle=raw.get("battle") or {}
        if raw.get("kind")=="gym" or battle.get("battle_kind")=="gym":
            title="Gym challenge ended" if staff else "Gym challenge timed out"
            description="This Gym challenge was ended by server staff." if staff else "The battle ended because the trainer did not finish in time."
        else:
            species=SPECIES.get(int(raw.get("species_id") or battle.get("wild_species_id",0)))
            shiny=raw.get("shiny",battle.get("wild_shiny",False))
            name=(("Shiny " if shiny else "")+species.name) if species else "Pokemon"
            title=f"The wild {name} ran away!"
            description="This encounter was ended by server staff." if staff else "The battle ended because the trainer did not finish in time."
        return discord.Embed(title=title,description=description,color=discord.Color.light_grey())

    async def mark_encounter_message_synced(self,eid):
        async with self.lock("encounters"):
            encounters=await self.config.encounters();raw=encounters.get(str(eid))
            if raw and raw.pop("message_sync_pending",None) is not None:
                raw.pop("message_sync_attempts",None);raw.pop("message_sync_retry_at",None);await self.config.encounters.set(encounters)
    async def settle_expired_battle(self,raw):
        try:battle=Battle.from_raw(raw["battle"])
        except (KeyError,TypeError,ValueError):return
        battle.state="expired"
        async with self.lock(("user",battle.user_id)):
            conf=await self.config.user_from_id(battle.user_id).all()
            if str(battle.encounter_id) in conf.get("recorded_battles",[]):return
            self.apply_battle_party(conf,battle);self.record_battle_result(conf,battle)
            await self.config.user_from_id(battle.user_id).set(conf)

    async def process_timed_spawns(self,now=None):
        now=now or datetime.now(timezone.utc);policy=await self.config.all()
        for guild_id,conf in (await self.config.all_guilds()).items():
            if not conf.get("enabled") or conf.get("spawn_mode","timed")!="timed" or not conf.get("channels"):continue
            if not effective_generations(conf.get("generations",[1]),policy.get("allowed_generations",[1])):continue
            section=self.config.guild_from_id(int(guild_id));minutes=effective_timer_minutes(conf,policy)
            try:due=datetime.fromisoformat(conf.get("next_spawn_at") or "")
            except (TypeError,ValueError):due=None
            if due is None:
                await section.next_spawn_at.set(jittered_spawn_due(now,minutes).isoformat());continue
            if due>now:continue
            async with self.lock(("spawn",int(guild_id))):
                active=await self.guild_encounters(int(guild_id),conf)
                if len(active)>=effective_concurrency(conf,policy):continue
                occupied={int(raw.get("channel_id",0)) for raw in active.values()}
                channels=[self.bot.get_channel(int(value)) for value in conf["channels"] if int(value) not in occupied]
                channels=[channel for channel in channels if channel is not None]
                if not channels:continue
                channel=random.SystemRandom().choice(channels)
                try:await self.spawn(channel)
                except (discord.Forbidden,discord.HTTPException):
                    log.exception("Timed Pokemon encounter could not be posted")
                    await section.next_spawn_at.set(jittered_spawn_due(now,minutes).isoformat())

    @cleanup_loop.before_loop
    async def before_cleanup(self):await self.bot.wait_until_ready()
    async def _migrate(self):
        schema=await self.config.schema()
        if schema<2:
            for user_id,data in (await self.config.all_users()).items():
                collection=data.get("collection",[])
                party=data.get("party",[])
                if party and isinstance(party[0],int):data["party"]=[collection[x]["instance_id"] for x in party if 0<=x<len(collection)]
                data.setdefault("transactions",{})
                await self.config.user_from_id(int(user_id)).set(data)
        if schema<3:
            for guild_id,data in (await self.config.all_guilds()).items():
                pace=pace_for_settings(data.get("threshold_min",12),data.get("threshold_max",25),data.get("spawn_cooldown",300))
                await self.config.guild_from_id(int(guild_id)).pace.set(pace)
        if schema<4:
            for user_id,data in (await self.config.all_users()).items():
                collection=[];caught=set()
                for raw in data.get("collection",[]):
                    try:pokemon=OwnedPokemon.from_raw(raw)
                    except (KeyError,TypeError,ValueError):collection.append(raw);continue
                    collection.append(pokemon.raw());caught.add(pokemon.species_id)
                data["collection"]=collection
                previous_caught={int(value) for value in data.get("pokedex_caught",[]) if str(value).isdigit()}
                previous_seen={int(value) for value in data.get("pokedex_seen",[]) if str(value).isdigit()}
                data["pokedex_caught"]=sorted(previous_caught|caught)
                data["pokedex_seen"]=sorted(previous_seen|previous_caught|caught)
                await self.config.user_from_id(int(user_id)).set(data)
        if schema<5:
            for user_id,data in (await self.config.all_users()).items():
                data["collection"]=[authentic_moves_raw(raw) for raw in data.get("collection",[])]
                await self.config.user_from_id(int(user_id)).set(data)
            encounters=await self.config.encounters()
            for raw in encounters.values():
                battle=raw.get("battle")
                if not battle:continue
                battle["player"]=authentic_moves_raw(battle["player"])
                battle["party"]=[authentic_moves_raw(item) for item in battle.get("party",[])]
                battle["wild_pp"]={}
            await self.config.encounters.set(encounters)
        if schema<6:
            for user_id,data in (await self.config.all_users()).items():await self.config.user_from_id(int(user_id)).set(migrate_ball_items(data))
        if schema<7:
            for user_id,data in (await self.config.all_users()).items():
                data["pokedex_stats"]=migrated_pokedex_stats(data);data.setdefault("recorded_battles",[]);data.setdefault("achievement_rewards",[])
                await self.config.user_from_id(int(user_id)).set(data)
            await self.config.schema.set(7)
        if schema<8:
            await self.config.mart_prices.set(mart_prices(await self.config.mart_prices()))
            await self.config.schema.set(8)
        if schema<9:
            for guild_id in (await self.config.all_guilds()):
                await self.config.guild_from_id(int(guild_id)).active_encounter.set(None)
            await self.config.schema.set(9)
        if schema<10:
            await self.config.schema.set(10)
        if schema<11:
            for user_id,data in (await self.config.all_users()).items():
                data.setdefault("daily_research",{});await self.config.user_from_id(int(user_id)).set(data)
            await self.config.schema.set(11)
        if schema<12:
            for user_id,data in (await self.config.all_users()).items():
                data.setdefault("menu_style","retro");await self.config.user_from_id(int(user_id)).set(data)
            await self.config.schema.set(12)
        if schema<13:
            await self.config.trades.set({});await self.config.next_trade.set(1)
        if schema<14:
            minimum=max(SERVER_TIMER_MINUTES[0],min(SERVER_TIMER_MINUTES[1],int(await self.config.minimum_timer())));await self.config.minimum_timer.set(minimum)
            for guild_id,data in (await self.config.all_guilds()).items():
                data.setdefault("timer_owner_override",int(data.get("timer_minutes",DEFAULT_SERVER_TIMER_MINUTES))<DEFAULT_SERVER_TIMER_MINUTES)
                await self.config.guild_from_id(int(guild_id)).set(data)
        if schema<=14:await self.config.schema.set(14)
        if schema<15:
            minimum=max(60,min(900,int(await self.config.minimum_encounter_timeout())))
            maximum=max(minimum,min(900,int(await self.config.maximum_encounter_timeout())))
            default=max(minimum,min(maximum,int(await self.config.encounter_timeout())))
            await self.config.minimum_encounter_timeout.set(minimum);await self.config.maximum_encounter_timeout.set(maximum);await self.config.encounter_timeout.set(default)
            for guild_id in (await self.config.all_guilds()):await self.config.guild_from_id(int(guild_id)).encounter_timeout.set(None)
            await self.config.schema.set(15)
        if schema<16:
            for user_id,data in (await self.config.all_users()).items():
                data.setdefault("vip_reward_month",None);await self.config.user_from_id(int(user_id)).set(data)
            await self.config.schema.set(16)
        if schema<17:
            for user_id,data in (await self.config.all_users()).items():
                data["collection"]=[repair_underleveled_evolution_moves(raw) for raw in data.get("collection",[])]
                await self.config.user_from_id(int(user_id)).set(data)
            encounters=await self.config.encounters()
            for raw in encounters.values():
                battle=raw.get("battle")
                if not battle:continue
                battle["player"]=repair_underleveled_evolution_moves(battle["player"]);battle["party"]=[repair_underleveled_evolution_moves(item) for item in battle.get("party",[])]
            await self.config.encounters.set(encounters);await self.config.schema.set(17)
        if schema<18:
            prices=mart_prices(await self.config.mart_prices())
            if prices["moon_stone"]==5000:prices["moon_stone"]=MART_ITEMS["moon_stone"][2]
            await self.config.mart_prices.set(prices);await self.config.schema.set(18)
        if schema<19:
            for guild_id,data in (await self.config.all_guilds()).items():
                data.setdefault("notification_mode","silent");data.setdefault("notification_role_id",None);data.setdefault("quiet_timezone",None);data.setdefault("quiet_start",None);data.setdefault("quiet_end",None)
                await self.config.guild_from_id(int(guild_id)).set(data)
            await self.config.schema.set(19)
        if schema<20:
            for guild_id,data in (await self.config.all_guilds()).items():
                data.setdefault("spawn_profile","custom");data.setdefault("encounter_owner_override",False)
                await self.config.guild_from_id(int(guild_id)).set(data)
            await self.config.schema.set(20)
        if schema<21:
            for guild_id,data in (await self.config.all_guilds()).items():
                data.setdefault("channel_biomes",{})
                await self.config.guild_from_id(int(guild_id)).set(data)
            await self.config.schema.set(21)
    def lock(self,key):
        if not hasattr(self,"locks"):self.locks={}
        return self.locks.setdefault(key,asyncio.Lock())

    async def is_vip(self,user_id,policy=None):
        policy=policy or await self.config.all();guild_id=policy.get("vip_guild_id");role_id=policy.get("vip_role_id")
        if not guild_id or not role_id:return False
        now=datetime.now(timezone.utc).timestamp();key=(int(user_id),int(guild_id),int(role_id));cached=getattr(self,"vip_cache",{}).get(key)
        if cached and now-cached[0]<VIP_CACHE_SECONDS:return cached[1]
        guild=self.bot.get_guild(int(guild_id));member=guild.get_member(int(user_id)) if guild else None
        if guild and member is None:
            try:member=await guild.fetch_member(int(user_id))
            except (discord.NotFound,discord.Forbidden,discord.HTTPException):member=None
        result=bool(member and any(int(role.id)==int(role_id) for role in member.roles));self.vip_cache[key]=(now,result);return result


    @staticmethod
    def apply_vip_monthly(conf,eligible,pack,now=None):
        if not eligible:return False
        month=(now or datetime.now(timezone.utc)).strftime("%Y-%m")
        if conf.get("vip_reward_month")==month:return False
        grant_supply_items(conf,{key:max(0,int(value)) for key,value in pack.items()});conf["vip_reward_month"]=month;return True

    async def vip_capacity(self,user_id,policy=None):
        return VIP_MAX_COLLECTION if await self.is_vip(user_id,policy) else MAX_COLLECTION

    async def cog_before_invoke(self,ctx):
        if not ctx.command or ctx.command.qualified_name.split()[0]!="pokemon":return
        policy=await self.config.all();eligible=await self.is_vip(ctx.author.id,policy)
        if not eligible:return
        async with self.lock(("user",ctx.author.id)):
            section=self.config.user(ctx.author);conf=await section.all();awarded=self.apply_vip_monthly(conf,True,vip_pack_values(policy.get("vip_monthly_pack")))
            if awarded:await section.set(conf)
        if awarded:await ctx.send("Your monthly SickGaming VIP Pokemon supplies have arrived: "+reward_summary(vip_pack_values(policy.get("vip_monthly_pack")))+".")
    @staticmethod
    def gift_collections_after(offerer,recipient,offered_raw):
        identities={raw["instance_id"] for raw in offered_raw};updated_offer=dict(offerer);updated_recipient=dict(recipient)
        updated_offer["collection"]=[dict(raw) for raw in offerer.get("collection",[]) if raw.get("instance_id") not in identities]
        owned={raw["instance_id"] for raw in updated_offer["collection"]};updated_offer["party"]=[identity for identity in offerer.get("party",[]) if identity in owned][:PARTY_SIZE]
        if not updated_offer["party"] and updated_offer["collection"]:updated_offer["party"]=[updated_offer["collection"][0]["instance_id"]]
        recipient_collection=[dict(raw) for raw in recipient.get("collection",[])];present={raw.get("instance_id") for raw in recipient_collection}
        recipient_collection.extend(dict(raw) for raw in offered_raw if raw["instance_id"] not in present);updated_recipient["collection"]=recipient_collection
        recipient_owned={raw["instance_id"] for raw in recipient_collection};updated_recipient["party"]=[identity for identity in recipient.get("party",[]) if identity in recipient_owned][:PARTY_SIZE]
        if not updated_recipient["party"] and offered_raw:updated_recipient["party"]=[offered_raw[0]["instance_id"]]
        return updated_offer,updated_recipient

    @staticmethod
    def trade_collection_after(conf,outgoing_id,incoming_raw):
        incoming_id=incoming_raw["instance_id"];updated=dict(conf)
        collection=[dict(raw) for raw in conf.get("collection",[]) if raw.get("instance_id") not in {outgoing_id,incoming_id}]
        collection.append(dict(incoming_raw));updated["collection"]=collection
        owned={raw["instance_id"] for raw in collection};party=[identity for identity in conf.get("party",[]) if identity!=outgoing_id and identity in owned]
        if not party:party=[incoming_id]
        updated["party"]=party[:6];return updated

    def trainer_in_active_battle(self,user_id):
        return any(battle.user_id==user_id and battle.state=="active" for battle in self.battles.values())

    @staticmethod
    def trade_reserved(trades,instance_id,exclude=None):
        for key,raw in trades.items():
            if str(key)==str(exclude) or raw.get("state") not in {"lobby","review","offered","settling"}:continue
            reserved=set(raw.get("offered_ids",[]))|{raw.get("offered_id"),raw.get("requested_id")}
            if instance_id in reserved:return True
        return False

    async def recover_trades(self):
        trades=await self.config.trades()
        for key,raw in list(trades.items()):
            if raw.get("state")!="settling":continue
            try:await self.settle_trade(int(key),recovering=True)
            except Exception:log.exception("Pokemon trade recovery remains pending",extra={"trade_id":key})

    async def settle_trade(self,trade_id,recovering=False):
        async with self.lock("trades"):
            trades=await self.config.trades();record=trades.get(str(trade_id))
            if not record or record.get("state") not in ({"settling"} if recovering else {"offered","settling"}):return None
            first=min(int(record["offerer_id"]),int(record.get("recipient_id") or 0));second=max(int(record["offerer_id"]),int(record.get("recipient_id") or 0))
            async with self.lock(("user",first)),self.lock(("user",second)):
                offerer_section=self.config.user_from_id(int(record["offerer_id"]));recipient_section=self.config.user_from_id(int(record.get("recipient_id") or 0))
                offerer=await offerer_section.all();recipient=await recipient_section.all();gift=record.get("kind")=="gift"
                if record.get("state")=="offered":
                    if self.trainer_in_active_battle(int(record["offerer_id"])) or self.trainer_in_active_battle(int(record.get("recipient_id") or 0)):raise ValueError("Finish both trainers’ active battles before accepting the trade.")
                    if gift:
                        offered_ids=list(record.get("offered_ids",[]));owned={raw.get("instance_id"):dict(raw) for raw in offerer.get("collection",[])};offered=[owned.get(identity) for identity in offered_ids]
                        if not offered_ids or any(raw is None or raw.get("in_daycare") or raw.get("in_league") for raw in offered) or len(offerer.get("collection",[]))-len(offered_ids)<1:record["state"]="invalid";trades[str(trade_id)]=record;await self.config.trades.set(trades);return record
                        capacity=await self.vip_capacity(int(record.get("recipient_id") or 0));needed=sum(1 for raw in offered if not any(item.get("instance_id")==raw["instance_id"] for item in recipient.get("collection",[])))
                        if len(recipient.get("collection",[]))+needed>capacity:raise ValueError(f"The receiving trainer does not have {needed} free collection slot(s).")
                        record["offered_pokemon"]=offered
                    else:
                        offered=next((dict(raw) for raw in offerer.get("collection",[]) if raw.get("instance_id")==record["offered_id"]),None);requested=next((dict(raw) for raw in recipient.get("collection",[]) if raw.get("instance_id")==record["requested_id"]),None)
                        if not offered or not requested or offered.get("in_daycare") or requested.get("in_daycare") or offered.get("in_league") or requested.get("in_league"):record["state"]="invalid";trades[str(trade_id)]=record;await self.config.trades.set(trades);return record
                        record["offered_pokemon"]=offered;record["requested_pokemon"]=requested
                    record["state"]="settling";trades[str(trade_id)]=record;await self.config.trades.set(trades)
                evolutions=[]
                if gift:
                    incoming=[]
                    for raw in record["offered_pokemon"]:
                        evolved,event=trade_evolve_raw(raw);incoming.append(evolved)
                        if event:evolutions.append(event);register_owned_species(recipient,evolved)
                    offerer,recipient=self.gift_collections_after(offerer,recipient,incoming)
                else:
                    offered,offered_event=trade_evolve_raw(record["offered_pokemon"], record["requested_pokemon"])
                    requested,requested_event=trade_evolve_raw(record["requested_pokemon"], record["offered_pokemon"])
                    if requested_event:evolutions.append(requested_event);register_owned_species(offerer,requested)
                    if offered_event:evolutions.append(offered_event);register_owned_species(recipient,offered)
                    offerer=self.trade_collection_after(offerer,record["offered_id"],requested);recipient=self.trade_collection_after(recipient,record["requested_id"],offered)
                record["evolutions"]=evolutions
                await offerer_section.set(offerer);await recipient_section.set(recipient)
                record["state"]="completed";record["completed_at"]=datetime.now(timezone.utc).isoformat();trades[str(trade_id)]=record;await self.config.trades.set(trades);return record

    async def close_trade_message(self,record,content):
        channel=self.bot.get_channel(int(record.get("channel_id",0)))
        if not channel or not record.get("message_id"):return
        try:message=await channel.fetch_message(int(record["message_id"]));await message.edit(content=content,view=None)
        except (discord.Forbidden,discord.NotFound,discord.HTTPException):pass

    async def expire_trades(self,now=None):
        now=now or datetime.now(timezone.utc);expired=[]
        async with self.lock("trades"):
            trades=await self.config.trades()
            for key,raw in trades.items():
                if raw.get("state") not in {"lobby","review","offered"}:continue
                try:due=datetime.fromisoformat(raw["expires_at"])
                except (KeyError,TypeError,ValueError):due=now
                if due<=now:raw["state"]="expired";expired.append(dict(raw))
            if expired:await self.config.trades.set(trades)
        for raw in expired:await self.close_trade_message(raw,"This Pokemon trade offer expired.")

    async def guild_encounters(self,guild_id,conf=None):
        try:return active_guild_encounters(await self.config.encounters(),guild_id)
        except AttributeError:
            legacy=(conf or {}).get("active_encounter")
            return {int(legacy):{"channel_id":0,"state":"open"}} if legacy else {}
    async def put_encounter(self,eid,raw):
        async with self.lock("encounters"):
            encounters=await self.config.encounters();encounters[str(eid)]=raw;await self.config.encounters.set(encounters)
    @commands.Cog.listener()
    async def on_message_without_command(self,message):
        if not message.guild or message.author.bot or len((message.content or "").strip())<3:return
        await self.record_activity(message)
    @commands.Cog.listener()
    async def on_command_completion(self,ctx):
        await self.record_activity(ctx.message)
    async def record_activity(self,message):
        if not message.guild or message.author.bot:return
        conf=await self.config.guild(message.guild).all()
        if not conf["enabled"]:return
        now=time.monotonic()
        self.remember_area_trainer(message.guild.id, message.author.id, now)
        if message.channel.id not in conf["channels"]:return
        if conf.get("spawn_mode","timed")!="activity":return
        policy=await self.config.all()
        if not effective_generations(conf.get("generations",[1]),policy.get("allowed_generations",[1])):return
        minimum,maximum,cooldown=bounded_pace(conf["threshold_min"],conf["threshold_max"],conf["spawn_cooldown"],policy)
        content=" ".join((message.content or "").casefold().split())
        recent_key=(message.guild.id,message.author.id)
        previous=self.recent_content.get(recent_key)
        if previous and previous[0]==content and now-previous[1]<30:return
        self.recent_content[recent_key]=(content,now)
        users=self.recent_users.setdefault(message.guild.id,{})
        users[message.author.id]=now
        for user_id,last_seen in list(users.items()):
            if now-last_seen>300:users.pop(user_id,None)
        key=message.guild.id;weight=activity_weight(len(users));count=self.activity.get(key,conf["activity"])+weight;self.activity[key]=count
        if conf["last_spawn_at"]:
            try:last=datetime.fromisoformat(conf["last_spawn_at"])
            except (TypeError,ValueError):last=None
            if last and datetime.now(timezone.utc)<last+timedelta(seconds=cooldown):return
        if count<max(minimum,conf["threshold"]):return
        async with self.lock(("spawn",message.guild.id)):
            active=await self.guild_encounters(message.guild.id,conf)
            limit=effective_concurrency(conf,policy)
            if len(active)>=limit or message.channel.id in {int(raw.get("channel_id",0)) for raw in active.values()}:return
            await self.spawn(message.channel)
    def trainer_minutes(self, guild_id, now):
        if not hasattr(self, "recent_trainers"):
            self.recent_trainers = {}
        minutes = self.recent_trainers.setdefault(guild_id, {})
        cutoff = int((now - RECENT_TRAINER_SECONDS) // 60)
        for minute in list(minutes):
            if minute <= cutoff:
                del minutes[minute]
        return minutes

    def remember_area_trainer(self, guild_id, user_id, now):
        minutes = self.trainer_minutes(guild_id, now)
        minutes.setdefault(int(now // 60), set()).add(user_id)

    async def spawn_area(self, guild_id, rng, levels=None):
        minutes = self.trainer_minutes(guild_id, time.monotonic())
        # One entry per active minute. Skip non-players without reading any profile twice.
        entries = [user_id for users in minutes.values() for user_id in users]
        rng.shuffle(entries)
        for user_id in dict.fromkeys(entries):
            conf = await self.config.user_from_id(user_id).all()
            party_levels = party_level_range(conf)
            if party_levels:
                return gym_region(conf), selected_area(conf, levels or party_levels, rng=rng)
        return "kanto", selected_area({}, levels)

    def encounter_delivery(self,channel,conf,now=None):
        if quiet_hours_active(conf,now):return {"silent":True,"allowed_mentions":discord.AllowedMentions.none()}
        mode=str(conf.get("notification_mode","silent")).casefold()
        if mode=="role":
            role_id=conf.get("notification_role_id");role=channel.guild.get_role(int(role_id)) if role_id else None
            if role:return {"content":role.mention,"silent":False,"allowed_mentions":discord.AllowedMentions(everyone=False,users=False,roles=[role],replied_user=False)}
            return {"silent":True,"allowed_mentions":discord.AllowedMentions.none()}
        return {"silent":mode!="normal","allowed_mentions":discord.AllowedMentions.none()}

    async def spawn(self,channel,*,force_shiny=False,automatic=True):
        async with self.lock("encounters"):
            eid=await self.config.next_encounter();await self.config.next_encounter.set(eid+1)
        conf=await self.config.guild(channel.guild).all();policy=await self.config.all()
        generations=effective_generations(conf["generations"],policy["allowed_generations"])
        rng = random.SystemRandom()
        _, area = await self.spawn_area(channel.guild.id, rng, conf.get("wild_levels"))
        level = rng.randint(area.low, area.high)
        pool=available_species(generations,policy["allow_special_species"],level)
        if not pool:raise RuntimeError("No Pokemon are available under the bot-wide encounter policy.")
        biome=str(conf.get("channel_biomes",{}).get(str(channel.id),"mixed")).casefold()
        if biome not in BIOMES:biome="mixed"
        chosen=rng.choices(pool,weights=[spawn_weight(item,policy["rarity_profile"],biome) for item in pool],k=1)[0]
        sid=chosen.id;gender=encounter_gender(chosen,rng)
        status = shiny_status(policy)
        shiny = force_shiny or encounter_shiny(rng, status["odds"])
        backdrop=rng.randrange(len(ENCOUNTER_BACKDROPS))
        embed,files = await self.rendered_open_encounter(sid,level,gender,backdrop,shiny,landmark=area.landmark)
        delivery=self.encounter_delivery(channel,conf) if automatic else {"allowed_mentions":discord.AllowedMentions.none()}
        msg=await channel.send(embed=embed,files=files,view=EncounterView(self,eid),**delivery)
        encounter_timeout=effective_encounter_timeout(conf,policy)
        raw={"state":"open","species_id":sid,"level":level,"gender":gender,"shiny":shiny,"backdrop":backdrop,"level_locked":True,"guild_id":channel.guild.id,"channel_id":channel.id,"message_id":msg.id,"created_at":datetime.now(timezone.utc).isoformat(),"expires_at":(datetime.now(timezone.utc)+timedelta(seconds=encounter_timeout)).isoformat(),"encounter_timeout":encounter_timeout,"biome":biome,"landmark":area.landmark}
        await self.put_encounter(eid,raw)
        self.activity[channel.guild.id]=0
        await self.config.guild(channel.guild).activity.set(0)
        minimum,maximum,_=bounded_pace(conf["threshold_min"],conf["threshold_max"],conf["spawn_cooldown"],policy)
        await self.config.guild(channel.guild).threshold.set(random.SystemRandom().randrange(minimum,maximum+1))
        spawned_at=datetime.now(timezone.utc);section=self.config.guild(channel.guild)
        await section.last_spawn_at.set(spawned_at.isoformat())
        if conf.get("spawn_mode","timed")=="timed":await section.next_spawn_at.set(jittered_spawn_due(spawned_at,effective_timer_minutes(conf,policy)).isoformat())
        if automatic and not force_shiny:
            async with section.spawn_stats.all() as stats:
                record_spawn(stats, status, shiny, int(spawned_at.timestamp()))

    @battle_input
    async def claim(self,i,eid):
        async with self.lock(("battle",eid)), self.lock(("user",i.user.id)), self.lock(("encounter",eid)), self.lock("encounters"):
            if any(b.user_id==i.user.id and b.state=="active" for b in self.battles.values()):
                await i.followup.send("Finish your active encounter first.",ephemeral=True);return
            encounters=await self.config.encounters();raw=encounters.get(str(eid))
            if not raw or raw.get("state")!="open":await i.followup.send("This encounter was already claimed.",ephemeral=True);return
            if encounter_is_expired(raw, datetime.now(timezone.utc)):
                await i.followup.send("This encounter timed out.", ephemeral=True)
                return
            user=await self.config.user(i.user).all()
            if any(item.get("in_league") for item in user.get("collection",[])):
                await i.followup.send("Finish or abandon your League run before another battle.",ephemeral=True);return
            if not user["party"]:
                embed,files=await self.rendered_starter_choice(i.user)
                await i.followup.send(embed=embed,files=files,view=StarterView(self,i.user.id,eid),ephemeral=True)
                return
            owned_raw=next((p for p in user["collection"] if p["instance_id"]==user["party"][0]),None)
            if not owned_raw:
                await i.followup.send("Your active party needs repair.",ephemeral=True);return
            owned=OwnedPokemon.from_raw(owned_raw)
            if owned.in_daycare:
                await i.followup.send("Withdraw your lead Pokemon from Day Care first.",ephemeral=True);return
            if owned.pending_moves:
                await i.followup.send("Your active Pokemon has an unfinished move choice. Use `pokemon moves` first.",ephemeral=True);return
            if encounter_needs_level_migration(raw):
                raw["level"]=scaled_wild_level(owned.level,random.SystemRandom().randrange(-2,3))
                raw["gender"]=encounter_gender(SPECIES[int(raw["species_id"])],random.SystemRandom())
                raw["level_locked"]=True
            seen={int(value) for value in user.get("pokedex_seen",[])}
            seen.add(int(raw["species_id"]));user["pokedex_seen"]=sorted(seen);self.pokedex_stat(user,raw["species_id"])["seen"]+=1
            await self.config.user(i.user).set(user)
            collection={item["instance_id"]:item for item in user["collection"]}
            party=[OwnedPokemon.from_raw(collection[identity]) for identity in user["party"] if identity in collection]
            if not any((item.current_hp if item.current_hp is not None else pokemon_max_hp(item))>0 for item in party):
                await i.followup.send("Your party has fainted. Visit a Pokemon Center or use a Revive.",ephemeral=True);return
            wild=SPECIES[raw["species_id"]];content_generation=generation_for(int(raw["species_id"]));catalog_version=CATALOG_VERSIONS.for_generation(content_generation,bundled=content_generation<=2).key;battle=Battle(eid,i.user.id,raw["guild_id"],raw["channel_id"],raw["message_id"],owned,raw["species_id"],raw["level"],Battle.stat(owned,"hp"),wild.hp+raw["level"]*2,seed=random.SystemRandom().randrange(1,2**31),wild_gender=raw.get("gender","unknown"),content_generation=content_generation,catalog_version=catalog_version,wild_shiny=bool(raw.get("shiny",False)),trainer_name=str(getattr(i.user,"display_name",getattr(i.user,"name","Trainer")))[:24]);battle.initialize_party(party);battle.wild_hp=battle.wild_max_hp
            battle.battle_style = battle_style(user.get("battle_style"))
            battle.effects["landmark"] = raw.get("landmark")
            if any(member.species_id == 290 for member in party):
                battle.effects["collection_capacity"] = await self.vip_capacity(i.user.id)
            battle_seconds=await self.config.guild_from_id(int(raw["guild_id"])).battle_timeout()
            raw["state"]="battle";raw["expires_at"]=(datetime.now(timezone.utc)+timedelta(seconds=battle_seconds)).isoformat();raw["battle"]=battle.raw();raw["message_sync_pending"]=True;raw.pop("message_sync_attempts",None);raw.pop("message_sync_retry_at",None);encounters[str(eid)]=raw;await self.config.encounters.set(encounters);self.battles[eid]=battle
            embed,files=await self.rendered_battle(battle)
            await i.edit_original_response(embed=embed,attachments=files,view=BattleView(self,eid))
            raw.pop("message_sync_pending",None);encounters[str(eid)]=raw;await self.config.encounters.set(encounters)
    @staticmethod
    def battle_attachment_name(battle):
        player=battle.victory_player() if battle.state=="won" else battle.player
        return (f"battle-{int(battle.encounter_id)}-{int(battle.action_count)}-{battle.state}-"
                f"{int(player.species_id)}-{int(battle.wild_species_id)}.png")

    async def battle_trainer_avatar(self,user):
        """Bound optional avatar I/O and reuse it across Gym turns/results."""
        if not hasattr(self,'_battle_avatar_cache'):self._battle_avatar_cache={}
        asset=user.display_avatar.with_size(128);key=(getattr(user,'id',id(user)),str(getattr(asset,'url',asset)))
        cached=self._battle_avatar_cache.get(key);now=time.monotonic()
        if cached and cached[0]>now:return cached[1]
        try:
            data=await asyncio.wait_for(asset.read(),timeout=TRAINER_AVATAR_TIMEOUT)
            if data is not None and len(data)>512*1024:data=None
        except (discord.HTTPException,OSError,asyncio.TimeoutError):data=None
        self._battle_avatar_cache[key]=(time.monotonic()+(300 if data else 10),data)
        while len(self._battle_avatar_cache)>64:self._battle_avatar_cache.pop(next(iter(self._battle_avatar_cache)))
        return data

    def archive_client(self, origin):
        return ArchiveSprites(origin, self.renderer, self.bot.get_shared_api_tokens)

    def set_archive_client(self, client):
        self.archive_sprites = client
        self.renderer.archive = client

    async def species_media(self, embed, species_id, *, shiny=False, thumbnail=False):
        setter = embed.set_thumbnail if thumbnail else embed.set_image
        if self.archive_sprites is None:
            setter(url=sprite(species_id, shiny=shiny))
            return []
        try:
            data = await self.archive_sprites.get(species_id, shiny=shiny)
        except RenderError:
            return []
        filename = f"pokemon-{species_id}-{'shiny' if shiny else 'normal'}.png"
        setter(url=f"attachment://{filename}")
        return [discord.File(io.BytesIO(data), filename=filename)]

    async def pokedex_card(self, session):
        embed = render_pokedex(session)
        files = []
        number = session.selected_id
        if number and (number in session.seen or number in session.caught):
            files = await self.species_media(embed, number, thumbnail=True)
        return embed, files

    async def rendered_battle(self,battle):
        embed=self.battle_embed(battle);avatar_data=None
        if battle.state in {"won","caught"} or (battle.state=="active" and battle.battle_kind=="gym"):
            user=self.bot.get_user(battle.user_id)
            if user:
                avatar_data=await self.battle_trainer_avatar(user)
        try:
            image=await self.renderer.battle(battle,avatar_data=avatar_data);filename=self.battle_attachment_name(battle)
            embed.set_image(url=f"attachment://{filename}")
            files = [discord.File(image,filename=filename)]
        except RenderError:
            log.exception("Battle rendering failed")
            files = []
        if self.archive_sprites and battle.state not in {"ran","lost"}:
            files.extend(await self.species_media(embed,battle.wild_species_id,shiny=battle.wild_shiny,thumbnail=True))
        return embed,files
    async def rendered_open_encounter(self, sid, level, gender, backdrop, shiny, *, landmark=None):
        name = ("Shiny " if shiny else "") + SPECIES[sid].name
        embed = discord.Embed(title=f"A wild {name} appeared!",description="Press **Encounter** to battle it.",color=discord.Color.green())
        region = REGION_LABELS.get(generation_for(sid))
        location = ENCOUNTER_LOCATIONS.get(str(sid))
        evolution = location and location.startswith(("Evolves from ", "Appears when "))
        parts = [region, None if evolution else location, f"Lv. {level}"]
        habitat = SPECIES_HABITATS.get(str(sid))
        if habitat:
            parts.append(f"Habitat: {habitat}")
        footer = " · ".join(filter(None, parts))
        embed.set_footer(text=f"{footer}\n{location}" if evolution else footer)
        bonus = {"moss": "Moss Rock", "ice": "Ice Rock", "magnetic": "Magnetic field"}.get(landmark)
        if bonus:
            embed.description += f"\n**Evolution bonus** · {bonus}"
        try:
            image = await self.renderer.encounter(sid,level,gender,backdrop,shiny=shiny)
            embed.set_image(url="attachment://encounter.png")
            return embed, [discord.File(image,filename="encounter.png")]
        except RenderError:
            return embed, await self.species_media(embed,sid,shiny=shiny)

    async def rendered_expired_encounter(self,raw):
        species=SPECIES.get(int(raw.get("species_id",0)));name=(("Shiny " if raw.get("shiny") else "")+species.name) if species else "Pokemon"
        embed=discord.Embed(title=f"The wild {name} got away!",description="No trainer encountered it in time.",color=discord.Color.light_grey())
        try:
            image=await self.renderer.encounter(int(raw["species_id"]),int(raw.get("level",1)),raw.get("gender","unknown"),int(raw.get("backdrop",0)),expired=True,shiny=bool(raw.get("shiny",False)))
            embed.set_image(url="attachment://encounter-expired.png")
            return embed,[discord.File(image,filename="encounter-expired.png")]
        except (RenderError,KeyError,TypeError,ValueError):
            log.exception("Expired encounter rendering failed")
            files = await self.species_media(embed,species.id,shiny=bool(raw.get("shiny",False))) if species else []
            return embed,files
    async def expire_unclaimed_message(self,raw,mode=None):
        channel=self.bot.get_channel(int(raw.get("channel_id",0)))
        if not channel:return
        try:message=await channel.fetch_message(int(raw["message_id"]))
        except (discord.Forbidden,discord.NotFound,discord.HTTPException,KeyError,TypeError,ValueError):return
        if mode is None:mode=await self.config.guild_from_id(int(raw["guild_id"])).expired_card_mode()
        if mode=="delete":
            try:await message.delete();return
            except discord.NotFound:return
            except (discord.Forbidden,discord.HTTPException):pass
        try:
            embed,files=await self.rendered_expired_encounter(raw);await message.edit(content=None,embed=embed,attachments=files,view=None)
        except (discord.Forbidden,discord.NotFound,discord.HTTPException,KeyError,TypeError,ValueError):pass

    async def rendered_progression(self,pokemon,evolved_from=None,move_key=None,pending=False,*,style="gba"):
        species=SPECIES[pokemon.species_id]
        if evolved_from:title=f"{SPECIES[evolved_from].name} evolved!";description=f"Congratulations! Your {SPECIES[evolved_from].name} evolved into {species.name}!"
        elif pending:title=f"{species.name} wants to learn {MOVES[move_key].name}!";description="Choose one move to forget, or give up learning the new move."
        else:title=f"{species.name} learned {MOVES[move_key].name}!";description=f"{species.name} can now use {MOVES[move_key].name}."
        embed=discord.Embed(title=title,description=description,color=discord.Color.gold())
        try:
            image=await self.renderer.progression(pokemon,evolved_from,move_key,pending,battle_style(style));embed.set_image(url="attachment://progression.png")
            return embed,[discord.File(image,filename="progression.png")]
        except RenderError:
            log.exception("Progression rendering failed");return embed,[]

    async def rendered_pokedex_registration(self,pokemon,trainer_name,registered_count,registered_total=None):
        species=SPECIES[pokemon.species_id];registered_total=registered_total or len(SPECIES);trainer=" ".join(str(trainer_name or "Trainer").split())[:24] or "Trainer"
        embed=discord.Embed(title=f"{species.name} was registered!",description=f"New Pokemon data was added to {trainer}'s Pokedex.",color=discord.Color.red())
        try:
            image=await self.renderer.pokedex_registration(pokemon,trainer,registered_count,registered_total);embed.set_image(url="attachment://pokedex-registration.png")
            return embed,[discord.File(image,filename="pokedex-registration.png")]
        except RenderError:
            log.exception("Pokedex registration rendering failed");return embed,[]

    async def rendered_trainer_card(self,user,conf):
        style=conf.get("trainer_card_style","retro")
        if style not in {"retro","gold"}:style="retro"
        eligible=await self.is_vip(user.id);capacity=VIP_MAX_COLLECTION if eligible else MAX_COLLECTION;card_conf=dict(conf);card_conf["vip"]=eligible;embed=trainer_profile_embed(user,card_conf,capacity)
        try:
            image=await self.renderer.trainer_card(user.display_name,card_conf,style);embed.set_image(url="attachment://trainer-card.png")
            return embed,[discord.File(image,filename="trainer-card.png")]
        except RenderError:
            log.exception("Trainer card rendering failed");return embed,[]

    async def rendered_center(self,user,party,complete=False):
        trainer=getattr(user,"display_name",getattr(user,"name","Trainer"));title="Your party is fully restored!" if complete else "Healing your Pokemon…"
        description="Your Pokemon are back to perfect health." if complete else f"The restoration cycle takes about {CENTER_TREATMENT_SECONDS} seconds."
        embed=discord.Embed(title=title,description=description,color=discord.Color.green() if complete else discord.Color.gold())
        try:
            image=await self.renderer.pokemon_center(party,trainer,complete);embed.set_image(url="attachment://pokemon-center.png");return embed,[discord.File(image,filename="pokemon-center.png")]
        except RenderError:
            log.exception("Pokemon Center rendering failed");return embed,[]

    async def rendered_main_menu(self,user,conf,page=0):
        page=menu_page(page);conf=dict(conf,_menu_page=page)
        style=conf.get("menu_style","retro")
        if style not in {"retro","modern"}:style="retro"
        trainer=getattr(user,"display_name",getattr(user,"name","Trainer"))
        embed=discord.Embed(title=f"{trainer}’s Pokemon Menu",description=f"**{gym_region(conf).title()} · {MENU_PAGES[page][0]}** · {style.title()} style",color=discord.Color.green() if style=="retro" else discord.Color.blurple())
        embed.set_footer(text=f"Menu {page+1}/{len(MENU_PAGES)} · Previous / Next to browse · Services → Commands lists every player command.")
        avatar_data=None
        avatar=getattr(user,"display_avatar",None)
        if avatar:
            try:avatar_data=await avatar.with_size(128).read()
            except (discord.HTTPException,OSError):log.debug("Trainer avatar unavailable for main menu",exc_info=True)
        try:
            image=await self.renderer.main_menu(trainer,conf,style,avatar_data=avatar_data);embed.set_image(url="attachment://pokemon-menu.png")
            return embed,[discord.File(image,filename="pokemon-menu.png")]
        except RenderError:
            log.exception("Pokemon main-menu rendering failed");return embed,[]

    async def show_main_menu_page(self,interaction,page):
        await interaction.response.defer()
        page=menu_page(page);conf=await self.config.user(interaction.user).all()
        embed,files=await self.rendered_main_menu(interaction.user,conf,page=page)
        await interaction.edit_original_response(content=None,embed=embed,attachments=files,view=MainMenuView(self,interaction.user.id,page=page))

    def command_directory(self,user_id,page=0):
        commands_list=sorted((command for command in self.pokemon.walk_commands() if not command.hidden),key=lambda command:command.qualified_name)
        pages=max(1,(len(commands_list)+5)//6);page=max(0,min(pages-1,int(page)))
        embed=discord.Embed(title='Pokemon Command Guide',color=discord.Color.green())
        for command in commands_list[page*6:(page+1)*6]:
            name=command.qualified_name.replace('pokemon ','poke ',1)
            signature=command.signature
            embed.add_field(name=f'{name} {signature}'.strip()[:256],value=(command.help or 'Use help for this command.').strip().splitlines()[0],inline=False)
        embed.set_footer(text=f'Commands {page+1}/{pages} · Use help poke <command> for details and examples.')
        return embed,CommandDirectoryView(self,user_id,page,pages)

    @staticmethod
    def accomplishments_embed(user,conf):
        totals=achievement_totals(conf);claimed=set(conf.get("achievement_rewards",[]));trainer=getattr(user,"display_name","Trainer")
        embed=discord.Embed(title=f"{trainer}'s Accomplishments",color=discord.Color.gold())
        for key,label,rewards in (("collection","Unique collection",COLLECTION_REWARDS),("victories","Victories",VICTORY_REWARDS),("encounters","Completed encounters",ENCOUNTER_REWARDS)):
            total=totals[key];next_goal=next(((target,reward) for target,reward in rewards.items() if total<target),None)
            value="All milestones complete." if next_goal is None else f"**{total}/{next_goal[0]}** · Next: {reward_summary(next_goal[1])}"
            earned=sum(1 for target in rewards if f"{key}:{target}" in claimed);embed.add_field(name=label,value=f"{value}\nClaimed: {earned}/{len(rewards)}",inline=False)
        lines=[]
        for pokemon_type,total in sorted(totals["types"].items(),key=lambda item:(-item[1],item[0])):
            next_goal=next(((target,reward) for target,reward in TYPE_REWARDS.items() if total<target),None)
            lines.append(f"**{pokemon_type.title()}** {total}/{next_goal[0]} · {reward_summary(next_goal[1])}" if next_goal else f"**{pokemon_type.title()}** complete")
        embed.add_field(name="Type specialists",value="\n".join(lines) or "Catch Pokemon to begin type-specialist goals.",inline=False);embed.set_footer(text="Rewards are granted automatically when a battle settles.")
        return embed

    @staticmethod
    def research_embed(conf):
        totals=achievement_totals(conf);state=conf.get("daily_research",{});baseline=state.get("baseline",{});claimed=set(state.get("claimed",[]))
        embed=discord.Embed(title="Professor Research · Daily Tasks",description="Complete these before the next UTC day. Rewards are delivered automatically.",color=discord.Color.green())
        for key,target,reward,label in DAILY_RESEARCH_TASKS:
            progress=min(target,max(0,totals[key]-int(baseline.get(key,0))));done=key in claimed;embed.add_field(name=("✅ " if done else "")+label,value=f"**{progress}/{target}** · {reward_summary(reward)}",inline=False)
        embed.set_footer(text=f"Resets daily at 00:00 UTC · {len(claimed)}/{len(DAILY_RESEARCH_TASKS)} complete");return embed

    async def open_menu_section(self,interaction,section,page=0):
        user=interaction.user
        if section=="style":
            await interaction.response.defer()
            async with self.lock(("user",user.id)):
                conf=await self.config.user(user).all();conf["menu_style"]="modern" if conf.get("menu_style","retro")=="retro" else "retro";await self.config.user(user).set(conf)
            embed,files=await self.rendered_main_menu(user,conf,page=page);await interaction.edit_original_response(embed=embed,attachments=files,view=MainMenuView(self,user.id,page=page));return
        if section=="commands":
            embed,view=self.command_directory(user.id);await interaction.response.send_message(embed=embed,view=view,ephemeral=True);return
        conf=await self.config.user(user).all()
        if section=="party":
            owned={p["instance_id"]:p for p in conf.get("collection",[])};party=[OwnedPokemon.from_raw(owned[key]) for key in conf.get("party",[]) if key in owned];lines=[]
            for slot,item in enumerate(party,1):
                maximum=pokemon_max_hp(item);current=maximum if item.current_hp is None else item.current_hp;lines.append(f"{slot}. {item.nickname or SPECIES[item.species_id].name} · Lv. {item.level} · HP {current}/{maximum}")
            trainer=getattr(user,"display_name","Trainer");embed=discord.Embed(title=f"{trainer}’s Party",description="\n".join(lines) or "Empty",color=discord.Color.gold())
            avatar=getattr(getattr(user,"display_avatar",None),"url",None)
            if avatar:embed.set_thumbnail(url=avatar)
            try:image=await self.renderer.party_card(party,trainer);embed.set_image(url="attachment://party.png");files=[discord.File(image,filename="party.png")]
            except RenderError:files=[]
            await interaction.response.send_message(embed=embed,files=files,ephemeral=True);return
        if section=="collection":
            embed,files,page,pages,items=await self.rendered_collection(user,1);await interaction.response.send_message(embed=embed,files=files,view=CollectionBrowserView(self,user.id,page,pages,items,"name_asc"),ephemeral=True);return
        if section=="pokedex":
            session=PokedexSession(user_id=user.id,seen={int(x) for x in conf.get("pokedex_seen",[])},caught={int(x) for x in conf.get("pokedex_caught",[])},style=await self.selected_pokedex_style(user),stats=migrated_pokedex_stats(conf));view=PokedexView(self,session)
            embed,files=await self.pokedex_card(session)
            await interaction.response.send_message(embed=embed,files=files,view=view,ephemeral=True);view.message=await interaction.original_response();return
        if section=="bag":
            embed,files=await self.rendered_bag(user,conf)
            await interaction.response.send_message(embed=embed,files=files,view=FieldBagView(self,user.id,conf),ephemeral=True)
            return
        if section=="research":
            async with self.lock(("user",user.id)):
                conf=await self.config.user(user).all();self.ensure_daily_research(conf);await self.config.user(user).set(conf)
            await interaction.response.send_message(embed=self.research_embed(conf),ephemeral=True);return
        if section=="profile":
            embed,files=await self.rendered_trainer_card(user,conf);await interaction.response.send_message(embed=embed,files=files,ephemeral=True);return
        if section=="achievements":await interaction.response.send_message(embed=self.accomplishments_embed(user,conf),ephemeral=True);return
        if section=="league":
            route=next((key for key,value in conf.get("league",{}).items() if value.get("active")),gym_region(conf))
            if route not in LEAGUE_ROUTES:
                await interaction.response.send_message("This region’s Gyms are available; its League is a later stage. Use poke league kanto or johto for completed League routes.",ephemeral=True);return
            embed,files,view=self.rendered_league_status(user,conf,route)
            await interaction.response.send_message(embed=embed,files=files,view=view,ephemeral=True);return
        if section=="daycare":await interaction.response.send_message(embed=await self.daycare_status_embed(user),ephemeral=True);return
        if section=="gym":
            embed, files, view = await self.gym_status_card(user, conf, guild=interaction.guild)
            await interaction.response.send_message(embed=embed, files=files, view=view, ephemeral=True)
            return
        if section=="trade":
            await interaction.response.send_message("Start an interactive trade with `poke trade`, or use `poke trade @trainer <your collection number> <their collection number>` for an exact numbered offer. Use `poke trade collection @trainer` to view their collection numbers.",ephemeral=True);return
        if section=="mart":
            if interaction.guild is None:await interaction.response.send_message("The Poke Mart is available inside a server.",ephemeral=True);return
            embed,files,view=await self.rendered_mart(user,interaction.guild)
            await interaction.response.send_message(embed=embed,files=files,view=view,ephemeral=True);return
        await interaction.response.send_message("That menu option is unavailable.",ephemeral=True)

    async def send_progression(self,interaction,battle):
        events=battle.progression_events or [{"instance_id":battle.player.instance_id,"evolved_from":battle.evolved_from,"learned_moves":battle.learned_moves,"pending_moves":battle.pending_moves}]
        party={pokemon.instance_id:pokemon for pokemon in battle.party}
        for event in events:
            pokemon=party.get(event.get("instance_id"))
            if not pokemon:continue
            if event.get("evolved_from"):
                embed,files=await self.rendered_progression(pokemon,evolved_from=event["evolved_from"],style=battle.battle_style)
                await interaction.followup.send(embed=embed,files=files)
            for move in event.get("learned_moves",[]):
                embed,files=await self.rendered_progression(pokemon,move_key=move,style=battle.battle_style)
                await interaction.followup.send(embed=embed,files=files)
            pending=event.get("pending_moves",[])
            if pending:
                move=pending[0];embed,files=await self.rendered_progression(pokemon,move_key=move,pending=True,style=battle.battle_style)
                await interaction.followup.send(embed=embed,files=files,view=MoveLearnView(self,battle.user_id,pokemon,move))

    async def resolve_move_choice(self,interaction,identity,new_move,forgotten):
        async with self.lock(("user",interaction.user.id)):
            conf=await self.config.user(interaction.user).all();raw=next((item for item in conf.get("collection",[]) if item.get("instance_id")==identity),None)
            if not raw:
                await interaction.response.send_message("That Pokemon is no longer in your collection.",ephemeral=True);return
            if self.trainer_in_active_battle(interaction.user.id):
                await interaction.response.send_message("Finish your active battle before changing moves.",ephemeral=True);return
            if raw.get("in_daycare") or self.trade_reserved(await self.config.trades(),identity):
                await interaction.response.send_message("That Pokemon is reserved at Day Care or in a trade or gift.",ephemeral=True);return
            pokemon=OwnedPokemon.from_raw(raw)
            if new_move not in pokemon.pending_moves:
                await interaction.response.send_message("That move choice is no longer pending.",ephemeral=True);return
            learned=forgotten in pokemon.moves if forgotten else False
            tuition=pokemon.pending_sources.get(new_move)
            if learned and tuition:
                items=conf.setdefault("items",{})
                if int(items.get(tuition,0))<1:
                    await interaction.response.send_message("The required teaching item is no longer in your Bag. Restore it or give up learning this move.",ephemeral=True);return
                if not tuition.startswith("hm_"):items[tuition]=int(items[tuition])-1
            if learned:
                known=list(pokemon.moves);index=known.index(forgotten);known[index]=new_move;pokemon.moves=tuple(known)
                pokemon.move_pp.pop(forgotten,None);pokemon.move_pp[new_move]=MOVES[new_move].pp
            evolved_from = None
            rule = MOVE_EVOLUTIONS.get(pokemon.species_id)
            if learned and not tuition and rule and rule["move"] == new_move:
                target = level_evolution(pokemon)
                if target:
                    evolved_from = pokemon.evolve_on_level(target)
                    register_owned_species(conf, pokemon.raw())
            pokemon.pending_moves.remove(new_move);pokemon.pending_sources.pop(new_move,None)
            conf["collection"]=[pokemon.raw() if item.get("instance_id")==identity else item for item in conf["collection"]]
            await self.config.user(interaction.user).set(conf)
        if evolved_from:
            embed, files = await self.rendered_progression(pokemon, evolved_from=evolved_from,style=conf.get("battle_style"))
            await interaction.response.edit_message(embed=embed, attachments=files, view=None)
            if pokemon.pending_moves:
                next_move = pokemon.pending_moves[0]
                embed, files = await self.rendered_progression(pokemon, move_key=next_move, pending=True,style=conf.get("battle_style"))
                await interaction.followup.send(embed=embed, files=files, view=MoveLearnView(self, interaction.user.id, pokemon, next_move))
            return
        if pokemon.pending_moves:
            next_move=pokemon.pending_moves[0];embed,files=await self.rendered_progression(pokemon,move_key=next_move,pending=True,style=conf.get("battle_style"))
            await interaction.response.edit_message(embed=embed,attachments=files,view=MoveLearnView(self,interaction.user.id,pokemon,next_move));return
        if learned:
            embed,files=await self.rendered_progression(pokemon,move_key=new_move,style=conf.get("battle_style"))
            await interaction.response.edit_message(embed=embed,attachments=files,view=None)
        else:
            embed=discord.Embed(title=f"{SPECIES[pokemon.species_id].name} did not learn {MOVES[new_move].name}.",color=discord.Color.gold())
            await interaction.response.edit_message(embed=embed,attachments=[],view=None)

    @staticmethod
    def gym_leader_attachment(gym):
        key=gym_portrait_key(gym) if gym else None;path=gym_leader_path(key) if key else None
        if path is None:return None,[]
        filename=f"gym-leader-{gym.key}.png"
        return f"attachment://{filename}",[discord.File(io.BytesIO(gym_leader_image(key)),filename=filename)]

    @staticmethod
    def move_label(key):return MOVES[key].name[:80]
    def battle_embed(self,b):
        active=b.victory_player() if b.state=="won" else b.player;player=SPECIES[active.species_id];wild=SPECIES[b.wild_species_id];wild_name=("Shiny " if b.wild_shiny else "")+wild.name
        gym=TRAINERS.get(b.gym_key) if b.battle_kind=="gym" else None
        if b.state!="active":
            trainer=" ".join(str(b.trainer_name or "Trainer").split())[:24] or "Trainer"
            if b.state=="caught":title=f"Gotcha! {wild_name} was caught by {trainer}!"
            elif b.state=="won":title=f"{trainer} defeated {getattr(gym,'title','Gym Leader')} {gym.leader}!" if gym else f"{trainer} defeated {wild_name}!"
            elif b.state=="lost":title=f"{getattr(gym,'title','Gym Leader')} {gym.leader} defeated {trainer}!" if gym else f"{wild_name} escaped from {trainer}!"
            elif b.state=="ran":title=f"{wild_name} escaped!" if b.escape_reason else f"{trainer} got away safely!"
            else:title=f"{wild_name} escaped from {trainer}!"
            e=discord.Embed(title=title,description=b.result or b.last_action,color=discord.Color.gold())
            if b.state in {"ran","lost"}:return e
            if self.archive_sprites is None:e.set_thumbnail(url=sprite(wild.id,shiny=b.wild_shiny))
            if b.state=="caught":
                details = f"{wild_name} · Lv. {b.wild_level}\nCaught: **{max(1,int(b.caught_count))}**"
                if b.collection_usage:
                    details += f"\nCollection: **{b.collection_usage}**"
                e.add_field(name="Caught Pokemon",value=details,inline=True)
            active_hp=b.player_hp if active.instance_id==b.player.instance_id else int(b.party_hp.get(active.instance_id,b.max_hp(active)))
            e.add_field(name=f"{player.name} HP",value=f"{active_hp}/{b.max_hp(active)}",inline=True)
            needed=experience_to_next(active.species_id,active.level)
            e.add_field(name="Experience",value="MAX" if not needed else f"{active.experience}/{needed} XP",inline=True)
            return e
        title=f"{getattr(gym,'title','Gym Leader')} {gym.leader} · {wild.name} Lv. {b.wild_level} · Pokemon {b.opponent_index+1}/{b.opponent_total}" if gym else f"Wild {wild_name} · Lv. {b.wild_level}"
        e=discord.Embed(title=title,description=b.result or b.last_action or f"Turn {b.turn}",color=discord.Color.gold() if gym else discord.Color.blurple())
        if self.archive_sprites is None:e.set_thumbnail(url=sprite(wild.id,shiny=b.wild_shiny))
        e.add_field(name=f"{wild_name} HP",value=f"{b.wild_hp}/{b.wild_max_hp}",inline=True)
        e.add_field(name=f"{player.name} HP",value=f"{b.player_hp}/{b.max_hp(b.player)}",inline=True)
        e.add_field(name="Moves",value=" · ".join(f"{n+1}. {MOVES[k].name} ({b.effect_pp(True).get(k,MOVES[k].pp)} PP)" for n,k in enumerate(b.effect_moves(True))),inline=False)
        needed=experience_to_next(b.player.species_id,b.player.level)
        e.add_field(name="Experience",value="MAX" if not needed else f"{b.player.experience}/{needed} XP",inline=True)
        if b.effect_summary():e.add_field(name="Field effects",value=b.effect_summary(),inline=False)
        e.set_footer(text="Choose Pokemon to switch before continuing." if b.needs_switch else "Defeat the opposing trainer; use medicine, switch Pokemon, or forfeit." if gym else "Defeat it for XP, catch it from Bag, switch Pokemon, or run.")
        return e
    async def refresh_battle_interaction(self,interaction,battle):
        """Publish authoritative text promptly when the scene render is slow."""
        render=asyncio.create_task(self.rendered_battle(battle))
        try:
            ready,_=await asyncio.wait({render},timeout=BATTLE_RENDER_GRACE)
            view=None if battle.state!="active" else BattleView(self,battle.encounter_id)
            if ready:
                embed,files=render.result()
                await interaction.edit_original_response(embed=embed,attachments=files,view=view)
            else:
                # Retire the previous turn's image instead of showing stale health.
                await interaction.edit_original_response(embed=self.battle_embed(battle),attachments=[],view=view)
                try:embed,files=await asyncio.wait_for(render,timeout=BATTLE_RENDER_LIMIT)
                except asyncio.TimeoutError:
                    # The saved text/controls already describe the current turn. Do
                    # not hold the action locks or delay follow-up notices for art.
                    log.debug("Battle artwork exceeded its delivery deadline")
                    return
                await interaction.edit_original_response(embed=embed,attachments=files)
        finally:
            if not render.done():render.cancel()
            await asyncio.gather(render,return_exceptions=True)

    @battle_input
    async def battle_action(self,i,eid,action):
        battle=self.battles.get(eid)
        if not battle:
            await i.followup.send("This battle is unavailable.",ephemeral=True);return
        async with self.lock(("battle",eid)), self.lock(("user",battle.user_id)):
            battle=self.battles.get(eid)
            if not battle:
                await i.followup.send("This battle is unavailable.",ephemeral=True);return
            try:action(battle)
            except (BattleError,IndexError,AttributeError) as e:await i.followup.send(str(e),ephemeral=True);return
            done=battle.state!="active"
            if done:await self.sync_battle_player(battle)
            await self.save_battle(battle)
            if done:await self.clear_guild(battle.guild_id,eid)
            await self.refresh_battle_interaction(i,battle)
            await self.mark_encounter_message_synced(eid)
            if done:await self.send_progression(i,battle)
    @staticmethod
    def apply_battle_party(conf,battle):
        battle.ability_after_battle()
        battle.party_hp[battle.player.instance_id]=battle.player_hp
        battle.party_status[battle.player.instance_id]=battle.player_status
        battle.party_status_turns[battle.player.instance_id]=battle.player_status_turns
        updates={}
        for item in battle.party:
            item.current_hp=max(0,min(pokemon_max_hp(item),int(battle.party_hp.get(item.instance_id,pokemon_max_hp(item)))))
            item.status=battle.party_status.get(item.instance_id,"")
            item.status_turns=battle.party_status_turns.get(item.instance_id,0)
            updates[item.instance_id]=battle.persistent_party_raw(item)
        updates[battle.player.instance_id]=battle.persistent_party_raw(battle.player)
        for raw in conf["collection"]:
            if raw["instance_id"] in updates:
                if raw["species_id"] != updates[raw["instance_id"]]["species_id"]:
                    register_owned_species(conf, updates[raw["instance_id"]])
                for key in ("in_daycare","in_league"):updates[raw["instance_id"]][key]=bool(raw.get(key,False))
        conf["collection"]=[updates.get(raw["instance_id"],raw) for raw in conf["collection"]]

    @staticmethod
    def pokedex_stat(conf,species_id):
        stats=conf.setdefault("pokedex_stats",{});entry=stats.setdefault(str(int(species_id)),{})
        for field in ("seen","battled","defeated","caught","escaped"):entry[field]=max(0,int(entry.get(field,0)))
        return entry

    @staticmethod
    def grant_achievement_rewards(conf):
        claimed=set(conf.setdefault("achievement_rewards",[]));awarded=[];totals=achievement_totals(conf)
        groups=(("collection",totals["collection"],COLLECTION_REWARDS),("victories",totals["victories"],VICTORY_REWARDS),("encounters",totals["encounters"],ENCOUNTER_REWARDS))
        for group,total,rewards in groups:
            for target,reward in rewards.items():
                key=f"{group}:{target}"
                if total<target or key in claimed:continue
                claimed.add(key);awarded.append(f"{group.title()} goal {target}: "+", ".join(grant_supply_items(conf,reward)))
        for pokemon_type,total in sorted(totals["types"].items()):
            for target,reward in TYPE_REWARDS.items():
                key=f"type:{pokemon_type}:{target}"
                if total<target or key in claimed:continue
                claimed.add(key);awarded.append(f"{pokemon_type.title()} specialist {target}: "+", ".join(grant_supply_items(conf,reward)))
        conf["achievement_rewards"]=sorted(claimed)
        return awarded

    @staticmethod
    def ensure_daily_research(conf,now=None):
        now=now or datetime.now(timezone.utc);day=now.date().isoformat();state=conf.get("daily_research",{})
        if state.get("date")!=day:
            totals=achievement_totals(conf)
            state={"date":day,"baseline":{key:totals[key] for key in ("encounters","victories","catches")},"claimed":[]}
            conf["daily_research"]=state
        return state

    @classmethod
    def grant_daily_research(cls,conf,now=None):
        state=cls.ensure_daily_research(conf,now);totals=achievement_totals(conf);claimed=set(state.get("claimed",[]));awarded=[]
        baseline=state.get("baseline",{})
        for key,target,reward,label in DAILY_RESEARCH_TASKS:
            progress=max(0,totals[key]-int(baseline.get(key,0)))
            if progress<target or key in claimed:continue
            claimed.add(key);awarded.append(f"Research - {label}: "+", ".join(grant_supply_items(conf,reward)))
        state["claimed"]=sorted(claimed);conf["daily_research"]=state
        return awarded

    def record_battle_result(self,conf,battle):
        key=str(battle.encounter_id);recorded=list(conf.setdefault("recorded_battles",[]))
        if key in recorded:return []
        self.ensure_daily_research(conf)
        if battle.battle_kind=="gym" and battle.opponent_party:
            seen_indices=list(dict.fromkeys([*battle.effects.get("seen_opponents",list(range(battle.opponent_index+1))),battle.opponent_index]))
            encountered=[battle.opponent_party[index] for index in seen_indices]
            for index,raw in enumerate(encountered):
                species_id=int(raw["species_id"]);entry=self.pokedex_stat(conf,species_id);entry["battled"]+=1
                if index:entry["seen"]+=1
                seen={int(value) for value in conf.get("pokedex_seen",[])};seen.add(species_id);conf["pokedex_seen"]=sorted(seen)
            for species_id in battle.opponents_defeated:self.pokedex_stat(conf,species_id)["defeated"]+=1
        else:
            entry=self.pokedex_stat(conf,battle.wild_species_id);entry["battled"]+=1
            if battle.state=="won":entry["defeated"]+=1
            elif battle.state=="caught":entry["caught"]+=1
            elif battle.state in {"lost","ran","expired"}:entry["escaped"]+=1
        recorded.append(key);conf["recorded_battles"]=recorded[-500:]
        rewards = []
        for shell in battle.effects.get("shedinja", []):
            if (len(conf["party"]) >= PARTY_SIZE or len(conf["collection"]) >= battle.effects.get("collection_capacity", MAX_COLLECTION)
                    or self.ball_inventory(conf, "poke_ball") < 1):
                break
            if any(member["instance_id"] == shell["instance_id"] for member in conf["collection"]):
                continue
            self.consume_ball(conf, "poke_ball")
            conf["collection"].append(dict(shell))
            conf["party"].append(shell["instance_id"])
            register_owned_species(conf, shell)
            rewards.append("Shedinja joined your party in a Poké Ball")
        rewards += self.grant_achievement_rewards(conf)+self.grant_daily_research(conf)+advance_daycare(conf,battle)
        league_message=settle_league(conf,battle)
        if league_message:rewards.append(league_message)
        if battle.state in {"won","caught"} and battle.effects.get("pay_day"):
            credit=max(0,int(battle.effects["pay_day"]));conf["pay_day_credit"]=max(0,int(conf.get("pay_day_credit",0)))+credit
            rewards.append(f"Pay Day: {credit:,} credit for the Poke Mart")
        return rewards

    async def sync_battle_player(self,battle):
        battle.ability_after_battle()
        conf=await self.config.user_from_id(battle.user_id).all()
        if str(battle.encounter_id) in conf.get("recorded_battles",[]):return
        self.apply_battle_party(conf,battle)
        rewards=self.record_battle_result(conf,battle);gym=GYMS.get(battle.gym_key) if battle.battle_kind=="gym" else None
        if gym and battle.state=="won":
            battle.result=(battle.result or "Victory!")+f" Gym Leader {gym.leader} was defeated."
            previous_region=story_region(conf)
            badges=earned_badges(conf.get("badges",[]))
            if gym.key not in badges:
                badges.append(gym.key)
                battle.result+=f" Earned the {gym.badge}!"
            conf["badges"]=badges
            frontier=story_region(conf)
            if frontier != previous_region:
                battle.result+=f" {frontier.title()} Gyms and Mart stock unlocked!"
        if rewards:battle.result=(battle.result or "")+" Reward: "+"; ".join(rewards)+"."
        await self.config.user_from_id(battle.user_id).set(conf)
    @staticmethod
    def ball_inventory(conf,ball_key):
        if ball_key=="poke_ball":return int(conf.get("balls",0))
        return int(conf.get("items",{}).get(ball_key,0))

    @staticmethod
    def consume_ball(conf,ball_key):
        if ball_key=="poke_ball":conf["balls"]=int(conf.get("balls",0))-1
        else:
            items=conf.setdefault("items",{});items[ball_key]=int(items.get(ball_key,0))-1

    @battle_input
    async def open_battle_bag(self,interaction,eid):
        battle=self.battles.get(eid)
        if not battle or battle.state!="active":
            await interaction.followup.send("This battle is unavailable.",ephemeral=True);return
        conf=await self.config.user(interaction.user).all();items=conf.get("items",{})
        inventory={"balls":int(conf.get("balls",0)),"great_ball":int(items.get("great_ball",0)),"ultra_ball":int(items.get("ultra_ball",0)),"potion":int(items.get("potion",0)),"revive":int(items.get("revive",0))}
        await interaction.edit_original_response(view=BagView(self,eid,inventory))

    @battle_input
    async def open_battle_medicine(self,interaction,eid,item_key):
        battle=self.battles.get(eid)
        if not battle or battle.state!="active":await interaction.followup.send("This battle is unavailable.",ephemeral=True);return
        if battle.needs_switch:await interaction.followup.send("Switch Pokemon first.",ephemeral=True);return
        conf=await self.config.user(interaction.user).all()
        if int(conf.get("items",{}).get(item_key,0))<1:await interaction.followup.send(f"You have no {item_key.title()}s.",ephemeral=True);return
        eligible=[]
        for pokemon in battle.party[:6]:
            hp=int(battle.party_hp.get(pokemon.instance_id,0));maximum=battle.max_hp(pokemon)
            if (item_key=="potion" and 0<hp<maximum) or (item_key=="revive" and hp<=0):eligible.append(pokemon)
        if not eligible:
            message="No conscious Pokemon needs healing." if item_key=="potion" else "No Pokemon has fainted."
            await interaction.followup.send(message,ephemeral=True);return
        await interaction.edit_original_response(view=MedicineView(self,eid,item_key))

    @battle_input
    async def use_battle_item(self,interaction,eid,item_key,index):
        battle=self.battles.get(eid)
        if not battle:await interaction.followup.send("This battle is unavailable.",ephemeral=True);return
        async with self.lock(("battle",eid)),self.lock(("user",battle.user_id)):
            battle=self.battles.get(eid)
            if not battle or battle.state!="active":await interaction.followup.send("This encounter is over.",ephemeral=True);return
            if battle.needs_switch:await interaction.followup.send("Switch Pokemon first.",ephemeral=True);return
            if item_key not in {"potion","revive"} or not 0<=index<len(battle.party):await interaction.followup.send("That item choice is unavailable.",ephemeral=True);return
            conf=await self.config.user(interaction.user).all();items=conf.setdefault("items",{})
            if int(items.get(item_key,0))<1:await interaction.followup.send(f"You have no {item_key.title()}s.",ephemeral=True);return
            pokemon=battle.party[index];maximum=battle.max_hp(pokemon);current=int(battle.party_hp.get(pokemon.instance_id,0))
            if item_key=="potion":
                if current<=0 or current>=maximum:await interaction.followup.send("That Pokemon cannot use a Potion now.",ephemeral=True);return
                healed=min(20,maximum-current);battle.party_hp[pokemon.instance_id]=current+healed;line=f"Used a Potion on {SPECIES[pokemon.species_id].name}. Restored {healed} HP."
            else:
                if current>0:await interaction.followup.send("That Pokemon has not fainted.",ephemeral=True);return
                restored=max(1,maximum//2);battle.party_hp[pokemon.instance_id]=restored;battle.party_status[pokemon.instance_id]="";battle.party_status_turns[pokemon.instance_id]=0;line=f"Used a Revive on {SPECIES[pokemon.species_id].name}. Restored {restored} HP."
            if pokemon.instance_id==battle.player.instance_id:
                battle.player_hp=battle.party_hp[pokemon.instance_id];battle.player_status=battle.party_status.get(pokemon.instance_id,"");battle.player_status_turns=battle.party_status_turns.get(pokemon.instance_id,0)
            items[item_key]=int(items.get(item_key,0))-1;battle._wild_response();battle.last_action=f"{line} {battle.last_action}";battle._record(f"item:{item_key}:{pokemon.instance_id}")
            done=battle.state!="active"
            if done:
                rewards=self.record_battle_result(conf,battle)
                if rewards:battle.result=(battle.result or "")+" Reward: "+"; ".join(rewards)+"."
            self.apply_battle_party(conf,battle);conf["items"]=items;await self.config.user(interaction.user).set(conf);await self.save_battle(battle)
            if done:await self.clear_guild(battle.guild_id,eid)
            await self.refresh_battle_interaction(interaction,battle)
            await self.mark_encounter_message_synced(eid)

    @battle_input
    async def throw_ball(self,i,eid,ball_key="poke_ball"):
        battle=self.battles.get(eid)
        if not battle:
            await i.followup.send("This battle is unavailable.",ephemeral=True);return
        async with self.lock(("battle",eid)), self.lock(("user",battle.user_id)):
            battle=self.battles.get(eid)
            if not battle:
                await i.followup.send("This battle is unavailable.",ephemeral=True);return
            if battle.state!="active" or battle.needs_switch:
                await i.followup.send("Switch Pokemon first." if battle.needs_switch else "This encounter is over.",ephemeral=True);return
            if battle.battle_kind=="gym":
                await i.followup.send("Poke Balls cannot be used in a trainer battle.",ephemeral=True);return
            policy=await self.config.all();eligible=await self.is_vip(i.user.id,policy);capacity=VIP_MAX_COLLECTION if eligible else MAX_COLLECTION
            conf=await self.config.user(i.user).all();self.apply_vip_monthly(conf,eligible,vip_pack_values(policy.get("vip_monthly_pack")));tx_key=f"{eid}:{battle.rolls}";tx=conf["transactions"].get(tx_key,{})
            ball_names={"poke_ball":"Poke Balls","great_ball":"Great Balls","ultra_ball":"Ultra Balls"}
            if ball_key not in ball_names:await i.followup.send("That Poke Ball is unavailable.",ephemeral=True);return
            if self.ball_inventory(conf,ball_key)<1 and not tx.get("ball_charged"):await i.followup.send(f"You have no {ball_names[ball_key]}.",ephemeral=True);return
            if not tx.get("ball_charged"):
                self.consume_ball(conf,ball_key);tx["ball_charged"]=True;tx["ball_key"]=ball_key;conf["transactions"][tx_key]=tx
            first_registration=False
            try:caught=battle.throw_ball(ball_key)
            except BattleError as e:await i.followup.send(str(e),ephemeral=True);return
            if caught:
                self.apply_battle_party(conf,battle)
                identity=f"catch-{battle.user_id}-{eid}";pokemon=battle.caught(identity)
                stored=store_caught_pokemon(conf,pokemon,capacity)
                seen={int(value) for value in conf.get("pokedex_seen",[])}
                caught_ids={int(value) for value in conf.get("pokedex_caught",[])}
                first_registration=first_pokedex_registration(conf,pokemon.species_id)
                if first_registration:battle.result=(battle.result or "")+" New Pokedex entry! This is your first catch of this species."
                seen.add(pokemon.species_id);caught_ids.add(pokemon.species_id)
                conf["pokedex_seen"]=sorted(seen);conf["pokedex_caught"]=sorted(caught_ids)
                rewards=self.record_battle_result(conf,battle)
                battle.caught_count=self.pokedex_stat(conf,pokemon.species_id)["caught"]
                battle.collection_usage = f"{len(conf['collection'])}/{capacity}"
                if rewards:battle.result=(battle.result or "")+" Reward: "+"; ".join(rewards)+"."
                if stored and len(conf["party"])<6 and identity not in conf["party"]:conf["party"].append(identity)
                if not stored:battle.result=(battle.result or "")+f" Collection full at {capacity}; the catch counted toward your records, but the Pokemon was not stored."
                tx["settled"]=True;tx["caught_id"]=identity if stored else None;conf["transactions"][tx_key]=tx
            if battle.state!="active" and not caught:
                rewards=self.record_battle_result(conf,battle)
                if rewards:battle.result=(battle.result or "")+" Reward: "+"; ".join(rewards)+"."
                self.apply_battle_party(conf,battle)
            while len(conf["transactions"])>100:conf["transactions"].pop(next(iter(conf["transactions"])))
            await self.config.user(i.user).set(conf);await self.save_battle(battle)
            if battle.state!="active":await self.clear_guild(battle.guild_id,eid)
            await self.refresh_battle_interaction(i,battle)
            await self.mark_encounter_message_synced(eid)
            if first_registration:
                registration,registration_files=await self.rendered_pokedex_registration(pokemon,battle.trainer_name,len(caught_ids),len(SPECIES))
                await i.followup.send(embed=registration,files=registration_files)
            if battle.state!="active":await self.send_progression(i,battle)
    async def save_battle(self,b):
        seconds=await self.config.guild_from_id(b.guild_id).battle_timeout()
        async with self.lock("encounters"):
            encounters=await self.config.encounters()
            raw=encounters[str(b.encounter_id)]
            raw["battle"]=b.raw()
            raw["state"]="battle" if b.state=="active" else b.state
            raw["message_sync_pending"]=True
            raw.pop("message_sync_attempts",None);raw.pop("message_sync_retry_at",None)
            raw["expires_at"]=(datetime.now(timezone.utc)+timedelta(seconds=seconds)).isoformat()
            encounters[str(b.encounter_id)]=raw
            await self.config.encounters.set(encounters)
    async def clear_guild(self,guild_id,eid):
        conf=self.config.guild_from_id(guild_id)
        if await conf.active_encounter()==eid:await conf.active_encounter.set(None)
    @commands.group(name="pokemon",aliases=["pkmn","poke"],invoke_without_command=True)
    async def pokemon(self,ctx):
        """Play the global Pokemon catching and battle game.

        New trainers can choose a first partner here. Server administration is kept separately under `[p]pokemonset`.
        """
        conf=await self.config.user(ctx.author).all()
        if not conf["starter_chosen"] and not conf["collection"]:
            setup_hint=f"{ctx.clean_prefix}pokemonset";embed,files=await self.rendered_starter_choice(ctx.author,setup_hint=setup_hint)
            embed.add_field(name="How to begin",value="Choose a partner, find a wild encounter, battle it, then use a Poke Ball to catch it.",inline=False)
            await ctx.send(embed=embed,files=files,view=StarterView(self,ctx.author.id,setup_hint=setup_hint))
            return
        embed,files=await self.rendered_main_menu(ctx.author,conf)
        await ctx.send(embed=embed,files=files,view=MainMenuView(self,ctx.author.id))

    @staticmethod
    def starter_embed(user,selected=0,setup_hint=None,*,public_sprite=True):
        starter_ids=STARTERS;sid=starter_ids[int(selected)%len(starter_ids)];species=SPECIES[sid]
        embed=discord.Embed(title=f"Choose {species.name}?",description="Use ◀ and ▶ to view each starter, then press **Choose**. Your first partner can only be selected once.",color=discord.Color.green())
        embed.add_field(name="Starter",value=f"{int(selected)%len(starter_ids)+1} of {len(starter_ids)}",inline=True)
        if public_sprite:embed.set_image(url=sprite(sid))
        trainer=getattr(user,"display_name",getattr(user,"name",str(user)))
        footer=f"Trainer: {trainer}"
        embed.set_footer(text=footer)
        return embed

    async def rendered_starter_choice(self,user,selected=0,setup_hint=None):
        starter_ids=STARTERS;sid=starter_ids[int(selected)%len(starter_ids)]
        embed=self.starter_embed(user,selected,setup_hint,public_sprite=self.archive_sprites is None)
        try:
            image=await self.renderer.starter_choice(sid);embed.set_image(url="attachment://starter-choice.png")
            return embed,[discord.File(image,filename="starter-choice.png")]
        except RenderError:
            log.exception("Starter selection rendering failed")
            return embed,await self.species_media(embed,sid)

    async def grant_starter(self,user,sid):
        async with self.lock(("user",user.id)):
            section=self.config.user(user);conf=await section.all()
            if conf["starter_chosen"] or conf["collection"]:
                return None
            pokemon=OwnedPokemon.create(__import__("uuid").uuid4().hex,sid,1,seed=random.SystemRandom().randrange(1,2**31))
            conf["collection"]=[pokemon.raw()];conf["party"]=[pokemon.instance_id];conf["starter_chosen"]=True;conf["starter_species"]=sid;conf["gym_region"]="kanto";conf["pokedex_seen"]=[sid];conf["pokedex_caught"]=[sid];conf["pokedex_stats"]={str(sid):{"seen":1,"battled":0,"defeated":0,"caught":1,"escaped":0}}
            await section.set(conf)
            return pokemon

    async def rendered_starter(self,pokemon,trainer_name,encounter_id=None):
        species=SPECIES[pokemon.species_id];symbol={"female":"♀","male":"♂","genderless":"—"}.get(pokemon.gender,"?")
        description="Professor Oak entrusted this Pokemon to you. Your journey begins now."
        if encounter_id is not None:description+=" Press **Encounter** again when you are ready to battle."
        embed=discord.Embed(title=f"{trainer_name} received {species.name}!",description=description,color=discord.Color.green())
        embed.add_field(name="Partner",value=f"{species.name} · {symbol} · Lv. {pokemon.level}",inline=False)
        try:
            image=await self.renderer.starter(pokemon,trainer_name);embed.set_image(url="attachment://starter.png")
            return embed,[discord.File(image,filename="starter.png")]
        except RenderError:
            log.exception("Starter reveal rendering failed");return embed,await self.species_media(embed,pokemon.species_id,shiny=pokemon.shiny)

    async def choose_starter(self,interaction,sid,encounter_id=None):
        pokemon=await self.grant_starter(interaction.user,sid)
        if pokemon is None:
            await interaction.response.edit_message(content="You already chose a starter.",embed=None,view=None)
            return
        trainer_name=getattr(interaction.user,"display_name",getattr(interaction.user,"name","Trainer"))
        embed,files=await self.rendered_starter(pokemon,trainer_name,encounter_id)
        await interaction.response.edit_message(content=None,embed=embed,attachments=files,view=None)

    @pokemon.command(name="starter")
    async def starter(self,ctx,choice:str=None):
        """Choose or view your first partner Pokemon."""
        choices={SPECIES[sid].name.casefold():sid for sid in STARTERS}
        if choice is None:
            embed,files=await self.rendered_starter_choice(ctx.author)
            await ctx.send(embed=embed,files=files,view=StarterView(self,ctx.author.id))
            return
        sid=choices.get(choice.casefold())
        if not sid:
            embed,files=await self.rendered_starter_choice(ctx.author)
            await ctx.send("Choose Bulbasaur, Charmander, Squirtle, Chikorita, Cyndaquil, or Totodile.",embed=embed,files=files,view=StarterView(self,ctx.author.id))
            return
        pokemon=await self.grant_starter(ctx.author,sid)
        if pokemon is None:await ctx.send("You already chose a starter.");return
        trainer_name=getattr(ctx.author,"display_name",getattr(ctx.author,"name","Trainer"))
        embed,files=await self.rendered_starter(pokemon,trainer_name);await ctx.send(embed=embed,files=files)

    COLLECTION_SORTS={"name_asc":"A–Z","name_desc":"Z–A","level_desc":"Highest level","level_asc":"Lowest level"}

    @staticmethod
    def sorted_collection(conf,sort="name_asc"):
        def name(raw):return (raw.get("nickname") or SPECIES[raw["species_id"]].name).casefold()
        ordered=sorted(conf.get("collection",[]),key=lambda raw:(name(raw),raw["species_id"],raw["instance_id"]))
        if sort=="name_desc":return list(reversed(ordered))
        if sort=="level_desc":return sorted(ordered,key=lambda raw:-int(raw.get("level",1)))
        if sort=="level_asc":return sorted(ordered,key=lambda raw:int(raw.get("level",1)))
        return ordered

    async def rendered_collection(self,user,page=1,manage=True,sort="name_asc"):
        sort=sort if sort in self.COLLECTION_SORTS else "name_asc"
        conf=await self.config.user(user).all();capacity=await self.vip_capacity(user.id);ordered=self.sorted_collection(conf,sort);total=len(ordered)
        pages=max(1,(total+COLLECTION_PAGE_SIZE-1)//COLLECTION_PAGE_SIZE);page=max(1,min(int(page),pages));start=(page-1)*COLLECTION_PAGE_SIZE
        party_slots={identity:index+1 for index,identity in enumerate(conf.get("party",[])[:6])};raw_items=[dict(raw) for raw in ordered[start:start+COLLECTION_PAGE_SIZE]]
        for raw in raw_items:raw["party_slot"]=party_slots.get(raw.get("instance_id"))
        items=[OwnedPokemon.from_raw(raw) for raw in raw_items]
        numbered=list(enumerate(raw_items,start+1));lines=[]
        for number,raw in numbered:
            species=SPECIES[raw["species_id"]];marker="Shiny " if raw.get("shiny") else ""
            party=f"P{raw['party_slot']} · " if raw.get("party_slot") else ""
            lines.append(f"{number}. {party}{marker}{raw.get('nickname') or species.name} · Lv. {raw['level']}")
        trainer=getattr(user,"display_name",getattr(user,"name",str(user)))
        embed=discord.Embed(title=f"{trainer}'s Collection · {page}/{pages}",description="\n".join(lines) or "Empty",color=discord.Color.gold())
        embed.set_footer(text=f"{total}/{capacity} Pokemon · Sorted {self.COLLECTION_SORTS[sort]}" + (" · Select one below to manage your Pokemon" if manage else " · Use these numbers when proposing a trade"))
        try:
            image=await self.renderer.collection_card(items,page,pages,total,trainer,[raw.get("party_slot") for raw in raw_items]);embed.set_image(url="attachment://collection.png")
            embed.description=None
            files=[discord.File(image,filename="collection.png")]
        except RenderError:
            log.exception("Collection card rendering failed");files=[]
        return embed,files,page,pages,numbered

    @pokemon.group(name="collection",aliases=["box"],invoke_without_command=True)
    async def collection(self,ctx,page:int=1):
        """Browse and manage Pokemon in your global collection."""
        conf=await self.config.user(ctx.author).all()
        if not conf["collection"]:await ctx.send("Choose a starter first.");return
        embed,files,page,pages,items=await self.rendered_collection(ctx.author,page)
        await ctx.send(embed=embed,files=files,view=CollectionBrowserView(self,ctx.author.id,page,pages,items,"name_asc"))

    @collection.command(name="release")
    async def collection_release(self,ctx,number:int):
        """Permanently release one boxed Pokemon after confirmation."""
        conf=await self.config.user(ctx.author).all();ordered=self.sorted_collection(conf)
        if not 1<=number<=len(ordered):await ctx.send("That collection number is unavailable. Check `pokemon collection`.");return
        raw=ordered[number-1];identity=raw["instance_id"];name=raw.get("nickname") or SPECIES[raw["species_id"]].name
        if len(conf.get("collection",[]))<=1:await ctx.send("You must keep at least one Pokemon.");return
        if identity in conf.get("party",[]):await ctx.send(f"Remove **{name}** from your party before releasing it.");return
        trades=await self.config.trades()
        if (raw.get("in_daycare") or raw.get("in_league")) or self.trade_reserved(trades,identity):await ctx.send(f"**{name}** is reserved in a League run, Day Care, or a pending trade or gift.");return
        if self.trainer_in_active_battle(ctx.author.id):await ctx.send("Finish your active battle before releasing a Pokemon.");return
        await ctx.send(f"Release **{name} · Lv.{raw['level']}** permanently? This cannot be undone.",view=ReleasePokemonView(self,ctx.author.id,identity,name))

    async def begin_collection_release(self,interaction,identity,source_message=None,page=None,sort="name_asc"):
        conf=await self.config.user(interaction.user).all();owned={raw.get("instance_id"):raw for raw in conf.get("collection",[])};raw=owned.get(identity)
        if raw is None:await interaction.response.edit_message(content="That Pokemon is no longer available.",view=None);return
        name=raw.get("nickname") or SPECIES[raw["species_id"]].name
        if len(conf.get("collection",[]))<=1:await interaction.response.edit_message(content="You must keep at least one Pokemon.",view=None);return
        if identity in conf.get("party",[]):await interaction.response.edit_message(content=f"Remove **{name}** from your party before releasing it.",view=None);return
        if (raw.get("in_daycare") or raw.get("in_league")) or self.trade_reserved(await self.config.trades(),identity):await interaction.response.edit_message(content=f"**{name}** is reserved in a League run, Day Care, or a pending trade or gift.",view=None);return
        if self.trainer_in_active_battle(interaction.user.id):await interaction.response.edit_message(content="Finish your active battle before releasing a Pokemon.",view=None);return
        await interaction.response.edit_message(content=f"Release **{name} · Lv.{raw['level']}** permanently? This cannot be undone.",view=ReleasePokemonView(self,interaction.user.id,identity,name,source_message,page,sort))

    async def release_collection_pokemon(self,interaction,identity,name,source_message=None,page=None,sort="name_asc"):
        async with self.lock(("user",interaction.user.id)):
            conf=await self.config.user(interaction.user).all();owned={raw.get("instance_id"):raw for raw in conf.get("collection",[])}
            if identity not in owned:await interaction.response.edit_message(content="That Pokemon is no longer available.",view=None);return
            if len(conf.get("collection",[]))<=1 or identity in conf.get("party",[]):await interaction.response.edit_message(content="That Pokemon can no longer be released safely.",view=None);return
            if self.trainer_in_active_battle(interaction.user.id):await interaction.response.send_message("Finish your active battle first.",ephemeral=True);return
            if (owned[identity].get("in_daycare") or owned[identity].get("in_league")) or self.trade_reserved(await self.config.trades(),identity):await interaction.response.send_message("That Pokemon is reserved in a League run, Day Care, or a pending trade or gift.",ephemeral=True);return
            conf["collection"]=[raw for raw in conf["collection"] if raw.get("instance_id")!=identity];await self.config.user(interaction.user).set(conf)
        if page is not None:
            await self.refresh_collection_panel(interaction,page,sort,f"**{name}** was released. The collection slot is now free.")
            return
        await interaction.response.edit_message(content=f"**{name}** was released. The collection slot is now free.",view=None)
        if source_message is not None:
            try:await source_message.delete()
            except (discord.Forbidden,discord.NotFound,discord.HTTPException):pass

    async def refresh_collection_panel(self,interaction,page=1,sort="name_asc",message=None):
        """Refresh the clicked collection panel through its interaction webhook."""
        await interaction.response.defer()
        await interaction.edit_original_response(content=message or "Loading your collection…",embed=None,attachments=[],view=None)
        try:
            embed,files,page,pages,items=await asyncio.wait_for(self.rendered_collection(interaction.user,page,sort=sort),timeout=10)
        except (RenderError,OSError,asyncio.TimeoutError):
            await interaction.edit_original_response(content=(message+"\n" if message else "")+"Collection preview is temporarily unavailable. Use Back to collection to try again.",embed=None,attachments=[],view=CollectionReturnView(self,interaction.user.id,page,sort))
            return
        await interaction.edit_original_response(content=message,embed=embed,attachments=files,view=CollectionBrowserView(self,interaction.user.id,page,pages,items,sort))

    async def collection_party_choice(self,interaction,identity,page=1,sort="name_asc"):
        conf=await self.config.user(interaction.user).all();owned={raw["instance_id"]:raw for raw in conf.get("collection",[])};raw=owned.get(identity)
        if not raw:await interaction.response.send_message("That Pokemon is no longer in your collection.",ephemeral=True);return
        name=raw.get("nickname") or SPECIES[raw["species_id"]].name
        await interaction.response.edit_message(content=f"Manage **{name} · Lv.{raw['level']}**. Choose a party position or release it.",embed=None,attachments=[],view=PartyPlacementView(self,interaction.user.id,identity,list(conf.get("party",[])),owned,page=page,sort=sort,inline=True))

    async def place_collection_pokemon(self,interaction,identity,target=None,source_message=None,page=1,sort="name_asc",inline=False):
        async with self.lock(("user",interaction.user.id)):
            conf=await self.config.user(interaction.user).all();owned={raw["instance_id"]:raw for raw in conf.get("collection",[])}
            if identity not in owned:await interaction.response.edit_message(content="That Pokemon is no longer in your collection.",view=None);return
            if (owned[identity].get("in_daycare") or owned[identity].get("in_league")):
                await interaction.response.send_message("Withdraw that Pokemon from Day Care or finish its League run first.",ephemeral=True);return
            party=[value for value in conf.get("party",[]) if value in owned];name=owned[identity].get("nickname") or SPECIES[owned[identity]["species_id"]].name
            if target==identity:await interaction.response.edit_message(content=f"**{name}** already occupies that slot.",view=None);return
            source=party.index(identity) if identity in party else None
            if target is None:
                if source is not None:await interaction.response.edit_message(content=f"**{name}** is already in your party.",view=None);return
                if len(party)>=6:await interaction.response.edit_message(content="Your party is full. Choose a slot to replace.",view=None);return
                party.append(identity);message=f"Added **{name}** to party slot {len(party)}."
            elif target in party:
                slot=party.index(target)
                displaced=owned[target].get("nickname") or SPECIES[owned[target]["species_id"]].name
                if source is None:party[slot]=identity;message=f"Placed **{name}** in party slot {slot+1}; **{displaced}** returned to the collection."
                else:
                    party[source],party[slot]=party[slot],party[source];message=f"Moved **{name}** to party slot {slot+1}; **{displaced}** moved to slot {source+1}."
            else:await interaction.response.edit_message(content="That party slot is no longer available.",view=None);return
            conf["party"]=party;await self.config.user(interaction.user).set(conf)
        if inline:
            await self.refresh_collection_panel(interaction,page,sort,message)
            return
        if source_message is not None:
            await interaction.response.defer()
            try:
                embed,files,page,pages,items=await self.rendered_collection(interaction.user,page,sort=sort)
                await source_message.edit(content=message,embed=embed,attachments=files,view=CollectionBrowserView(self,interaction.user.id,page,pages,items,sort))
            except (discord.Forbidden,discord.NotFound,discord.HTTPException,OSError,asyncio.TimeoutError):
                message+=" Reopen `pokemon collection` to see your updated party."
            await interaction.edit_original_response(content=message,view=None)
            return
        await interaction.response.edit_message(content=message,view=None)

    @staticmethod
    def trade_embed(record,final=False):
        if record.get("kind")=="gift":
            title="Pokemon gift delivered!" if final else "Pokemon Gift Offer";symbols={"male":"♂","female":"♀","genderless":"—"};lines=[]
            for item in record.get("offered_details",[]):lines.append(f"• **{'Shiny ' if item.get('shiny') else ''}{item['name']} · {symbols.get(item.get('gender'),'?')} · Lv.{item['level']}**")
            description=f"**{record['offerer_name']}** is giving {len(lines)} Pokemon to **{record['recipient_name']}**:\n"+"\n".join(lines)
            if not final:description+="\n\nOnly the receiving trainer can accept. Either trainer can cancel. This gift expires in 15 minutes."
            embed=discord.Embed(title=title,description=description,color=discord.Color.green() if final else discord.Color.gold())
            if final and record.get("evolutions"):embed.add_field(name="Trade Evolution",value="\n".join(evolution_lines(record["evolutions"])),inline=False)
            embed.set_footer(text=f"Gift #{record['trade_id']}");return embed
        title="Trade completed!" if final else "Pokemon Trade Offer"
        symbols={"male":"♂","female":"♀","genderless":"—"};offered=("Shiny " if record.get("offered_shiny") else "")+record["offered_name"];requested=("Shiny " if record.get("requested_shiny") else "")+record["requested_name"]
        description=(f"**{record['offerer_name']}** offers **{offered} · {symbols.get(record.get('offered_gender'),'?')} · Lv.{record['offered_level']}**\n" f"for **{record['recipient_name']}’s {requested} · {symbols.get(record.get('requested_gender'),'?')} · Lv.{record['requested_level']}**")
        if not final:description+="\n\nOnly the receiving trainer can accept. Either trainer can cancel. This offer expires in 15 minutes."
        embed=discord.Embed(title=title,description=description,color=discord.Color.green() if final else discord.Color.gold())
        if final and record.get("evolutions"):embed.add_field(name="Trade Evolution",value="\n".join(evolution_lines(record["evolutions"])),inline=False)
        embed.set_footer(text=f"Trade #{record['trade_id']}");return embed


    @staticmethod
    def trade_lobby_embed(record):
        symbols={"male":"♂","female":"♀","genderless":"—","unknown":"?"}
        embed=discord.Embed(title="Pokemon Trade",description="Choose one Pokemon each, lock both offers, then both trainers must give final approval.",color=discord.Color.gold())
        for side,label,prefix in (("offerer","Trainer 1","offered"),("recipient","Trainer 2","requested")):
            name=record.get(f"{side}_name") or "Waiting for a trainer…";pokemon_name=record.get(f"{prefix}_name")
            choice=(f"**{'Shiny ' if record.get(f'{prefix}_shiny') else ''}{pokemon_name}** · {symbols.get(record.get(f'{prefix}_gender'),'?')} · Lv.{record.get(f'{prefix}_level')}") if pokemon_name else "No Pokemon selected"
            locked=bool(record.get(f"{side}_locked"));confirmed=bool(record.get(f"{side}_confirmed"));status="✅ Final accepted" if confirmed else ("🔒 Offer locked" if locked else "✏️ Offer unlocked")
            embed.add_field(name=f"{label} · {name}",value=f"{choice}\n{status}",inline=True)
        if record.get("offerer_locked") and record.get("recipient_locked"):embed.description="Both offers are locked. Review both Pokemon carefully, then each trainer presses **Final Accept**."
        elif not record.get("recipient_id"):embed.description="Press **Join Trade** to become Trainer 2."
        embed.set_footer(text=f"Trade #{record['trade_id']} · Expires in 15 minutes");return embed

    async def get_trade_lobby(self,trade_id):
        record=(await self.config.trades()).get(str(trade_id))
        return record if record and record.get("state") in {"lobby","review"} else None

    async def refresh_trade_lobby(self,record):
        channel=self.bot.get_channel(int(record.get("channel_id",0)))
        if not channel or not record.get("message_id"):return
        try:message=await channel.fetch_message(int(record["message_id"]));await message.edit(content=None,embed=self.trade_lobby_embed(record),view=TradeLobbyView(self,int(record["trade_id"]),record))
        except (discord.Forbidden,discord.NotFound,discord.HTTPException):pass

    async def join_trade_lobby(self,interaction,trade_id):
        async with self.lock("trades"):
            trades=await self.config.trades();record=trades.get(str(trade_id))
            if not record or record.get("state")!="lobby":await interaction.response.send_message("This trade is no longer open.",ephemeral=True);return
            if record.get("recipient_id"):await interaction.response.send_message("Another trainer already joined this trade.",ephemeral=True);return
            if interaction.user.id==int(record["offerer_id"]):await interaction.response.send_message("Trainer 1 cannot join their own trade.",ephemeral=True);return
            if interaction.user.bot:await interaction.response.send_message("Bots cannot trade Pokemon.",ephemeral=True);return
            if self.trainer_in_active_battle(interaction.user.id):await interaction.response.send_message("Finish your active battle before joining a trade.",ephemeral=True);return
            record["recipient_id"]=interaction.user.id;record["recipient_name"]=interaction.user.display_name;trades[str(trade_id)]=record;await self.config.trades.set(trades)
        await interaction.response.edit_message(content=None,embed=self.trade_lobby_embed(record),view=TradeLobbyView(self,trade_id,record))

    async def show_lobby_collection(self,interaction,trade_id,page=1,edit=False):
        record=await self.get_trade_lobby(trade_id);participants={int(record["offerer_id"]),int(record.get("recipient_id") or 0)} if record else set()
        if not record or interaction.user.id not in participants:await interaction.response.send_message("This trade belongs to other trainers.",ephemeral=True);return
        side="offerer" if interaction.user.id==int(record["offerer_id"]) else "recipient"
        if record.get(f"{side}_locked"):await interaction.response.send_message("Unlock your offer before choosing a different Pokemon.",ephemeral=True);return
        conf=await self.config.user(interaction.user).all();ordered=self.sorted_collection(conf);trades=await self.config.trades();current=record.get("offered_id" if side=="offerer" else "requested_id")
        available=[(index+1,item) for index,item in enumerate(ordered) if not (item.get("in_daycare") or item.get("in_league")) and (item["instance_id"]==current or not self.trade_reserved(trades,item["instance_id"],trade_id))]
        per_page=25;pages=max(1,(len(available)+per_page-1)//per_page);page=max(1,min(page,pages));shown=available[(page-1)*per_page:page*per_page]
        embed=discord.Embed(title=f"Choose your trade Pokemon · Page {page}/{pages}",description="Your selection stays private until you choose it.",color=discord.Color.blurple());view=TradeSelectionView(self,trade_id,interaction.user.id,page,pages,shown)
        if edit:await interaction.response.edit_message(embed=embed,view=view)
        else:await interaction.response.send_message(embed=embed,view=view,ephemeral=True)

    async def select_lobby_pokemon(self,interaction,trade_id,instance_id):
        async with self.lock("trades"),self.lock(("user",interaction.user.id)):
            trades=await self.config.trades();record=trades.get(str(trade_id))
            if not record or record.get("state") not in {"lobby","review"}:await interaction.response.edit_message(content="This trade is no longer available.",embed=None,view=None);return
            if interaction.user.id==int(record["offerer_id"]):side,field="offerer","offered"
            elif interaction.user.id==int(record.get("recipient_id") or 0):side,field="recipient","requested"
            else:await interaction.response.send_message("This trade belongs to other trainers.",ephemeral=True);return
            if record.get(f"{side}_locked"):await interaction.response.send_message("Unlock your offer before changing it.",ephemeral=True);return
            conf=await self.config.user(interaction.user).all();raw=next((item for item in conf.get("collection",[]) if item.get("instance_id")==instance_id),None)
            if not raw or (raw.get("in_daycare") or raw.get("in_league")) or self.trade_reserved(trades,instance_id,trade_id):await interaction.response.edit_message(content="That Pokemon is unavailable for this trade.",embed=None,view=None);return
            record[f"{field}_id"]=instance_id;record[f"{field}_name"]=raw.get("nickname") or SPECIES[raw["species_id"]].name;record[f"{field}_level"]=int(raw["level"]);record[f"{field}_gender"]=raw.get("gender","unknown");record[f"{field}_shiny"]=bool(raw.get("shiny",False))
            record["state"]="lobby";record["offerer_confirmed"]=False;record["recipient_confirmed"]=False;trades[str(trade_id)]=record;await self.config.trades.set(trades)
        await interaction.response.edit_message(content=f"Selected **{record[f'{field}_name']}**. Return to the trade card and lock your offer when ready.",embed=None,view=None);await self.refresh_trade_lobby(record)

    async def toggle_trade_lock(self,interaction,trade_id,side):
        async with self.lock("trades"):
            trades=await self.config.trades();record=trades.get(str(trade_id));expected=record.get(f"{side}_id") if record else None
            if not record or record.get("state") not in {"lobby","review"}:await interaction.response.send_message("This trade is no longer available.",ephemeral=True);return
            if interaction.user.id!=int(expected or 0):await interaction.response.send_message(f"Only {side.title()} can use this lock.",ephemeral=True);return
            selection="offered_id" if side=="offerer" else "requested_id"
            if not record.get(selection):await interaction.response.send_message("Choose a Pokemon before locking your offer.",ephemeral=True);return
            record[f"{side}_locked"]=not bool(record.get(f"{side}_locked"));record["offerer_confirmed"]=False;record["recipient_confirmed"]=False;record["state"]="review" if record.get("offerer_locked") and record.get("recipient_locked") else "lobby";trades[str(trade_id)]=record;await self.config.trades.set(trades)
        await interaction.response.edit_message(content=None,embed=self.trade_lobby_embed(record),view=TradeLobbyView(self,trade_id,record))

    async def final_accept_lobby(self,interaction,trade_id):
        settle=False
        async with self.lock("trades"):
            trades=await self.config.trades();record=trades.get(str(trade_id))
            if not record or record.get("state")!="review":await interaction.response.send_message("Both trainers must lock their offers first.",ephemeral=True);return
            if self.trainer_in_active_battle(int(record["offerer_id"])) or self.trainer_in_active_battle(int(record["recipient_id"])):await interaction.response.send_message("Finish both trainers’ active battles before confirming the trade.",ephemeral=True);return
            if interaction.user.id==int(record["offerer_id"]):side="offerer"
            elif interaction.user.id==int(record.get("recipient_id") or 0):side="recipient"
            else:await interaction.response.send_message("This trade belongs to other trainers.",ephemeral=True);return
            record[f"{side}_confirmed"]=True
            if record.get("offerer_confirmed") and record.get("recipient_confirmed"):record["state"]="offered";settle=True
            trades[str(trade_id)]=record;await self.config.trades.set(trades)
        if settle:await self.accept_trade(interaction,trade_id)
        else:await interaction.response.edit_message(content=None,embed=self.trade_lobby_embed(record),view=TradeLobbyView(self,trade_id,record))

    async def create_trade_lobby(self,ctx,member=None):
        if member and member.id==ctx.author.id:await ctx.send("Choose another trainer to trade with.");return
        if member and member.bot:await ctx.send("Bots cannot own or trade Pokemon.");return
        if self.trainer_in_active_battle(ctx.author.id) or (member and self.trainer_in_active_battle(member.id)):await ctx.send("Finish active battles before opening a trade.");return
        trade_id=int(await self.config.next_trade());await self.config.next_trade.set(trade_id+1);now=datetime.now(timezone.utc)
        record={"trade_id":trade_id,"kind":"lobby","state":"lobby","offerer_id":ctx.author.id,"recipient_id":member.id if member else None,"offerer_name":ctx.author.display_name,"recipient_name":member.display_name if member else None,"offered_id":None,"requested_id":None,"offerer_locked":False,"recipient_locked":False,"offerer_confirmed":False,"recipient_confirmed":False,"created_at":now.isoformat(),"expires_at":(now+timedelta(seconds=TRADE_TIMEOUT_SECONDS)).isoformat(),"guild_id":ctx.guild.id,"channel_id":ctx.channel.id,"message_id":None}
        async with self.lock("trades"):
            trades=await self.config.trades();trades[str(trade_id)]=record;await self.config.trades.set(trades)
        try:message=await ctx.send(content=member.mention if member else None,embed=self.trade_lobby_embed(record),view=TradeLobbyView(self,trade_id,record),allowed_mentions=discord.AllowedMentions(users=True,roles=False,everyone=False))
        except Exception:
            async with self.lock("trades"):
                trades=await self.config.trades();current=trades.get(str(trade_id))
                if current and current.get("state")=="lobby":current["state"]="delivery_failed";trades[str(trade_id)]=current;await self.config.trades.set(trades)
            raise
        async with self.lock("trades"):
            trades=await self.config.trades();current=trades.get(str(trade_id))
            if current and current.get("state")=="lobby":current["message_id"]=message.id;trades[str(trade_id)]=current;await self.config.trades.set(trades)

    @pokemon.group(name="trade",invoke_without_command=True)
    @commands.guild_only()
    async def trade(self,ctx,member:discord.Member=None,your_slot:int=None,their_slot:int=None):
        """Offer an exact Pokemon-for-Pokemon trade."""
        if your_slot is None and their_slot is None:
            await self.create_trade_lobby(ctx,member);return
        if member is None or your_slot is None or their_slot is None:
            await ctx.send("Use `pokemon trade` for an interactive trade, or `pokemon trade @trainer <your number> <their number>` for the numbered shortcut.");return
        if member.id==ctx.author.id:await ctx.send("Choose another trainer to trade with.");return
        if member.bot:await ctx.send("Bots cannot own or trade Pokemon.");return
        first=min(ctx.author.id,member.id);second=max(ctx.author.id,member.id)
        async with self.lock("trades"),self.lock(("user",first)),self.lock(("user",second)):
            if self.trainer_in_active_battle(ctx.author.id) or self.trainer_in_active_battle(member.id):await ctx.send("Finish both trainers’ active battles before creating a trade.");return
            offerer=await self.config.user(ctx.author).all();recipient=await self.config.user(member).all();offered_list=self.sorted_collection(offerer);requested_list=self.sorted_collection(recipient)
            if not 1<=your_slot<=len(offered_list):await ctx.send("Your collection number is unavailable. Check `pokemon collection`.");return
            if not 1<=their_slot<=len(requested_list):await ctx.send(f"{member.display_name}’s collection number is unavailable.");return
            offered=offered_list[your_slot-1];requested=requested_list[their_slot-1];trades=await self.config.trades()
            if offered.get("in_daycare") or offered.get("in_league") or self.trade_reserved(trades,offered["instance_id"]):await ctx.send("Your selected Pokemon is reserved in a League run, Day Care, or another trade.");return
            if requested.get("in_daycare") or requested.get("in_league") or self.trade_reserved(trades,requested["instance_id"]):await ctx.send("Their selected Pokemon is reserved in a League run, Day Care, or another trade.");return
            trade_id=int(await self.config.next_trade());await self.config.next_trade.set(trade_id+1);now=datetime.now(timezone.utc)
            record={"trade_id":trade_id,"state":"offered","offerer_id":ctx.author.id,"recipient_id":member.id,"offerer_name":ctx.author.display_name,"recipient_name":member.display_name,"offered_id":offered["instance_id"],"requested_id":requested["instance_id"],"offered_name":offered.get("nickname") or SPECIES[offered["species_id"]].name,"requested_name":requested.get("nickname") or SPECIES[requested["species_id"]].name,"offered_level":int(offered["level"]),"requested_level":int(requested["level"]),"offered_gender":offered.get("gender","unknown"),"requested_gender":requested.get("gender","unknown"),"offered_shiny":bool(offered.get("shiny",False)),"requested_shiny":bool(requested.get("shiny",False)),"created_at":now.isoformat(),"expires_at":(now+timedelta(seconds=TRADE_TIMEOUT_SECONDS)).isoformat(),"guild_id":ctx.guild.id,"channel_id":ctx.channel.id,"message_id":None}
            trades[str(trade_id)]=record;await self.config.trades.set(trades)
        view=TradeView(self,trade_id,ctx.author.id,member.id)
        try:message=await ctx.send(content=member.mention,embed=self.trade_embed(record),view=view,allowed_mentions=discord.AllowedMentions(users=True,roles=False,everyone=False))
        except Exception:
            async with self.lock("trades"):
                trades=await self.config.trades();current=trades.get(str(trade_id))
                if current and current.get("state")=="offered":current["state"]="delivery_failed";trades[str(trade_id)]=current;await self.config.trades.set(trades)
            raise
        async with self.lock("trades"):
            trades=await self.config.trades();current=trades.get(str(trade_id))
            if current and current.get("state")=="offered":current["message_id"]=message.id;trades[str(trade_id)]=current;await self.config.trades.set(trades)

    @trade.command(name="give",aliases=["gift"])
    async def trade_give(self,ctx,member:discord.Member,*slots:int):
        """Offer one to three Pokemon as a confirmed gift."""
        if member.id==ctx.author.id:await ctx.send("Choose another trainer.");return
        if member.bot:await ctx.send("Bots cannot receive Pokemon.");return
        if not 1<=len(slots)<=3 or len(set(slots))!=len(slots):await ctx.send("Use `pokemon trade give @trainer <number> [number] [number]` with one to three different collection numbers.");return
        first=min(ctx.author.id,member.id);second=max(ctx.author.id,member.id)
        async with self.lock("trades"),self.lock(("user",first)),self.lock(("user",second)):
            if self.trainer_in_active_battle(ctx.author.id) or self.trainer_in_active_battle(member.id):await ctx.send("Finish both trainers’ active battles before creating a gift.");return
            offerer=await self.config.user(ctx.author).all();ordered=self.sorted_collection(offerer)
            if any(slot<1 or slot>len(ordered) for slot in slots):await ctx.send("One of those collection numbers is unavailable. Check `pokemon collection`.");return
            if len(ordered)-len(slots)<1:await ctx.send("You must keep at least one Pokemon.");return
            offered=[ordered[slot-1] for slot in slots];trades=await self.config.trades()
            if any(raw.get("in_daycare") or raw.get("in_league") or self.trade_reserved(trades,raw["instance_id"]) for raw in offered):await ctx.send("One of those Pokemon is reserved in a League run, Day Care, or another trade or gift.");return
            trade_id=int(await self.config.next_trade());await self.config.next_trade.set(trade_id+1);now=datetime.now(timezone.utc);details=[{"name":raw.get("nickname") or SPECIES[raw["species_id"]].name,"level":int(raw["level"]),"gender":raw.get("gender","unknown"),"shiny":bool(raw.get("shiny",False))} for raw in offered]
            record={"trade_id":trade_id,"kind":"gift","state":"offered","offerer_id":ctx.author.id,"recipient_id":member.id,"offerer_name":ctx.author.display_name,"recipient_name":member.display_name,"offered_ids":[raw["instance_id"] for raw in offered],"offered_details":details,"created_at":now.isoformat(),"expires_at":(now+timedelta(seconds=TRADE_TIMEOUT_SECONDS)).isoformat(),"guild_id":ctx.guild.id,"channel_id":ctx.channel.id,"message_id":None};trades[str(trade_id)]=record;await self.config.trades.set(trades)
        view=TradeView(self,trade_id,ctx.author.id,member.id)
        try:message=await ctx.send(content=member.mention,embed=self.trade_embed(record),view=view,allowed_mentions=discord.AllowedMentions(users=True,roles=False,everyone=False))
        except Exception:
            async with self.lock("trades"):
                trades=await self.config.trades();current=trades.get(str(trade_id))
                if current and current.get("state")=="offered":current["state"]="delivery_failed";trades[str(trade_id)]=current;await self.config.trades.set(trades)
            raise
        async with self.lock("trades"):
            trades=await self.config.trades();current=trades.get(str(trade_id))
            if current and current.get("state")=="offered":current["message_id"]=message.id;trades[str(trade_id)]=current;await self.config.trades.set(trades)

    @trade.command(name="collection")
    async def trade_collection(self,ctx,member:discord.Member,page:int=1):
        """View another trainer’s numbered Pokemon for a trade."""
        conf=await self.config.user(member).all()
        if not conf.get("collection"):await ctx.send(f"{member.display_name} has no Pokemon to trade.");return
        embed,files,page,pages,items=await self.rendered_collection(member,page,manage=False)
        await ctx.send(embed=embed,files=files,view=TradeCollectionView(self,ctx.author.id,member,page,pages))

    @trade.command(name="cancel")
    async def trade_cancel(self,ctx,trade_id:int):
        """Cancel one of your pending trade offers."""
        async with self.lock("trades"):
            trades=await self.config.trades();record=trades.get(str(trade_id))
            if not record or record.get("state") not in {"lobby","review","offered"}:await ctx.send("That trade is no longer pending.");return
            if ctx.author.id not in {int(value) for value in (record.get("offerer_id"),record.get("recipient_id")) if value is not None}:await ctx.send("That trade belongs to other trainers.");return
            record["state"]="cancelled";trades[str(trade_id)]=record;await self.config.trades.set(trades)
        await self.close_trade_message(record,f"Trade #{trade_id} was cancelled.");await ctx.send(f"Trade #{trade_id} cancelled.")

    async def accept_trade(self,interaction,trade_id):
        try:record=await self.settle_trade(trade_id)
        except ValueError as exc:await interaction.response.send_message(str(exc),ephemeral=True);return
        except Exception:
            log.exception("Pokemon trade settlement remains pending recovery",extra={"trade_id":trade_id});await interaction.response.send_message("The trade is safely recorded and will finish during recovery. No Pokemon will be rerolled.",ephemeral=True);return
        if not record or record.get("state")!="completed":await interaction.response.edit_message(content="This trade is no longer available.",view=None);return
        await interaction.response.edit_message(content=None,embed=self.trade_embed(record,True),view=None)
        await self.send_trade_evolution_cards(interaction,record)

    async def send_trade_evolution_cards(self,interaction,record):
        events=record.get("evolutions",[])
        if not events:return
        owned = {}
        for user_id in (record["offerer_id"],record["recipient_id"]):
            profile = await self.config.user_from_id(int(user_id)).all()
            for item in profile.get("collection", []):
                owned[item.get("instance_id")] = (item, profile.get("battle_style"))
        for event in events:
            raw, style = owned.get(event.get("instance_id"), (None, None))
            if not raw:continue
            pokemon=OwnedPokemon.from_raw(raw);embed,files=await self.rendered_progression(pokemon,evolved_from=int(event["from"]),style=style)
            try:await interaction.followup.send(embed=embed,files=files)
            except discord.HTTPException:log.exception("Trade evolution card could not be delivered",extra={"trade_id":record.get("trade_id")})

    async def cancel_trade(self,interaction,trade_id):
        async with self.lock("trades"):
            trades=await self.config.trades();record=trades.get(str(trade_id))
            if not record or record.get("state") not in {"lobby","review","offered"}:await interaction.response.edit_message(content="This trade is no longer available.",view=None);return
            if interaction.user.id not in {int(value) for value in (record.get("offerer_id"),record.get("recipient_id")) if value is not None}:await interaction.response.send_message("This trade belongs to other trainers.",ephemeral=True);return
            record["state"]="declined" if interaction.user.id==int(record.get("recipient_id") or 0) else "cancelled";trades[str(trade_id)]=record;await self.config.trades.set(trades)
        action="declined" if record["state"]=="declined" else "cancelled";await interaction.response.edit_message(content=f"Trade #{trade_id} was {action}.",view=None)

    @pokemon.group(name="party",invoke_without_command=True)
    async def party(self,ctx):
        """View the Pokemon in your active party."""
        conf=await self.config.user(ctx.author).all();owned={p["instance_id"]:p for p in conf.get("collection",[])};party=[OwnedPokemon.from_raw(owned[identity]) for identity in conf.get("party",[]) if identity in owned]
        lines=[]
        for slot,item in enumerate(party,1):
            maximum=pokemon_max_hp(item);current=maximum if item.current_hp is None else item.current_hp;name=item.nickname or SPECIES[item.species_id].name
            lines.append(f"{slot}. {name} · Lv. {item.level} · HP {current}/{maximum}")
        trainer=getattr(ctx.author,"display_name",getattr(ctx.author,"name",str(ctx.author)))
        embed=discord.Embed(title=f"{trainer}'s Party",description="\n".join(lines) or "Empty",color=discord.Color.gold())
        avatar=getattr(getattr(ctx.author,"display_avatar",None),"url",None)
        if avatar:embed.set_thumbnail(url=avatar)
        try:
            image=await self.renderer.party_card(party,trainer);embed.set_image(url="attachment://party.png");files=[discord.File(image,filename="party.png")]
        except RenderError:
            log.exception("Party card rendering failed");files=[]
        await ctx.send(embed=embed,files=files)

    @party.command(name="add")
    async def party_add(self,ctx,identifier:str,slot:int=None):
        """Add a caught Pokemon to your active party."""
        async with self.lock(("user",ctx.author.id)):
            conf=await self.config.user(ctx.author).all()
            ordered=self.sorted_collection(conf);matches=[]
            if identifier.isdigit() and 1<=int(identifier)<=len(ordered):matches=[ordered[int(identifier)-1]["instance_id"]]
            else:
                wanted=identifier.casefold();matches=[raw["instance_id"] for raw in ordered if (raw.get("nickname") or SPECIES[raw["species_id"]].name).casefold()==wanted]
            if len(matches)!=1:await ctx.send("Use a collection number or unique Pokemon name.");return
            identity=matches[0]
            if next(raw for raw in ordered if raw["instance_id"]==identity).get("in_daycare"):await ctx.send("Withdraw that Pokemon from Day Care first.");return
            party=[value for value in conf["party"] if value!=identity]
            if slot is None:party.append(identity)
            elif 1<=slot<=6:
                party.insert(min(slot-1,len(party)),identity)
            else:await ctx.send("Slot must be 1–6.");return
            conf["party"]=party[:6];await self.config.user(ctx.author).set(conf)
        await ctx.send("Party updated.")
    @party.command(name="remove")
    async def party_remove(self,ctx,slot:int):
        """Remove a Pokemon from your active party."""
        async with self.lock(("user",ctx.author.id)):
            conf=await self.config.user(ctx.author).all()
            if not 1<=slot<=len(conf["party"]):await ctx.send("That party slot is empty.");return
            conf["party"].pop(slot-1);await self.config.user(ctx.author).set(conf)
        await ctx.send("Party updated.")
    @staticmethod
    def find_owned(conf,identifier):
        owned={item["instance_id"]:item for item in conf["collection"]}
        if str(identifier).isdigit():
            slot=int(identifier)
            if 1<=slot<=len(conf["party"]):return owned.get(conf["party"][slot-1])
        wanted=str(identifier).casefold();matches=[raw for key,raw in owned.items() if key.startswith(str(identifier)) or (raw.get("nickname") or SPECIES[raw["species_id"]].name).casefold()==wanted]
        return matches[0] if len(matches)==1 else None

    @pokemon.group(name="daycare",invoke_without_command=True)
    async def pokemon_daycare(self,ctx):
        """View deposited parents, breeding compatibility and Egg progress."""
        await ctx.send(embed=await self.daycare_status_embed(ctx.author))

    async def daycare_status_embed(self,user):
        conf=await self.config.user(user).all();state=daycare_state(conf);owned={raw["instance_id"]:OwnedPokemon.from_raw(raw) for raw in conf.get("collection",[])}
        parents=[owned[key] for key in state["parents"] if key in owned];pair,reason=breeding_pair(parents)
        embed=discord.Embed(title="Pokemon Day Care",description=reason,color=discord.Color.gold())
        for index,parent in enumerate(parents,1):embed.add_field(name=f"Parent {index}",value=f"{parent.nickname or SPECIES[parent.species_id].name} · Lv. {parent.level}")
        eggs=[f"{index}. {'Ready to hatch' if not egg['cycles_remaining'] else str(egg['cycles_remaining'])+' cycles remaining'}" for index,egg in enumerate(state["eggs"],1)]
        embed.add_field(name=f"Eggs {len(eggs)}/{MAX_EGGS}",value="\n".join(eggs) or "No Eggs yet.",inline=False)
        embed.set_footer(text="Deposit/withdraw parents · One Egg per 5 won/caught battles · Hatch with poke daycare hatch <number>.")
        return embed

    async def daycare_deposit_owned(self,user,identifier):
        async with self.lock(("user",user.id)):
            if self.trainer_in_active_battle(user.id):return False,"Finish your active battle first."
            conf=copy.deepcopy(await self.config.user(user).all());raw=self.find_owned(conf,identifier)
            if not raw:return False,"Choose a party slot or unique Pokemon name."
            state=daycare_state(conf)
            if raw.get("in_daycare"):return False,"That Pokemon is already at Day Care."
            if raw.get("in_league"):return False,"Finish or abandon the League run before depositing that team member."
            if len(state["parents"])>=2:return False,"Withdraw a parent before depositing another."
            if raw.get("in_daycare") or self.trade_reserved(await self.config.trades(),raw["instance_id"]):return False,"That Pokemon is reserved at Day Care or in a trade or gift."
            if raw.get("pending_moves"):return False,"Resolve its move choice before depositing it."
            if not any(identity!=raw["instance_id"] for identity in conf.get("party",[])):return False,"Keep another Pokemon in your active party first."
            if int(raw["species_id"])>251:return False,"This Day Care supports Kanto and Johto species."
            state.setdefault("seed",str(random.SystemRandom().getrandbits(128)));state["parents"].append(raw["instance_id"]);state["progress"]=0;raw["in_daycare"]=True;conf["party"]=[key for key in conf.get("party",[]) if key!=raw["instance_id"]]
            await self.config.user(user).set(conf)
        return True,f"{SPECIES[raw['species_id']].name} was deposited at Day Care. Its health and held item are preserved."

    @pokemon_daycare.command(name="deposit")
    async def daycare_deposit(self,ctx,*,identifier:str):
        """Deposit one owned Pokemon as a breeding parent."""
        success,message=await self.daycare_deposit_owned(ctx.author,identifier);await ctx.send(message)

    async def daycare_withdraw_owned(self,user,slot):
        async with self.lock(("user",user.id)):
            if self.trainer_in_active_battle(user.id):return False,"Finish your active battle first."
            conf=copy.deepcopy(await self.config.user(user).all());state=daycare_state(conf)
            if not 1<=slot<=len(state["parents"]):return False,"Choose deposited parent 1 or 2."
            identity=state["parents"][slot-1];raw=next((raw for raw in conf.get("collection",[]) if raw["instance_id"]==identity),None)
            if not raw:return False,"That parent is no longer in your collection."
            raw["in_daycare"]=False;state["parents"].pop(slot-1);state["progress"]=0
            if len(conf.get("party",[]))<6:conf.setdefault("party",[]).append(identity)
            await self.config.user(user).set(conf)
        return True,f"{SPECIES[raw['species_id']].name} returned from Day Care."

    @pokemon_daycare.command(name="withdraw")
    async def daycare_withdraw(self,ctx,slot:int):
        """Withdraw deposited parent 1 or 2 without changing its traits."""
        success,message=await self.daycare_withdraw_owned(ctx.author,slot);await ctx.send(message)

    async def hatch_daycare_egg(self,user,slot,request_id=None):
        async with self.lock(("user",user.id)):
            if self.trainer_in_active_battle(user.id):return False,"Finish your active battle first.",None
            conf=copy.deepcopy(await self.config.user(user).all());state=daycare_state(conf)
            if request_id is not None and str(request_id) in state.get("hatch_requests",[]):return False,"That hatch request was already processed.",None
            if not 1<=slot<=len(state["eggs"]):return False,"Choose an Egg number shown in poke daycare.",None
            egg=state["eggs"][slot-1]
            if int(egg["cycles_remaining"])>0:return False,"That Egg is not ready to hatch yet.",None
            if len(conf.get("collection",[]))>=await self.vip_capacity(user.id):return False,"Your collection is full. The ready Egg will stay safe at Day Care.",None
            owned=OwnedPokemon.from_raw(egg["pokemon"])
            if any(raw["instance_id"]==owned.instance_id for raw in conf.get("collection",[])):return False,"That Egg has already hatched.",None
            owned.caught_at=datetime.now(timezone.utc).isoformat();conf.setdefault("collection",[]).append(owned.raw());state["eggs"].pop(slot-1)
            if len(conf.get("party",[]))<6:conf.setdefault("party",[]).append(owned.instance_id)
            if request_id is not None:state["hatch_requests"]=[*state.get("hatch_requests",[]),str(request_id)][-100:]
            register_owned_species(conf,owned.raw());self.grant_achievement_rewards(conf);await self.config.user(user).set(conf)
        return True,f"The Egg hatched into {SPECIES[owned.species_id].name}!",owned

    @pokemon_daycare.command(name="hatch")
    async def daycare_hatch(self,ctx,slot:int):
        """Hatch a ready Egg while respecting your collection capacity."""
        success,message,owned=await self.hatch_daycare_egg(ctx.author,slot,request_id=ctx.message.id)
        if not success:await ctx.send(message);return
        embed=discord.Embed(title=message,description=f"Lv. {owned.level} · {'Shiny!' if owned.shiny else 'Your new partner is ready.'}",color=discord.Color.gold())
        files=await self.species_media(embed,owned.species_id,shiny=owned.shiny,thumbnail=True);await ctx.send(embed=embed,files=files)

    @pokemon_daycare.command(name="discard")
    async def daycare_discard(self,ctx,slot:int,confirmation:str):
        """Discard one Egg using an explicit confirm argument."""
        if confirmation.casefold()!="confirm":await ctx.send("Use poke daycare discard <number> confirm.");return
        async with self.lock(("user",ctx.author.id)):
            conf=copy.deepcopy(await self.config.user(ctx.author).all());state=daycare_state(conf)
            if not 1<=slot<=len(state["eggs"]):await ctx.send("Choose an Egg number shown in poke daycare.");return
            state["eggs"].pop(slot-1);await self.config.user(ctx.author).set(conf)
        await ctx.send("The selected Egg was discarded.")

    @pokemon.command(name="learnset")
    async def pokemon_learnset(self,ctx,identifier:str="1",method:str="level"):
        """Show GBA-compatible level, TM/HM, tutor, egg or relearning moves."""
        conf=await self.config.user(ctx.author).all();raw=self.find_owned(conf,identifier)
        if not raw:await ctx.send("Choose a party slot or unique Pokemon name.");return
        owned=OwnedPokemon.from_raw(raw);entry=MOVE_ACQUISITION.get(str(owned.species_id))
        if not entry:await ctx.send("This teaching catalog covers Kanto and Johto species.");return
        if method=="level":lines=[f"Lv. {level}: {MOVES[key].name} (`{key}`)" for level,key in entry["level"]]
        elif method in {"tm","hm"}:lines=[f"{MOVES[key].name} (`{key}`)" for key in entry["machine"] if (key in HM_MOVES)==(method=="hm")]
        elif method in {"tutor","egg"}:lines=[f"{MOVES[key].name} (`{key}`)" for key in entry[method]]
        elif method=="relearn":lines=[f"{MOVES[key].name} (`{key}`)" for level,key in entry["level"] if level<=owned.level]
        else:await ctx.send("Choose level, tm, hm, tutor, egg, or relearn.");return
        embed=discord.Embed(title=f"{SPECIES[owned.species_id].name} · {method.upper()} moves",color=discord.Color.gold())
        for start in range(0,len(lines),15):embed.add_field(name="Compatible moves" if start==0 else "More",value="\n".join(lines[start:start+15]),inline=False)
        if not lines:embed.description="No compatible moves for this method."
        embed.set_footer(text="Teach with poke teach <tm|hm|tutor|relearn> <move_key> <slot-or-name>. Egg moves require breeding.")
        await ctx.send(embed=embed)

    async def teach_owned_move(self,user,method,move,identifier):
        key=move.casefold().replace("-","_").replace(" ","_")
        if method not in {"tm","hm","tutor","relearn"} or key not in MOVES:return False,"Choose tm, hm, tutor or relearn and a move key from poke learnset.",None
        async with self.lock(("user",user.id)):
            if self.trainer_in_active_battle(user.id):return False,"Finish your active battle before teaching a move.",None
            conf=copy.deepcopy(await self.config.user(user).all());raw=self.find_owned(conf,identifier)
            if not raw:return False,"Choose a party slot or unique Pokemon name.",None
            if raw.get("in_daycare") or self.trade_reserved(await self.config.trades(),raw["instance_id"]):return False,"That Pokemon is reserved at Day Care or in a trade or gift.",None
            owned=OwnedPokemon.from_raw(raw);entry=MOVE_ACQUISITION.get(str(owned.species_id))
            if not entry:return False,"This teaching catalog covers Kanto and Johto species.",None
            if key in owned.moves:return False,"That Pokemon already knows this move.",None
            if owned.pending_moves:return False,"Resolve the pending choice with poke moves first.",None
            compatible=(key in entry["machine"] and (key in HM_MOVES)==(method=="hm")) if method in {"tm","hm"} else key in entry["tutor"] if method=="tutor" else any(level<=owned.level and learned==key for level,learned in entry["level"])
            if not compatible:return False,"That Pokemon cannot learn this move by that method.",None
            item="heart_scale" if method=="relearn" else method+"_"+key;items=conf.setdefault("items",{})
            if int(items.get(item,0))<1:return False,f"You need {MART_ITEMS[item][0]} from the Poke Mart.",None
            if len(owned.moves)<4:
                owned.moves=(*owned.moves,key);owned.move_pp[key]=MOVES[key].pp
                if method!="hm":items[item]=int(items[item])-1
                message=f"{SPECIES[owned.species_id].name} learned {MOVES[key].name}!"
            else:owned.pending_moves.append(key);owned.pending_sources[key]=item;message="Choose a move to forget. Teaching items are consumed only after confirmation."
            conf["collection"]=[owned.raw() if value.get("instance_id")==owned.instance_id else value for value in conf["collection"]];await self.config.user(user).set(conf)
            return True,message,owned

    @pokemon.command(name="teach")
    async def pokemon_teach(self,ctx,method:str,move:str,*,identifier:str="1"):
        """Teach a compatible move using a TM, HM, tutor voucher or Heart Scale."""
        success,message,owned=await self.teach_owned_move(ctx.author,method.casefold(),move,identifier)
        if not success:await ctx.send(message);return
        key=move.casefold().replace("-","_").replace(" ","_");pending=key in owned.pending_moves
        embed,files=await self.rendered_progression(owned,move_key=key,pending=pending,style=(await self.config.user(ctx.author).all()).get("battle_style"))
        await ctx.send(content=message,embed=embed,files=files,view=MoveLearnView(self,ctx.author.id,owned,key) if pending else None)

    @pokemon.command(name="moves")
    async def moves(self,ctx):
        """Resume an unfinished move-learning choice."""
        conf=await self.config.user(ctx.author).all()
        pokemon=next((OwnedPokemon.from_raw(raw) for raw in conf.get("collection",[]) if raw.get("pending_moves")),None)
        if not pokemon:await ctx.send("None of your Pokemon are waiting to learn a move.");return
        move=pokemon.pending_moves[0];embed,files=await self.rendered_progression(pokemon,move_key=move,pending=True,style=conf.get("battle_style"))
        await ctx.send(embed=embed,files=files,view=MoveLearnView(self,ctx.author.id,pokemon,move))

    async def rendered_bag(self,user,conf=None,page=0):
        conf=conf or await self.config.user(user).all()
        items,page,pages=bag_entries(conf,page)
        trainer=getattr(user,"display_name",getattr(user,"name","Trainer"))
        lines=[f"**{label}:** {count:,}" for _,label,count in items]
        embed=discord.Embed(title=f"{trainer}’s Poke Bag",description="\n".join(lines) or "Your Bag is empty.",color=discord.Color.gold())
        embed.set_footer(text=f"Bag page {page+1}/{pages} · Owned items only. Full catalog: poke mart.")
        try:
            image=await self.renderer.bag_card(items,trainer)
            embed.description=None
            embed.set_image(url="attachment://bag.png")
            files=[discord.File(image,filename="bag.png")]
        except RenderError:
            files=[]
        return embed,files

    async def apply_held_item(self,user,item_key,identifier):
        if item_key is not None and item_key not in HELD_ITEMS:return False,"Choose a held item shown in your Bag or the Poke Mart."
        async with self.lock(("user",user.id)):
            if self.trainer_in_active_battle(user.id):return False,"Finish your active battle before changing held items."
            section=self.config.user(user);conf=await section.all();raw=self.find_owned(conf,identifier)
            if not raw:return False,"Choose a party slot or unique Pokemon name."
            if raw.get("in_league") or raw.get("in_daycare") or self.trade_reserved(await self.config.trades(),raw["instance_id"]):return False,"That Pokemon is reserved in a League run, Day Care, or a pending trade or gift."
            old=raw.get("held_item","");items=conf.setdefault("items",{})
            if old==item_key:return False,"That Pokemon already holds this item."
            if item_key is None and not old:return False,"That Pokemon is not holding an item."
            if item_key and int(items.get(item_key,0))<1:return False,f"You have no {HELD_ITEMS[item_key]}."
            if item_key:items[item_key]=int(items.get(item_key,0))-1
            if old:items[old]=int(items.get(old,0))+1
            raw["held_item"]=item_key or "";await section.set(conf)
        name=raw.get("nickname") or SPECIES[raw["species_id"]].name
        return True,f"{name} now holds {HELD_ITEMS[item_key]}." if item_key else f"Returned {HELD_ITEMS.get(old,old)} to your Bag."

    async def open_held_item(self,interaction,item_key):
        if self.trainer_in_active_battle(interaction.user.id):
            await interaction.response.send_message("Finish your active battle before changing held items.",ephemeral=True);return
        conf=await self.config.user(interaction.user).all();owned={raw["instance_id"]:raw for raw in conf.get("collection",[])}
        targets=[]
        for index,identity in enumerate(conf.get("party",[]),1):
            raw=owned.get(identity)
            if raw and (item_key is not None or raw.get("held_item")):
                targets.append((index,identity,raw.get("nickname") or SPECIES[raw["species_id"]].name,raw.get("held_item","")))
        await interaction.response.edit_message(content="Choose a party Pokemon to give or return its held item.",view=HeldItemView(self,interaction.user.id,item_key,targets))

    async def choose_held_item(self,interaction,item_key,identifier):
        success,message=await self.apply_held_item(interaction.user,item_key,identifier)
        if not success:await interaction.response.send_message(message,ephemeral=True);return
        await self.show_field_bag(interaction,message)

    @pokemon.command(name="hold")
    async def hold_item(self,ctx,item:str,*,identifier:str):
        """Give a Pokemon a held item, returning its previous item to your Bag."""
        key=mart_item_key(item)
        if key not in HELD_ITEMS:await ctx.send("Choose a held item shown in your Bag or the Poke Mart.");return
        success,message=await self.apply_held_item(ctx.author,key,identifier);await ctx.send(message)

    @pokemon.command(name="takeitem")
    async def take_item(self,ctx,*,identifier:str):
        """Return a Pokemon's held item to your Bag."""
        success,message=await self.apply_held_item(ctx.author,None,identifier);await ctx.send(message)

    @pokemon.command(name="stats")
    async def pokemon_stats(self,ctx,*,identifier:str="1"):
        """Inspect a Pokemon's stats, nature, ability, IVs and EV training."""
        conf=await self.config.user(ctx.author).all();raw=self.find_owned(conf,identifier)
        if not raw:await ctx.send("Choose a party slot or unique Pokemon name.");return
        pokemon=OwnedPokemon.from_raw(raw);embed=discord.Embed(title=f"{pokemon.nickname or SPECIES[pokemon.species_id].name} · Lv. {pokemon.level}",color=discord.Color.gold())
        embed.description=f"Nature: **{pokemon.nature}** · Ability: **{pokemon.ability or 'None'}**{' (effect pending)' if REGIONAL_CONTENT['ability_audit'].get(pokemon.ability)=='deferred' else ''}"
        for stat in ("hp","attack","defense","special_attack","special_defense","speed"):
            embed.add_field(name=stat.replace("_"," ").title(),value=f"**{Battle.stat(pokemon,stat)}** · IV {pokemon.ivs.get(stat,0)}/31 · EV {pokemon.evs.get(stat,0)}/252")
        embed.set_footer(text=f"EVs: {sum(pokemon.evs.values())}/510 · Pay Day credit: {conf.get('pay_day_credit',0):,}")
        await ctx.send(embed=embed)

    @pokemon.command(name="friendship")
    async def friendship(self,ctx,*,identifier:str=None):
        """Show friendship, held items, and evolution requirements."""
        conf=await self.config.user(ctx.author).all()
        if identifier:
            raw=self.find_owned(conf,identifier)
            if not raw:await ctx.send("Choose a party slot or unique Pokemon name.");return
            records=[raw]
        else:
            owned={raw["instance_id"]:raw for raw in conf.get("collection",[])};records=[owned[key] for key in conf.get("party",[]) if key in owned]
        if not records:await ctx.send("Choose a starter first.");return
        embed=discord.Embed(title="Friendship and evolution",color=discord.Color.gold())
        for raw in records:
            pokemon=OwnedPokemon.from_raw(raw);name=pokemon.nickname or SPECIES[pokemon.species_id].name
            held=HELD_ITEMS.get(pokemon.held_item,pokemon.held_item or "None")
            embed.add_field(name=f"{name} · Lv. {pokemon.level}",value=f"Friendship: **{pokemon.friendship}/255** · Held: **{held}**\n{evolution_hint(pokemon)}",inline=False)
        embed.set_footer(text="Friendship grows through battle XP and levels. Day/night evolution uses UTC.")
        await ctx.send(embed=embed)

    @pokemon.command(name="bag")
    async def pokemon_bag(self,ctx):
        """View your inventory and use field medicine on your party."""
        conf=await self.config.user(ctx.author).all();embed,files=await self.rendered_bag(ctx.author,conf)
        await ctx.send(embed=embed,files=files,view=FieldBagView(self,ctx.author.id,conf))

    @staticmethod
    def field_medicine_targets(conf,item_key):
        owned={raw["instance_id"]:raw for raw in conf.get("collection",[])};targets=[]
        for slot,identity in enumerate(conf.get("party",[])[:6],1):
            raw=owned.get(identity)
            if not raw:continue
            pokemon=OwnedPokemon.from_raw(raw);maximum=pokemon_max_hp(pokemon);current=maximum if pokemon.current_hp is None else int(pokemon.current_hp)
            eligible=(item_key=="potion" and 0<current<maximum) or (item_key=="revive" and current<=0)
            if eligible:targets.append((slot,identity,pokemon.nickname or SPECIES[pokemon.species_id].name,pokemon.level,current,maximum))
        return targets

    @staticmethod
    def field_stone_targets(conf,item_key):
        owned={raw["instance_id"]:raw for raw in conf.get("collection",[])};targets=[]
        for slot,identity in enumerate(conf.get("party",[])[:6],1):
            raw=owned.get(identity)
            if not raw:continue
            target=stone_target(item_key, raw)
            if target:
                pokemon=OwnedPokemon.from_raw(raw);targets.append((slot,identity,pokemon.nickname or SPECIES[pokemon.species_id].name,pokemon.level,SPECIES[target].name))
        return targets

    async def show_field_bag(self,interaction,message=None,page=0):
        conf=await self.config.user(interaction.user).all();embed,files=await self.rendered_bag(interaction.user,conf,page=page)
        await interaction.response.edit_message(content=message,embed=embed,attachments=files,view=FieldBagView(self,interaction.user.id,conf,page=page))

    async def open_field_medicine(self,interaction,item_key):
        if self.trainer_in_active_battle(interaction.user.id):
            await interaction.response.send_message("Use medicine from the active battle’s Bag so the opponent receives its turn.",ephemeral=True);return
        conf=await self.config.user(interaction.user).all();targets=self.field_medicine_targets(conf,item_key)
        await interaction.response.edit_message(content=f"Choose a party Pokemon for your {MART_ITEMS[item_key][0]}.",view=FieldMedicineView(self,interaction.user.id,item_key,targets))

    async def open_field_stone(self,interaction,item_key):
        if self.trainer_in_active_battle(interaction.user.id):
            await interaction.response.send_message("Finish your active battle before evolving a Pokemon.",ephemeral=True);return
        conf=await self.config.user(interaction.user).all();targets=self.field_stone_targets(conf,item_key)
        await interaction.response.edit_message(content=f"Choose an eligible party Pokemon for your {MART_ITEMS[item_key][0]}.",view=FieldStoneView(self,interaction.user.id,item_key,targets))

    async def apply_field_medicine(self,user,item_key,identifier):
        if self.trainer_in_active_battle(user.id):return False,"Use medicine from the active battle’s Bag so the opponent receives its turn."
        async with self.lock(("user",user.id)):
            conf=await self.config.user(user).all();raw=self.find_owned(conf,identifier)
            if not raw:return False,"Choose a party slot or unique Pokemon name."
            pokemon=OwnedPokemon.from_raw(raw);maximum=pokemon_max_hp(pokemon);current=maximum if pokemon.current_hp is None else int(pokemon.current_hp);items=conf.get("items",{})
            if item_key=="potion":
                if current<=0:return False,"That Pokemon has fainted. Use a Revive first."
                if current>=maximum:return False,"That Pokemon already has full HP."
                if int(items.get("potion",0))<1:return False,"You have no Potions."
                items["potion"]=int(items.get("potion",0))-1;pokemon.current_hp=min(maximum,current+20);message=f"{SPECIES[pokemon.species_id].name} recovered {pokemon.current_hp-current} HP ({pokemon.current_hp}/{maximum})."
            elif item_key=="revive":
                if current>0:return False,"That Pokemon has not fainted."
                if int(items.get("revive",0))<1:return False,"You have no Revives."
                items["revive"]=int(items.get("revive",0))-1;pokemon.current_hp=max(1,maximum//2);pokemon.status="";pokemon.status_turns=0;message=f"{SPECIES[pokemon.species_id].name} was revived with {pokemon.current_hp}/{maximum} HP."
            else:return False,"That field medicine is unavailable."
            conf["items"]=items;raw.update(pokemon.raw());await self.config.user(user).set(conf)
        return True,message

    async def use_field_medicine_interaction(self,interaction,item_key,identifier):
        success,message=await self.apply_field_medicine(interaction.user,item_key,identifier)
        if not success:await interaction.response.send_message(message,ephemeral=True);return
        await self.show_field_bag(interaction,message)

    async def apply_evolution_stone(self,user,item_key,identifier):
        if item_key not in STONE_EVOLUTIONS:return False,"Choose an evolution stone from the Poke Mart.",None,None
        async with self.lock(("user",user.id)):
            if self.trainer_in_active_battle(user.id):return False,"Finish your active battle before evolving a Pokemon.",None,None
            conf=await self.config.user(user).all();raw=self.find_owned(conf,identifier)
            if not raw:return False,"Choose a party slot or unique Pokemon name.",None,None
            target=stone_target(item_key, raw);name=raw.get("nickname") or SPECIES[raw["species_id"]].name
            if not target:return False,f"{name} cannot evolve with a {MART_ITEMS[item_key][0]}.",None,None
            if raw.get("in_league") or raw.get("in_daycare") or self.trade_reserved(await self.config.trades(),raw["instance_id"]):return False,"That Pokemon is reserved in a League run, Day Care, or a pending trade or gift.",None,None
            items=conf.setdefault("items",{})
            if int(items.get(item_key,0))<1:return False,f"You have no {MART_ITEMS[item_key][0]}s.",None,None
            items[item_key]=int(items.get(item_key,0))-1;evolved,event=evolve_owned_raw(raw,target);raw.update(evolved);register_owned_species(conf,evolved);conf["items"]=items;await self.config.user(user).set(conf)
        return True,f"The {MART_ITEMS[item_key][0]} was consumed.",OwnedPokemon.from_raw(evolved),event

    async def use_field_stone_interaction(self,interaction,item_key,identifier):
        success,message,pokemon,event=await self.apply_evolution_stone(interaction.user,item_key,identifier)
        if not success:await interaction.response.send_message(message,ephemeral=True);return
        embed,files=await self.rendered_progression(pokemon,evolved_from=event["from"],style=(await self.config.user(interaction.user).all()).get("battle_style"));embed.description+=f" {message}"
        await interaction.response.edit_message(content=None,embed=embed,attachments=files,view=FieldEvolutionResultView(self,interaction.user.id))

    @pokemon.command(name="achievements",aliases=["goals"])
    async def achievements(self,ctx):
        """View accomplishment progress and upcoming supply rewards."""
        conf=await self.config.user(ctx.author).all();await ctx.send(embed=self.accomplishments_embed(ctx.author,conf))

    @pokemon.command(name="research",aliases=["daily"])
    async def professor_research(self,ctx):
        """View today’s Professor research tasks and supply rewards."""
        async with self.lock(("user",ctx.author.id)):
            conf=await self.config.user(ctx.author).all();self.ensure_daily_research(conf);await self.config.user(ctx.author).set(conf)
        await ctx.send(embed=self.research_embed(conf))

    async def rendered_mart(self,user,guild,page=0,department='supplies',query='',selected_key=None):
        prices=mart_prices(await self.config.mart_prices());currency=await bank.get_currency_name(guild);balance=await bank.get_balance(user);scope='global' if await bank.is_global() else 'server-local'
        frontier = story_region(await self.config.user(user).all())
        stock = mart_catalog(MART_ITEMS, frontier)
        departments = {mart_department(key) for key in stock}
        entries,department,page,pages,query=mart_page(stock,department,page,query)
        items=[(key,label,prices[key]) for key,label in entries];label=MART_DEPARTMENTS[department]
        lines=[f'**{name}** — {price:,} {currency}' for _,name,price in items]
        description=('\n'.join(lines) or 'No matching items. Search again or choose another department.')+f'\n\nBalance: **{balance:,} {currency}**'
        embed=discord.Embed(title=f'Poke Mart · {label}',description=description,color=discord.Color.gold())
        footer = [f"Stock through {frontier.title()}", f"Page {page+1}/{pages}"]
        if query:
            footer.append(f"Search: {query}")
        if items:
            footer.append("Buy one per click · Bulk: poke buy <item> [quantity]")
        embed.set_footer(text=" · ".join(footer))
        files = []
        if department not in departments:
            first = min((MART_REGION[key] for key in MART_ITEMS if mart_department(key)==department), key=REGIONS.get)
            embed.description = f"{label} opens with {first.title()}. Earn all eight badges in each earlier region."
        elif items:
            try:
                image=await self.renderer.mart_card(items,balance,currency,scope,department=label)
                embed.description=None
                embed.set_image(url='attachment://mart.png')
                files=[discord.File(image,filename='mart.png')]
            except RenderError:
                pass
        options=[(key,f'{name} · {price:,} {currency}') for key,name,price in items]
        return embed,files,MartView(self,user.id,options,page=page,pages=pages,department=department,query=query,selected_key=selected_key,departments=departments)

    async def show_mart(self,interaction,department='supplies',page=0,query=''):
        await interaction.response.defer()
        embed,files,view=await self.rendered_mart(interaction.user,interaction.guild,page=page,department=department,query=query)
        await interaction.edit_original_response(content=None,embed=embed,attachments=files,view=view)

    async def purchase_mart_item(self,user,guild,key,quantity):
        if key not in MART_ITEMS:return False,"Choose an item shown in the Poke Mart."
        if not 1<=quantity<=100:return False,"Choose a quantity from 1 to 100."
        prices=mart_prices(await self.config.mart_prices());total=prices[key]*quantity;currency=await bank.get_currency_name(guild);label=MART_ITEMS[key][0]
        async with self.lock(("user",user.id)):
            conf=copy.deepcopy(await self.config.user(user).all())
            required = MART_REGION[key]
            if not campaign_unlocked(conf, required):
                return False, f"{label} unlocks with {required.title()} stock. {campaign_lock_message(conf, required)}"
            credit=min(total,max(0,int(conf.get("pay_day_credit",0))));cost=total-credit
            if cost and not await bank.can_spend(user,cost):
                balance=await bank.get_balance(user);return False,f"You need **{cost:,} {currency}** after Pay Day credit but only have **{balance:,} {currency}**."
            charged=False
            try:
                if cost:await bank.withdraw_credits(user,cost);charged=True
                conf["pay_day_credit"]=max(0,int(conf.get("pay_day_credit",0)))-credit;grant_mart_item(conf,key,quantity);await self.config.user(user).set(conf)
            except Exception:
                if charged:
                    try:await bank.deposit_credits(user,cost)
                    except Exception:log.critical("Could not refund failed Poke Mart purchase for user %s",user.id,exc_info=True);return False,"The purchase failed and its refund also failed. Please contact the bot owner."
                log.exception("Poke Mart purchase failed for user %s",user.id);return False,"The purchase failed. Your payment was returned."
        balance=await bank.get_balance(user);plural="" if quantity==1 else "s";credit_line=f" Used {credit:,} Pay Day credit." if credit else ""
        return True,f"Purchased **{quantity} {label}{plural}** for **{total:,} {currency}**.{credit_line} Balance: **{balance:,} {currency}**."

    async def mart_button_purchase(self,interaction,key,page=0,department='supplies',query=''):
        await interaction.response.defer()
        success,message=await self.purchase_mart_item(interaction.user,interaction.guild,key,1)
        if not success:await interaction.followup.send(message,ephemeral=True);return
        embed,files,view=await self.rendered_mart(interaction.user,interaction.guild,page=page,department=department,query=query,selected_key=key)
        await interaction.edit_original_response(content=message,embed=embed,attachments=files,view=view)

    @pokemon.command(name='mart',aliases=['market'])
    @commands.guild_only()
    async def pokemon_mart(self,ctx,department:str='supplies',*,search:str=''):
        """Browse shop departments or search for an item.

        Earn all eight badges in a region to add the next region's stock.
        Earlier stock stays available. Balls, Potions and Revives are always sold.
        Departments: supplies, evolution, held, berries, machines, tutors.
        Example: [p]poke mart machines thunderbolt. Choose an item, then press Buy;
        use [p]poke buy <item> [quantity] for bulk purchases. Prices are unchanged.
        """
        department={'tm':'machines','tms':'machines','hm':'machines','tutor':'tutors'}.get(department.casefold(),department.casefold())
        if department not in MART_DEPARTMENTS:await ctx.send('Choose supplies, evolution, held, berries, machines, or tutors.');return
        embed,files,view=await self.rendered_mart(ctx.author,ctx.guild,department=department,query=search)
        await ctx.send(embed=embed,files=files,view=view)

    @pokemon.command(name="buy")
    @commands.guild_only()
    async def pokemon_buy(self,ctx,*,purchase:str):
        """Buy unlocked Mart stock by name, optionally followed by a quantity."""
        key,quantity=mart_purchase(purchase);success,message=await self.purchase_mart_item(ctx.author,ctx.guild,key,quantity);await ctx.send(message)

    @pokemon.group(name="use",invoke_without_command=True)
    async def pokemon_use(self,ctx):
        """Use an item on one of your Pokemon."""
        await ctx.send_help()

    @pokemon_use.command(name="stone")
    async def use_stone(self,ctx,stone:str,identifier:str):
        """Use an evolution stone on an eligible Pokemon."""
        key=mart_item_key(stone)
        success,message,pokemon,event=await self.apply_evolution_stone(ctx.author,key,identifier)
        if not success:await ctx.send(message);return
        embed,files=await self.rendered_progression(pokemon,evolved_from=event["from"],style=(await self.config.user(ctx.author).all()).get("battle_style"));embed.description+=f" {message}";await ctx.send(embed=embed,files=files)

    @pokemon_use.command(name="potion")
    async def use_potion(self,ctx,identifier:str):
        """Use a Potion to restore a Pokemon’s HP."""
        _,message=await self.apply_field_medicine(ctx.author,"potion",identifier);await ctx.send(message)

    @pokemon_use.command(name="revive")
    async def use_revive(self,ctx,identifier:str):
        """Use a Revive on a fainted Pokemon."""
        _,message=await self.apply_field_medicine(ctx.author,"revive",identifier);await ctx.send(message)

    @pokemon.command(name="center")
    @commands.guild_only()
    async def pokemon_center(self,ctx):
        """Heal your party at this server’s Pokemon Center."""
        guild_section=self.config.guild(ctx.guild);center=await guild_section.center_channel()
        if not center:await ctx.send("This server has not configured a Pokemon Center.");return
        if ctx.channel.id!=int(center):await ctx.send(f"Visit <#{center}> to use this server’s Pokemon Center.");return
        async with self.lock(("user",ctx.author.id)):
            conf=await self.config.user(ctx.author).all();owned={raw["instance_id"]:raw for raw in conf.get("collection",[])};before_party=[]
            if any(raw.get("in_league") for raw in owned.values()):await ctx.send("Finish or abandon your League run before visiting the Center. Bag medicine remains available.");return
            for identity in conf.get("party",[])[:6]:
                raw=owned.get(identity)
                if raw:before_party.append(OwnedPokemon.from_raw(raw))
            if not before_party:await ctx.send("Choose a starter and prepare a party first.");return
            if not any(pokemon_needs_center(pokemon) for pokemon in before_party):await ctx.send("Your party is already in perfect health!");return
            last=conf.get("center_last_at");now=datetime.now(timezone.utc)
            if last:
                try:remaining=effective_center_cooldown(await guild_section.all(),await self.config.all())-(now-datetime.fromisoformat(last)).total_seconds()
                except (TypeError,ValueError):remaining=0
                if remaining>0:
                    seconds=int(remaining)+1;minutes,seconds=divmod(seconds,60);wait=f"{minutes}m {seconds}s" if minutes else f"{seconds}s";await ctx.send(f"The Pokemon Center will be ready again in {wait}.");return
            party=[]
            for pokemon in before_party:
                raw=owned[pokemon.instance_id];healed=OwnedPokemon.from_raw(pokemon.raw());healed.current_hp=pokemon_max_hp(healed);healed.status="";healed.status_turns=0;healed.move_pp={key:MOVES[key].pp for key in healed.moves};raw.update(healed.raw());party.append(healed)
            conf["center_last_at"]=now.isoformat();await self.config.user(ctx.author).set(conf)
        embed,files=await self.rendered_center(ctx.author,before_party,False);message=await ctx.send(embed=embed,files=files)
        await asyncio.sleep(CENTER_TREATMENT_SECONDS)
        embed,files=await self.rendered_center(ctx.author,party,True)
        try:await message.edit(embed=embed,attachments=files)
        except (discord.Forbidden,discord.NotFound,discord.HTTPException):pass

    async def selected_pokedex_style(self,user):
        preference=await self.config.user(user).pokedex_style()
        if preference=="default":
            preference=await self.config.pokedex_default_style()
        return resolve_style(preference).key

    async def set_pokedex_style(self,user,style):
        if style not in POKEDEX_STYLES:
            raise ValueError("Unknown Pokedex style")
        await self.config.user(user).pokedex_style.set(style)

    @pokemon.command(name="pokedex",aliases=["dex"])
    async def pokedex(self,ctx,query:str=None,page:int=None):
        """Browse the Pokedex or open an entry by number/discovered name.

        Use `pokedex 56` for entry #056 or `pokedex page 5` for page 5.
        """
        conf=await self.config.user(ctx.author).all()
        session=PokedexSession(
            user_id=ctx.author.id,
            seen={int(value) for value in conf.get("pokedex_seen",[])},
            caught={int(value) for value in conf.get("pokedex_caught",[])},
            style=await self.selected_pokedex_style(ctx.author),
            stats=migrated_pokedex_stats(conf),
        )
        if query:
            query=str(query)
            if query.casefold() in {"page","p"}:
                if page is None or page<1:await ctx.send("Choose a Pokedex page number of 1 or higher.");return
                session.page=page-1
            elif page is not None:await ctx.send("Use `pokemon pokedex <number-or-name>` or `pokemon pokedex page <number>`.");return
            elif not session.search(query):
                await ctx.send("No matching Pokemon was found in this generation. Names must already be discovered.");return
        view=PokedexView(self,session)
        embed,files=await self.pokedex_card(session)
        view.message=await ctx.send(embed=embed,files=files,view=view)

    @pokemon.command(name="pokedexstyle",aliases=["dexstyle"])
    async def pokedex_style(self,ctx,style:str=None):
        """Choose your Pokedex display style, or follow the bot default."""
        preference=await self.config.user(ctx.author).pokedex_style()
        active=await self.selected_pokedex_style(ctx.author)
        if style is None:
            choices=", ".join(["default",*POKEDEX_STYLES])
            await ctx.send(f"Pokedex style: **{preference}** (currently **{active}**). Choices: {choices}.")
            return
        style=style.casefold()
        if style=="default":
            await self.config.user(ctx.author).pokedex_style.set("default")
            active=await self.selected_pokedex_style(ctx.author)
            await ctx.send(f"Pokedex style now follows the bot default (**{active}**).")
            return
        if style not in POKEDEX_STYLES:
            await ctx.send("Unknown style. Choose: "+", ".join(POKEDEX_STYLES)+".")
            return
        await self.set_pokedex_style(ctx.author,style)
        await ctx.send(f"Pokedex style set to **{POKEDEX_STYLES[style].label}**.")

    @pokemon.group(name="league",invoke_without_command=True)
    @commands.guild_only()
    async def pokemon_league(self,ctx,route:str=None):
        """View regional League progress and the next trainer challenge."""
        conf=await self.config.user(ctx.author).all();route=(route or next((key for key,value in conf.get("league",{}).items() if value.get("active")),gym_region(conf))).casefold()
        if route not in LEAGUE_ROUTES:await ctx.send("Choose kanto, johto, kanto_rematch, or red.");return
        embed,files,view=self.rendered_league_status(ctx.author,conf,route);await ctx.send(embed=embed,files=files,view=view)

    def rendered_league_status(self,user,conf,route):
        state=league_state(conf,route);index=min(len(LEAGUE_ROUTES[route])-1,int(state['next']));trainer=LEAGUE_ROUTES[route][index];unlocked=league_unlocked(conf,route)
        embed=discord.Embed(title=f"{route.replace('_',' ').title()} League",description=f"Next: **{trainer.title} {trainer.leader}** · {trainer.city}\nProgress: **{state['next']}/{len(LEAGUE_ROUTES[route])}** · Completed runs: **{state['wins']}**",color=discord.Color.gold())
        if not unlocked:embed.add_field(name="Locked",value="Earn eight regional badges first. Kanto rematches require its Champion title; Red requires all 16 badges and the Johto title.",inline=False)
        elif state['active']:embed.add_field(name="Run in progress",value="Your selected team remains reserved. Use Bag medicine between battles; the Center is unavailable until completion or abandonment.",inline=False)
        embed.set_footer(text="poke league challenge [route] · poke league abandon · poke league halloffame [route]")
        image,files=self.gym_leader_attachment(trainer)
        if image:embed.set_thumbnail(url=image)
        return embed,files,LeagueChallengeView(self,user.id,route,trainer.leader,unlocked)

    @pokemon_league.command(name="challenge")
    @commands.guild_only()
    async def league_challenge(self,ctx,route:str=None):
        """Start or continue a regional League run with your reserved team."""
        conf=await self.config.user(ctx.author).all();route=(route or next((key for key,value in conf.get("league",{}).items() if value.get("active")),gym_region(conf))).casefold()
        if route not in LEAGUE_ROUTES:await ctx.send("Choose kanto, johto, kanto_rematch, or red.");return
        await self.start_gym_challenge(ctx.author,ctx.guild,ctx.channel,ctx.send,league_route=route)

    async def league_challenge_interaction(self,interaction,route):
        await interaction.response.defer()
        async def send(*args,**kwargs):return await interaction.followup.send(*args,**kwargs,wait=True)
        await self.start_gym_challenge(interaction.user,interaction.guild,interaction.channel,send,league_route=route)

    @pokemon_league.command(name="abandon")
    async def league_abandon(self,ctx):
        """End an unfinished League run and release its team reservation."""
        async with self.lock(("user",ctx.author.id)):
            if self.trainer_in_active_battle(ctx.author.id):await ctx.send("Use Run to forfeit the active battle first.");return
            conf=copy.deepcopy(await self.config.user(ctx.author).all());routes=[key for key,value in conf.get('league',{}).items() if value.get('active')]
            if not routes:await ctx.send("You have no League run in progress.");return
            for route in routes:clear_league_run(conf,route)
            await self.config.user(ctx.author).set(conf)
        await ctx.send("The unfinished League run ended. Your team is available again; its health and items are preserved.")

    @pokemon_league.command(name="halloffame")
    async def league_hall_of_fame(self,ctx,route:str=None):
        """View your last ten completed teams for a regional League route."""
        conf=await self.config.user(ctx.author).all();route=(route or next((key for key,value in conf.get("league",{}).items() if value.get("active")),gym_region(conf))).casefold()
        if route not in LEAGUE_ROUTES:await ctx.send("Choose kanto, johto, kanto_rematch, or red.");return
        state=league_state(conf,route);embed=discord.Embed(title=f"{route.replace('_',' ').title()} Hall of Fame",description=f"Completed runs: **{state['wins']}**",color=discord.Color.gold())
        for entry in reversed(state['hall_of_fame']):embed.add_field(name=entry['at'][:10],value=" · ".join(f"{member.get('nickname') or SPECIES[member['species_id']].name} Lv.{member['level']}" for member in entry['team']),inline=False)
        if not state['hall_of_fame']:embed.add_field(name="No entries yet",value="Defeat the complete League team sequence.",inline=False)
        await ctx.send(embed=embed)

    async def gym_status_card(self, user, conf, command=None, *, guild=None):
        region = gym_region(conf)
        badges = earned_badges(conf.get("badges", []))
        upcoming = next_gym(badges, region, context=conf)
        leader_url, files = self.gym_leader_attachment(upcoming)
        embed = gym_status_embed(user, conf, command or "poke gym challenge", leader_url)
        if command is None and upcoming and upcoming.key in COMPLETED_GYMS:
            embed.set_footer(text=f"Press Challenge {upcoming.leader} when your party is ready.")
        try:
            strip = await asyncio.to_thread(BattleRenderer.gym_badge_strip, region, badges, upcoming.key if upcoming else None)
            files.append(discord.File(strip, filename="gym-badges.png"))
            embed.set_image(url="attachment://gym-badges.png")
        except (OSError, ValueError):
            log.exception("Unable to render Gym badge strip")
        levels = (await self.config.guild(guild).all()).get("wild_levels") if guild else None
        area = selected_area(conf, levels)
        label = "Server range" if levels else "Your party range"
        embed.add_field(name="Wild encounter area", value=f"{area.name} · {label} Lv. {area.low}–{area.high}", inline=False)
        leader = upcoming.leader if upcoming and upcoming.key in COMPLETED_GYMS else None
        view = GymChallengeView(self, user.id, leader, conf)
        return embed, files, view

    async def update_journey(self, user, kind, value, expected_region=None):
        async with self.lock(("user", user.id)):
            section = self.config.user(user)
            conf = await section.all()
            if expected_region is not None and gym_region(conf) != expected_region:
                return conf, "Your region changed. The Gym menu has been refreshed."
            if any(b.user_id == user.id and b.state == "active" for b in self.battles.values()):
                return conf, "Finish your active battle first."
            if kind != "region":
                return conf, "Wild encounter levels are set automatically or by server admins."
            if not campaign_unlocked(conf, value):
                return conf, campaign_lock_message(conf, value)
            conf["gym_region"] = value
            await section.set(conf)
            return conf, None

    async def change_journey(self, interaction, region, kind, value):
        await interaction.response.defer()
        conf, error = await self.update_journey(interaction.user, kind, value, region)
        if not error and interaction.guild:
            self.remember_area_trainer(interaction.guild.id, interaction.user.id, time.monotonic())
        embed, files, view = await self.gym_status_card(interaction.user, conf, guild=interaction.guild)
        await interaction.edit_original_response(embed=embed, attachments=files, view=view)
        if error:
            await interaction.followup.send(error, ephemeral=True)

    @pokemon.group(name="gym",invoke_without_command=True)
    async def gym(self,ctx):
        """View your selected region’s Gym progress."""
        conf = await self.config.user(ctx.author).all()
        command = f"{getattr(ctx, 'clean_prefix', '[p]')}poke gym challenge"
        embed, files, view = await self.gym_status_card(ctx.author, conf, command, guild=ctx.guild)
        await ctx.send(embed=embed, files=files, view=view)

    @gym.command(name="region")
    async def gym_region_command(self,ctx,region:str=None):
        """Choose your regional Gym campaign.

        Choices: kanto, johto, hoenn, sinnoh, unova.
        Example: `[p]poke gym region hoenn` selects Hoenn's eight Gyms.
        Finish eight badges in each region to unlock the next: Kanto, Johto,
        Hoenn, Sinnoh, then Unova. All earned badges are preserved.
        This selects one unlocked campaign;
        cumulative wild-spawn regions use `[p]pokeset region <region>`.
        Run without a region to show your current campaign.
        """
        if region is None:
            conf=await self.config.user(ctx.author).all()
            unlocked=', '.join(region.title() for region in REGION_GYMS if campaign_unlocked(conf,region))
            await ctx.send(f"Your Gym region is **{gym_region(conf).title()}**. Story: **{len(story_badges(conf))}/40** ordered badges. Unlocked: **{unlocked}**. Regions unlock Kanto → Johto → Hoenn → Sinnoh → Unova. Choose with `{ctx.clean_prefix}poke gym region <region>`.");return
        region=region.casefold()
        if region not in REGION_GYMS:
            await ctx.send("Choose kanto, johto, hoenn, sinnoh, or unova.");return
        _, error = await self.update_journey(ctx.author, "region", region)
        if error:
            await ctx.send(error)
            return
        await ctx.send(f"Your Gym campaign is now **{region.title()}**. All regional badges and your party are preserved.")

    @gym.command(name="challenge")
    @commands.guild_only()
    async def gym_challenge(self,ctx):
        """Challenge your region’s next Gym Leader."""
        await self.start_gym_challenge(ctx.author,ctx.guild,ctx.channel,ctx.send)

    async def gym_challenge_interaction(self,interaction):
        async def send(*args,**kwargs):
            if "embed" not in kwargs:kwargs.setdefault("ephemeral",True)
            await interaction.response.send_message(*args,**kwargs)
            return await interaction.original_response()
        started=await self.start_gym_challenge(interaction.user,interaction.guild,interaction.channel,send)
        if started:
            try:await interaction.message.delete()
            except (discord.Forbidden,discord.NotFound,discord.HTTPException):pass

    async def start_gym_challenge(self,user,guild,channel,send,league_route=None):
        async with self.lock(("user",user.id)),self.lock(("spawn",guild.id)):
            if any(b.user_id==user.id and b.state=="active" for b in self.battles.values()):
                await send("Finish your active battle first.");return
            guild_conf=await self.config.guild(guild).all();policy=await self.config.all();active=await self.guild_encounters(guild.id,guild_conf)
            limit=effective_concurrency(guild_conf,policy)
            if len(active)>=limit:
                await send(f"This server is already using all {limit} active encounter slots.");return
            if channel.id in {int(raw.get("channel_id",0)) for raw in active.values()}:
                await send("This channel already has an active encounter or Gym battle.");return
            conf=await self.config.user(user).all();league_before=copy.deepcopy(conf) if league_route else None
            if league_route:
                if not league_unlocked(conf,league_route):await send("Earn the required regional badges and earlier League title first.");return
                if any(value.get("active") for key,value in conf.get("league",{}).items() if key!=league_route):await send("Finish or abandon your other League run first.");return
                run=league_state(conf,league_route)
                if run.get("battle_id") is not None:
                    saved=(await self.config.encounters()).get(str(run["battle_id"]))
                    if saved:await send("Your saved League battle must finish or expire first.");return
                    run["battle_id"]=None;await self.config.user(user).set(conf)
                gym=LEAGUE_ROUTES[league_route][int(run["next"])]
            else:
                if any(raw.get("in_league") for raw in conf.get("collection",[])):await send("Finish or abandon your League run first.");return
                gym=next_gym(conf.get("badges",[]),gym_region(conf),context=conf)
                if not gym:
                    frontier=story_region(conf)
                    travel=f"Continue with poke gym region {frontier}." if len(story_badges(conf))<40 else "All five Gym campaigns are complete."
                    await send(f"You already earned all eight {gym_region(conf).title()} badges. {travel} Kanto/Johto Leagues remain available with poke league <region>.");return
                if gym.key not in COMPLETED_GYMS:await send(f"{gym.leader}’s Gym is still under development. Only completed Gym Leader battles can be challenged.");return
            if not conf["party"] and not (league_route and run.get("active")):
                await send("Choose a starter and prepare a party first.");return
            collection={item["instance_id"]:item for item in conf["collection"]}
            roster=run["roster"] if league_route and run.get("active") else conf["party"]
            if league_route and any(key not in collection for key in roster):await send("Your League team is unavailable. Abandon the run before starting again.");return
            party=[OwnedPokemon.from_raw(collection[key]) for key in roster if key in collection and not collection[key].get("in_daycare")]
            if not party:
                await send("Your active party needs repair.");return
            if not any((item.current_hp if item.current_hp is not None else pokemon_max_hp(item))>0 for item in party):
                await send("Your party has fainted. Visit a Pokemon Center or use a Revive.");return
            async with self.lock("encounters"):
                eid=await self.config.next_encounter();await self.config.next_encounter.set(eid+1)
            if league_route:
                run.update(active=True,roster=[owned.instance_id for owned in party],battle_id=eid)
                for owned in party:collection[owned.instance_id]["in_league"]=True;owned.in_league=True
            lead=party[0];first_species,first_level=gym.team[0]
            battle=Battle(eid,user.id,guild.id,channel.id,0,lead,first_species,first_level,Battle.stat(lead,"hp"),1,seed=random.SystemRandom().randrange(1,2**31),battle_kind="gym",gym_key=gym.key,content_generation=REGIONS[gym.region],catalog_version=CATALOG_VERSIONS.for_generation(REGIONS[gym.region],bundled=True).key,trainer_name=str(getattr(user,"display_name",getattr(user,"name","Trainer")))[:24])
            battle.battle_style = battle_style(conf.get("battle_style"))
            battle.initialize_party(party);battle.initialize_opponents(gym.team,TRAINER_LOADOUTS.get(gym.key));battle.effects["gym_portrait"]=gym_portrait_key(gym)
            if any(member.species_id == 290 for member in party):
                battle.effects["collection_capacity"] = await self.vip_capacity(user.id)
            if league_route:battle.effects["league_route"]=league_route
            seen={int(value) for value in conf.get("pokedex_seen",[])};seen.add(first_species);conf["pokedex_seen"]=sorted(seen);self.pokedex_stat(conf,first_species)["seen"]+=1;await self.config.user(user).set(conf)
            self.battles[eid]=battle
            try:
                embed,files=await self.rendered_battle(battle)
                message=await send(embed=embed,files=files,view=BattleView(self,eid))
            except Exception:
                self.battles.pop(eid,None)
                if league_before is not None:await self.config.user(user).set(league_before)
                raise
            battle.message_id=message.id
            seconds=await self.config.guild(guild).battle_timeout()
            raw={"kind":"gym","gym_key":gym.key,"state":"battle","guild_id":guild.id,"channel_id":channel.id,"message_id":message.id,"created_at":datetime.now(timezone.utc).isoformat(),"expires_at":(datetime.now(timezone.utc)+timedelta(seconds=seconds)).isoformat(),"battle":battle.raw()}
            try:
                await self.put_encounter(eid,raw)
            except Exception:
                self.battles.pop(eid,None)
                if league_before is not None:await self.config.user(user).set(league_before)
                try:await message.edit(content="The trainer challenge could not be saved. Please try again.",view=None)
                except discord.HTTPException:pass
                raise
        return True

    @pokemon.command(name="profile")
    async def profile(self,ctx,user:discord.Member=None):
        """View your or another member’s trainer card and badge case."""
        target=user or ctx.author;conf=await self.config.user(target).all()
        embed,files=await self.rendered_trainer_card(target,conf)
        await ctx.send(embed=embed,files=files)

    @pokemon.command(name="battlestyle")
    async def pokemon_battle_style(self, ctx, choice: str = None, preview: str = None):
        """View, preview or select your battle graphics.

        Choose gb (monochrome), gbc (limited colors), gba (full color)
        or ds (landscapes). Try [p]poke battlestyle preview ds first.
        Shared spawns stay in color. Changes apply to your next battle.
        """
        section = self.config.user(ctx.author)
        choices = " · ".join(f"{key.upper()} ({label})" for key,label in BATTLE_STYLES.items())
        if choice is None:
            current = battle_style((await section.all()).get("battle_style"))
            await ctx.send(f"Battle style: **{current.upper()}**\n{choices}\nTry `{ctx.clean_prefix}poke battlestyle preview ds`.")
            return
        testing = choice.casefold() == "preview"
        style = (preview or "").casefold() if testing else choice.casefold()
        if style not in BATTLE_STYLES or (preview and not testing):
            await ctx.send("Choose a battle style: " + choices)
            return
        if not testing:
            async with self.lock(("user",ctx.author.id)):
                await section.battle_style.set(style)
            await ctx.send(f"Your next battle will use **{style.upper()}** graphics.")
            return
        party = BattleRenderer.trainer_party(await section.all())
        if not party:
            await ctx.send("Add a Pokemon to your party to preview battles.")
            return
        lead = party[0]
        hp = pokemon_max_hp(lead)
        sample = Battle(0,ctx.author.id,0,0,0,lead,lead.species_id,lead.level,hp,hp,
                        seed=1,wild_shiny=True,battle_style=style)
        sample.wild_hp = sample.wild_max_hp
        sample.last_action = "Preview only. The opposing Pokemon is shiny."
        try:
            image = await self.renderer.battle(sample)
        except RenderError:
            await ctx.send("Could not load the preview sprites. Your setting is unchanged.")
            return
        await ctx.send(f"**{style.upper()} preview** · Use `{ctx.clean_prefix}poke battlestyle {style}` to save.",
                       file=discord.File(image,filename="battle-preview.png"))

    @pokemon.command(name="menustyle")
    async def menu_style(self,ctx,style:str=None):
        """Choose the Retro or Modern Pokemon main-menu style."""
        current=await self.config.user(ctx.author).menu_style()
        if style is None:await ctx.send(f"Pokemon menu style: **{current}**. Choices: retro, modern.");return
        style=style.casefold()
        if style not in {"retro","modern"}:await ctx.send("Unknown style. Choose: retro or modern.");return
        await self.config.user(ctx.author).menu_style.set(style);await ctx.send(f"Pokemon menu style set to **{style}**.")

    @pokemon.command(name="profilestyle",aliases=["cardstyle"])
    async def profile_style(self,ctx,style:str=None):
        """Choose the Retro or Gold style for your trainer card."""
        current=await self.config.user(ctx.author).trainer_card_style()
        if style is None:
            await ctx.send(f"Trainer-card style: **{current}**. Choices: retro, gold.");return
        style=style.casefold()
        if style not in {"retro","gold"}:
            await ctx.send("Unknown style. Choose: retro or gold.");return
        await self.config.user(ctx.author).trainer_card_style.set(style)
        await ctx.send(f"Trainer-card style set to **{style}**.")
    @commands.group(name="pokemonownerset",aliases=["pokeownerset","pkmnownerset"],invoke_without_command=True)
    @commands.guild_only()
    @commands.is_owner()
    async def pokemon_owner_set(self,ctx):
        """Configure bot-wide Pokemon policy and owner overrides."""
        await ctx.send_help()

    @pokemon_owner_set.group(name="archive", invoke_without_command=True)
    async def archive_settings(self, ctx):
        """Configure and test the private numbered-sprite provider."""
        settings = await self.config.archive_provider()
        mode = "private archive" if settings["enabled"] else "public sprites"
        await ctx.send(f"Sprite provider: {mode}. Archive origin: {settings['origin'] or 'unset'}. "
                       "Use archive setup, test, or enable.")

    @archive_settings.command(name="setup")
    async def archive_setup(self, ctx, origin: str):
        """Set the HTTPS origin and open Red's owner-only token form."""
        try:
            client = self.archive_client(origin)
        except RenderError as exc:
            await ctx.send(str(exc))
            return
        async with self.lock("archive-provider"):
            settings = await self.config.archive_provider()
            if settings["enabled"] and settings["origin"] != client.origin:
                await ctx.send("Disable archive mode before changing its origin.")
                return
            await self.config.archive_provider.set({**settings, "origin":client.origin})
        await ctx.send(f"Use the button to store or rotate the read-only sprite token for {client.origin}. "
                       "Then run archive test.", view=SetApiView(default_service=client.service, default_keys={"token":""}))

    @archive_settings.command(name="test")
    async def archive_test(self, ctx):
        """Test all four sprite variants at #1 and #1025 without changing providers."""
        settings = await self.config.archive_provider()
        if not settings["origin"]:
            await ctx.send("Configure the archive origin with archive setup first.")
            return
        try:
            async with ctx.typing():
                await self.archive_client(settings["origin"]).probe()
        except RenderError as exc:
            await ctx.send(f"Archive connection check failed. {exc}")
            return
        await ctx.send("Archive connection verified: eight authenticated PNGs, front/back and normal/shiny at #1 and #1025.")

    @archive_settings.command(name="enable")
    async def archive_enable(self, ctx, enabled: bool):
        """Select private sprites after a live test, or restore public sprites."""
        async with self.lock("archive-provider"):
            settings = await self.config.archive_provider()
            client = None
            if enabled:
                if not settings["origin"]:
                    await ctx.send("Configure the archive origin with archive setup first.")
                    return
                client = self.archive_client(settings["origin"])
                try:
                    async with ctx.typing():
                        await client.probe()
                except RenderError as exc:
                    await ctx.send(f"Could not enable archive sprites. {exc}")
                    return
            await self.config.archive_provider.set({**settings, "enabled":enabled})
            self.set_archive_client(client)
        await ctx.send("Private archive sprites enabled." if enabled else "Public sprite provider selected.")

    @pokemon.command(name="spawnstats")
    @commands.guild_only()
    async def pokemon_spawnstats(self, ctx):
        """Show this server's automatic wild and shiny counts by event."""
        stats = await self.config.guild(ctx.guild).spawn_stats.all()
        await ctx.send(spawn_summary(stats, shiny_status(await self.config.all())))

    @pokemon.command(name="events",aliases=["event"])
    async def pokemon_events(self,ctx):
        """Show shiny odds and timing. See poke spawnstats for counts."""
        await ctx.send(event_description(shiny_status(await self.config.all())))

    @pokemon_owner_set.command(name="shinyodds")
    async def shiny_odds_setting(self, ctx, event: str = None, multiplier: int = None):
        """View bot-wide rates or set shinyodds weekend 8 or shinyodds holiday 32.

        Choose 1, 2, 4, 8, 16, 32 or 64. Only new wild encounters change.
        Use shinyweekend and shinyholiday to switch events on or off.
        """
        if event is not None:
            event = event.lower()
            if event not in SHINY_DEFAULTS or multiplier not in SHINY_MULTIPLIERS:
                await ctx.send("Use shinyodds weekend 8 or shinyodds holiday 32. "
                               "Allowed multipliers are " + ", ".join(map(str, SHINY_MULTIPLIERS)) + ".")
                return
            await getattr(self.config, f"shiny_{event}_multiplier").set(multiplier)
        policy = await self.config.all()
        lines = ["**Bot-wide shiny odds** · Normal 1/4,096"]
        for name in SHINY_DEFAULTS:
            state = "enabled" if policy.get(f"shiny_{name}_enabled") else "disabled"
            lines.append(f"{name.title()} ({state}) · {describe_odds(event_odds(policy, name))}")
        await ctx.send("\n".join(lines))

    @pokemon_owner_set.command(name="shinyweekend")
    async def shiny_weekend_setting(self,ctx,enabled:bool=None):
        """Enable or disable the recurring bot-wide Shiny Weekend (default 8x)."""
        if enabled is not None:
            try:weekend_status(enabled)
            except ZoneInfoNotFoundError:
                await ctx.send("Eastern timezone data is unavailable. Install system tzdata before enabling Shiny Weekend.");return
            await self.config.shiny_weekend_enabled.set(enabled)
        prefix=f"Bot-wide Shiny Weekend {'enabled' if enabled else 'disabled'}. " if enabled is not None else ""
        await ctx.send(prefix+event_description(shiny_status(await self.config.all())))

    @pokemon_owner_set.command(name="shinyholiday")
    async def shiny_holiday_setting(self,ctx,enabled:bool=None):
        """Enable automatic annual U.S. holiday weeks with adjustable shiny odds (default 32x).

        True enables the recurring calendar; false disables it. No dates needed.
        Includes the 11 recurring federal holidays plus Valentine's Day, Easter,
        and Halloween. Each lasts three days before, the holiday, and three days
        after in U.S. Eastern. Touching weeks join into one continuous event.
        Holiday odds replace weekend odds bot-wide. Starts and ends automatically;
        omit the argument for status, or use poke events for the next holiday.
        """
        if enabled is not None:
            try:shiny_status({"shiny_holiday_enabled":enabled})
            except ZoneInfoNotFoundError:
                await ctx.send("Eastern timezone data is unavailable. Install system tzdata before enabling Shiny Holiday.");return
            await self.config.shiny_holiday_enabled.set(enabled)
        prefix=f"Bot-wide automatic U.S. Shiny Holidays {'enabled' if enabled else 'disabled'}. " if enabled is not None else ""
        await ctx.send(prefix+event_description(shiny_status(await self.config.all())))

    @pokemon_owner_set.command(name="announce")
    async def pokemon_announce(self,ctx,*,message:str):
        """Queue an update for subscribed servers on this bot (latest 20 retained)."""
        message=message.strip()
        if not message or len(message)>1500:
            await ctx.send("Use an announcement between 1 and 1,500 characters.");return
        async with self.lock("pokemon-news-queue"):
            queue=await self.config.pokemon_news_queue()
            sequence=max([await self.config.pokemon_news_sequence()]+[post["id"] for post in queue])+1
            queue.append({"id":sequence,"message":message})
            await self.config.pokemon_news_queue.set(queue[-20:])
            await self.config.pokemon_news_sequence.set(sequence)
        await ctx.send("Pokémon update queued for subscribed servers. Delivery normally starts within a minute.")

    async def _preview_card(self,ctx,scene,species_name=None):
        conf=await self.config.user(ctx.author).all();owned=[OwnedPokemon.from_raw(raw) for raw in conf.get("collection",[])]
        if not owned:
            await ctx.send("Choose a starter or catch a Pokemon before previewing cards.");return
        wanted=(species_name or "").strip().casefold();matches=[pokemon for pokemon in owned if not wanted or SPECIES[pokemon.species_id].name.casefold()==wanted or (pokemon.nickname or "").casefold()==wanted]
        if wanted and not matches:
            await ctx.send("That Pokemon is not in your collection. Use an owned Pokemon species name or nickname.");return
        pokemon=matches[0] if matches else owned[0];scene=str(scene or "").casefold().replace("_","").replace("-","")
        caught_ids={int(value) for value in conf.get("pokedex_caught",[]) if str(value).isdigit() and int(value) in SPECIES}
        if scene in {"registration","pokedex"}:
            embed,files=await self.rendered_pokedex_registration(pokemon,ctx.author.display_name,len(caught_ids),len(SPECIES))
        else:
            collection={item.instance_id:item for item in owned};party=[OwnedPokemon.from_raw(collection[key].raw()) for key in conf.get("party",[]) if key in collection] or [OwnedPokemon.from_raw(pokemon.raw())]
            if scene in {"center","centertreating","centercomplete","healed"}:
                if scene in {"centercomplete","healed"}:
                    for item in party:item.current_hp=pokemon_max_hp(item);item.status="";item.status_turns=0
                elif party:
                    party[0].current_hp=max(0,pokemon_max_hp(party[0])//3);party[0].status="poison"
                embed,files=await self.rendered_center(ctx.author,party,complete=scene in {"centercomplete","healed"})
            else:
                gym_key=scene if scene in COMPLETED_GYMS else "";wild_id=GYMS[gym_key].species_id if gym_key else pokemon.species_id;wild_level=GYMS[gym_key].level if gym_key else pokemon.level
                battle=Battle(0,ctx.author.id,ctx.guild.id,ctx.channel.id,0,party[0],wild_id,wild_level,pokemon_max_hp(party[0]),max(1,SPECIES[wild_id].hp+wild_level*2),seed=1,battle_kind="gym" if gym_key else "wild",gym_key=gym_key,trainer_name=ctx.author.display_name)
                battle.battle_style = battle_style(conf.get("battle_style"))
                battle.wild_shiny = not gym_key and pokemon.shiny
                battle.initialize_party(party);battle.participants=[item.instance_id for item in party]
                if gym_key:
                    battle.initialize_opponents(GYMS[gym_key].team);battle.state="won";battle.wild_hp=0;battle.victory_player_id=battle.player.instance_id;battle.result=f"Gym Leader {GYMS[gym_key].leader} was defeated. Earned the {GYMS[gym_key].badge}!"
                elif scene in {"caught","catch"}:
                    battle.collection_usage = f"{len(owned)}/{await self.vip_capacity(ctx.author.id)}"
                    battle.state="caught";battle.last_ball="ultra_ball";battle.caught_count=1;battle.result=f"Gotcha! {SPECIES[wild_id].name} was caught!"
                elif scene in {"victory","win"}:
                    battle.state="won";battle.wild_hp=0;battle.victory_player_id=battle.player.instance_id;battle.result=f"{ctx.author.display_name} defeated {SPECIES[wild_id].name}!"
                elif scene in {"escape","forcedescape","roar"}:
                    battle.state="ran";battle.escape_reason="move:Roar";battle.result=f"{SPECIES[wild_id].name} used Roar. {SPECIES[wild_id].name} escaped!"
                else:
                    await ctx.send("Choose: registration, caught, victory, escape, boulder, cascade, center, or centercomplete.");return
                embed,files=await self.rendered_battle(battle)
        embed.set_footer(text="Owner preview only - no Pokemon progress was changed.");await ctx.send(embed=embed,files=files)

    @pokemon_owner_set.command(name="previewcard",aliases=["preview"])
    async def preview_card(self,ctx,scene:str=None,*,species_name:str=None):
        """Preview production Pokemon cards without changing game progress."""
        if not scene:
            await ctx.send("Choose: registration, caught, victory, escape, boulder, cascade, center, or centercomplete.");return
        await self._preview_card(ctx,scene,species_name)

    @pokemon_owner_set.command(name="previewregistration")
    async def preview_registration(self,ctx,*,species_name:str=None):
        """Preview a real Pokedex registration card without changing progress."""
        await self._preview_card(ctx,"registration",species_name)

    @commands.group(name="pokemonset",aliases=["pokeset","pkmnset"],invoke_without_command=True)
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def pokemon_set(self,ctx):
        """Configure Pokemon without cluttering player commands.

        Server administrators control channels, enable/disable, and slower local pacing. Bot-owner-only subcommands control global fairness and availability.
        """
        await ctx.send_help()
    @pokemon_set.group(name="announcements",invoke_without_command=True)
    async def announcement_settings(self,ctx):
        """Choose a channel for event notices and Pokémon cog updates."""
        channel_id=await self.config.guild(ctx.guild).announcement_channel_id()
        await ctx.send(f"Pokémon announcements: <#{channel_id}>." if channel_id else "Pokémon announcements are off. Use `pokeset announcements channel #channel` to subscribe, or `pokeset announcements disable` to unsubscribe.")

    @announcement_settings.command(name="channel")
    async def announcement_channel(self,ctx,channel:discord.TextChannel):
        """Subscribe this server to future event and cog-update notices."""
        permissions=channel.permissions_for(ctx.guild.me)
        if channel.guild.id!=ctx.guild.id or not (permissions.view_channel and permissions.send_messages and permissions.embed_links):
            await ctx.send("Choose a channel in this server where I can view, send messages, and embed links.");return
        async with self.lock(("pokemon-news",ctx.guild.id)):
            section=self.config.guild(ctx.guild)
            await section.announcement_state.set(initial_state(self.__version__,await self.config.all()))
            await section.announcement_channel_id.set(channel.id)
        await ctx.send(f"Pokémon announcements will go to {channel.mention}. Only future notices are sent; use `poke events` for the current event.")

    @announcement_settings.command(name="disable")
    async def announcement_disable(self,ctx):
        """Stop Pokémon event and update announcements in this server."""
        async with self.lock(("pokemon-news",ctx.guild.id)):
            await self.config.guild(ctx.guild).announcement_channel_id.set(None)
        await ctx.send("Pokémon announcements disabled.")

    @pokemon_set.command(name="channel")
    async def set_channel(self,ctx,channel:discord.TextChannel):
        """Enable wild encounters in a channel."""
        section=self.config.guild(ctx.guild);channels=await section.channels();was_enabled=await section.enabled();already=channel.id in channels
        if not already:channels.append(channel.id)
        await section.channels.set(channels);await section.enabled.set(True)
        if await section.spawn_mode()=="timed" and not await section.next_spawn_at():
            conf=await section.all();policy=await self.config.all();minutes=effective_timer_minutes(conf,policy);await section.next_spawn_at.set(jittered_spawn_due(datetime.now(timezone.utc),minutes).isoformat())
        if already and was_enabled:message=f"Wild encounters were already enabled in {channel.mention}."
        elif already:message=f"Wild encounters re-enabled in {channel.mention}."
        else:message=f"Wild encounters enabled in {channel.mention}."
        await ctx.send(message)
    @pokemon_set.command(name="removechannel")
    async def remove_channel(self,ctx,channel:discord.TextChannel):
        """Stop wild encounters in a channel."""
        section=self.config.guild(ctx.guild);channels=await section.channels();previous=len(channels);removed=channel.id in channels
        if removed:channels.remove(channel.id)
        biomes=await section.channel_biomes();biomes.pop(str(channel.id),None);await section.channel_biomes.set(biomes)
        action="removed from" if removed else "not present in";await section.channels.set(channels);await ctx.send(f"This server: {channel.mention} was {action} the spawn-channel list. Configured channels: **{previous} → {len(channels)}**.")

    @pokemon_set.command(name="biome")
    async def set_biome(self,ctx,channel:discord.TextChannel=None,biome:str=None):
        """Choose an optional spawn biome for one configured channel."""
        choices=", ".join(BIOMES)
        if channel is None:
            await ctx.send(f"Choose a configured spawn channel and biome: **{choices}**. Example: `{ctx.clean_prefix}pokemonset biome #pokemon forest`.");return
        section=self.config.guild(ctx.guild);channels=await section.channels()
        if channel.id not in channels:await ctx.send("That channel must be enabled with `pokemonset channel` first.");return
        mapping=await section.channel_biomes();previous=str(mapping.get(str(channel.id),"mixed")).casefold()
        if biome is None:
            await ctx.send(f"{channel.mention} biome: **{previous}**. Choices: **{choices}**.");return
        biome=biome.casefold()
        if biome not in BIOMES:await ctx.send(f"Choose a biome: **{choices}**.");return
        if biome=="mixed":mapping.pop(str(channel.id),None)
        else:mapping[str(channel.id)]=biome
        await section.channel_biomes.set(mapping);await ctx.send(f"This server: {channel.mention} biome changed from **{previous}** to **{biome}**. Generation, rarity, level, and special-species rules still apply.")
    @pokemon_set.command(name="center")
    async def set_center(self,ctx,channel:discord.TextChannel):
        """Designate the server Pokemon Center."""
        section=self.config.guild(ctx.guild);previous=await section.center_channel();old=f"<#{previous}>" if previous else "not set";await section.center_channel.set(channel.id)
        await ctx.send(f"This server: Pokemon Center changed from **{old}** to {channel.mention}.")

    @pokemon_set.command(name="removecenter")
    async def remove_center(self,ctx):
        """Remove the server Pokemon Center."""
        section=self.config.guild(ctx.guild);previous=await section.center_channel();old=f"<#{previous}>" if previous else "not set";await section.center_channel.set(None)
        await ctx.send(f"This server: Pokemon Center changed from **{old}** to **not set**.")

    @pokemon_owner_set.command(name="centercooldown")
    async def center_cooldown(self,ctx,minutes:int):
        """Set the bot-wide free Pokemon Center cooldown."""
        if not 1<=minutes<=1440:await ctx.send("Use 1–1440 minutes.");return
        previous=max(60,int(await self.config.center_cooldown()))//60;await self.config.center_cooldown.set(minutes*60)
        await ctx.send(f"Bot-wide inherited Pokemon Center cooldown changed from **{previous}m** to **{minutes}m** per user. Servers using an explicit override are unchanged.")

    @pokemon_set.command(name="centercooldown",aliases=["healcooldown"])
    async def server_center_cooldown(self,ctx,value:str):
        """Set this server's free Center cooldown to 1–1,440 minutes.

        Use ``inherit`` to restore the bot-wide default.
        """
        section=self.config.guild(ctx.guild);conf=await section.all();policy=await self.config.all();previous=effective_center_cooldown(conf,policy)//60
        if value.casefold() in {"inherit","default","reset","clear"}:
            await section.center_cooldown.set(None);inherited=effective_center_cooldown({"center_cooldown":None},policy)//60
            await ctx.send(f"This server: Pokemon Center cooldown changed from **{previous}m** to the inherited bot-wide default of **{inherited}m** per user.");return
        try:minutes=int(value)
        except ValueError:await ctx.send("Use 1–1440 minutes, or `inherit`.");return
        if not 1<=minutes<=1440:await ctx.send("Use 1–1440 minutes, or `inherit`.");return
        await section.center_cooldown.set(minutes*60);await ctx.send(f"This server: Pokemon Center cooldown changed from **{previous}m** to a **{minutes}m server override** per user. Other servers are unchanged.")

    @pokemon_set.command(name="levels")
    @commands.admin_or_permissions(manage_guild=True)
    async def spawn_levels(self, ctx, minimum: str, maximum: int = None):
        """Set shared wild levels, e.g. levels 10 25, or use levels auto for activity-weighted party levels."""
        if minimum.casefold() == "auto" and maximum is None:
            levels = None
        elif minimum.isascii() and minimum.isdecimal() and maximum is not None and 1 <= int(minimum) <= maximum <= 100:
            levels = [int(minimum), maximum]
        else:
            await ctx.send(f"Use `{ctx.clean_prefix}pokeset levels auto` or two levels from 1 to 100, lowest first.")
            return
        await self.config.guild(ctx.guild).wild_levels.set(levels)
        await ctx.send(f"Wild levels: {wild_level_label(levels)}. Applies to new encounters.")

    @pokemon_set.command(name="status",aliases=["settings"])
    async def spawn_status(self,ctx):
        """Show channels, schedule, and effective server settings."""
        conf=await self.config.guild(ctx.guild).all();policy=await self.config.all();mode=conf.get("spawn_mode","timed")
        minimum,maximum,cooldown=bounded_pace(conf["threshold_min"],conf["threshold_max"],conf["spawn_cooldown"],policy)
        channels=", ".join(f"<#{value}>" for value in conf.get("channels",[])) or "None"
        center_id=conf.get("center_channel");center=f"<#{center_id}>" if center_id else "None";center_minutes=effective_center_cooldown(conf,policy)//60;center_source="server override" if conf.get("center_cooldown") is not None else "inherited bot-wide default";active=await self.guild_encounters(ctx.guild.id,conf);slot_limit=effective_concurrency(conf,policy)
        selected_slots=max(1,min(5,int(conf.get("max_active_encounters",1))));concurrency_ceiling=max(1,min(5,int(policy.get("maximum_concurrency",5))));concurrency_source="bot-owner override" if conf.get("concurrency_owner_override") else f"server selected {selected_slots}; bot-wide ceiling {concurrency_ceiling}"
        if mode=="timed":
            minutes=effective_timer_minutes(conf,policy);due_text="Scheduling now"
            try:due=datetime.fromisoformat(conf.get("next_spawn_at") or "")
            except (TypeError,ValueError):due=None
            if due:due_text=f"<t:{int(due.timestamp())}:R>"
            progress=f"Timer: **every {minutes} minutes** · Next encounter: {due_text}"
            next_spawn=f"Waiting for a free slot ({len(active)}/{slot_limit} active)" if len(active)>=slot_limit else "A random free configured channel will be selected"
        else:
            target=max(minimum,int(conf.get("threshold",minimum)));activity=max(0,int(self.activity.get(ctx.guild.id,conf.get("activity",0))))
            progress=f"Activity: **{activity}/{target}** points (new target range {minimum}–{maximum}) · Cooldown: **{cooldown}s**"
            next_spawn=f"Waiting for a free slot ({len(active)}/{slot_limit} active)" if len(active)>=slot_limit else (f"Needs {target-activity} more activity points" if activity<target else "Ready on the next qualifying message")
        generations=effective_generations(conf.get("generations",[1]),policy.get("allowed_generations",[1]));generation_text=", ".join(map(str,generations)) or "none"
        enabled=conf.get("enabled",False);encounter_minutes=effective_encounter_timeout(conf,policy)//60;encounter_source="server override" if conf.get("encounter_timeout") is not None else "bot-wide default";battle_minutes=int(conf.get("battle_timeout",GUILD["battle_timeout"]))//60
        rarity=policy.get("rarity_profile","friendly");specials="enabled" if policy.get("allow_special_species") else "event-only";expired_cards=conf.get("expired_card_mode","delete")
        biome_map=conf.get("channel_biomes",{});biomes=", ".join(f"<#{channel_id}>: {str(name).title()}" for channel_id,name in biome_map.items()) or "all Mixed"
        notification_mode=str(conf.get("notification_mode","silent")).casefold();role_id=conf.get("notification_role_id");notification_role=f"<@&{role_id}>" if role_id and ctx.guild.get_role(int(role_id)) else ("missing/deleted" if role_id else "none")
        if conf.get("quiet_timezone") and conf.get("quiet_start") is not None and conf.get("quiet_end") is not None:
            quiet_state="active now" if quiet_hours_active(conf) else "inactive now";quiet_text=f"{format_quiet_clock(conf['quiet_start'])}–{format_quiet_clock(conf['quiet_end'])} {conf['quiet_timezone']} ({quiet_state})"
        else:quiet_text="disabled"
        await ctx.send(
            f"**Pokemon server settings**\nEnabled: **{enabled}** · Spawn mode: **{mode}** · Pace: **{selected_pace(conf)}**\nSpawn channels: {channels}\nPokemon Center: {center} · Free-heal cooldown: **{center_minutes}m** ({center_source})\n"
            f"{progress}\nConcurrency limit: **{slot_limit}** ({concurrency_source}) · Active encounters: **{len(active)}/{slot_limit}** · Next spawn: {next_spawn}\nEncounter lifetime: **{encounter_minutes}m** ({encounter_source}) · Battle lifetime: **{battle_minutes}m**\n"
            f"Notifications: **{notification_mode}** · Alert role: {notification_role} · Quiet hours: **{quiet_text}**\n"
            f"Wild levels: **{wild_level_label(conf.get('wild_levels'))}**\n"
            f"Requested region: **{generation_selection_label(conf.get('generations',[1]))}** · Active: **{generation_selection_label(generations)}**\nGenerations: **{generation_text}** · Rarity: **{rarity}** · Special species: **{specials}**\nChannel biomes: {biomes}\nExpired unattended cards: **{expired_cards}**\nCatalog species: **{len(SPECIES)}**"
        )

    @pokemon_set.command(name="notifications",aliases=["notify"])
    async def encounter_notifications(self,ctx,mode:str):
        """Choose encounter alerts: silent, normal, or role.

        `silent` suppresses push alerts; `normal` uses channel notifications.
        `role` mentions the opt-in role configured with `[p]pokeset notificationrole`.
        """
        mode=mode.casefold()
        if mode not in {"silent","normal","role"}:await ctx.send("Choose silent, normal, or role.");return
        section=self.config.guild(ctx.guild);previous=await section.notification_mode();await section.notification_mode.set(mode);change=f"changed from **{previous}** to **{mode}**" if previous!=mode else f"remains **{mode}**"
        if mode=="role" and not await section.notification_role_id():suffix=" No alert role is configured, so encounters will remain silent until you set one."
        elif mode=="silent":suffix=" Automatic encounters remain visible without push or desktop notifications."
        elif mode=="normal":suffix=" Automatic encounters use Discord's normal channel notification behavior."
        else:suffix=" The configured opt-in role will be mentioned outside quiet hours."
        await ctx.send(f"This server: encounter notifications {change}.{suffix}")

    @pokemon_set.command(name="notificationrole",aliases=["alertrole"])
    async def encounter_notification_role(self,ctx,role:str):
        """Set the alert role using a role mention or ID, or use clear.

        Clear aliases: none, off, reset. The everyone role is not allowed.
        Example: `[p]pokeset notificationrole @Pokemon Alerts`.
        """
        section=self.config.guild(ctx.guild);previous=await section.notification_role_id();old=f"<@&{previous}>" if previous else "none"
        if role.casefold() in {"clear","none","off","reset"}:
            await section.notification_role_id.set(None);await ctx.send(f"This server: encounter alert role changed from {old} to **none**. Role notification mode will safely send silently.");return
        try:resolved=await commands.RoleConverter().convert(ctx,role)
        except commands.BadArgument:await ctx.send("Mention an existing role, provide its ID, or use `clear`.");return
        if resolved.is_default():await ctx.send("The @everyone role cannot be used for encounter alerts. Create an opt-in role instead.");return
        await section.notification_role_id.set(resolved.id);await ctx.send(f"This server: encounter alert role changed from {old} to {resolved.mention}. Members can opt in to that role for wild encounter alerts.")

    @pokemon_set.command(name="quiethours")
    async def encounter_quiet_hours(self,ctx,timezone_name:str,start:str=None,end:str=None):
        """Set quiet hours with an IANA timezone and two HH:MM times.

        Example: `[p]pokeset quiethours America/New_York 22:00 08:00`.
        Use `off` (or clear, none, reset) to disable. Times use the 24-hour clock.
        Encounters still appear, but without push alerts or role mentions.
        """
        section=self.config.guild(ctx.guild);conf=await section.all()
        if timezone_name.casefold() in {"off","clear","none","reset"}:
            previous="disabled" if not conf.get("quiet_timezone") else f"{format_quiet_clock(conf['quiet_start'])}–{format_quiet_clock(conf['quiet_end'])} {conf['quiet_timezone']}"
            conf.update({"quiet_timezone":None,"quiet_start":None,"quiet_end":None});await section.set(conf);await ctx.send(f"This server: Pokemon quiet hours changed from **{previous}** to **disabled**.");return
        if start is None or end is None:await ctx.send("Use `pokemonset quiethours <timezone> <HH:MM> <HH:MM>`, or `off`.");return
        try:ZoneInfo(timezone_name);start_minute=parse_quiet_clock(start);end_minute=parse_quiet_clock(end)
        except ZoneInfoNotFoundError:await ctx.send("That IANA timezone was not found. Example: `America/New_York`.");return
        except ValueError as error:await ctx.send(str(error));return
        if start_minute==end_minute:await ctx.send("Quiet-hour start and end times must differ.");return
        previous="disabled" if not conf.get("quiet_timezone") else f"{format_quiet_clock(conf['quiet_start'])}–{format_quiet_clock(conf['quiet_end'])} {conf['quiet_timezone']}"
        conf.update({"quiet_timezone":timezone_name,"quiet_start":start_minute,"quiet_end":end_minute});await section.set(conf)
        await ctx.send(f"This server: Pokemon quiet hours changed from **{previous}** to **{format_quiet_clock(start_minute)}–{format_quiet_clock(end_minute)} {timezone_name}**. Encounters remain visible but send silently with no alert-role mention during that window.")

    @pokemon_set.command(name="expiredcards",aliases=["missedcards"])
    async def expired_cards(self,ctx,mode:str):
        """Choose delete or keep for expired unattended encounter cards.

        `delete` removes the card; `keep` retains its dimmed got-away result.
        """
        mode=mode.casefold()
        if mode not in {"delete","keep"}:await ctx.send("Choose delete or keep.");return
        section=self.config.guild(ctx.guild);previous=await section.expired_card_mode();await section.expired_card_mode.set(mode);effect="deleted" if mode=="delete" else "kept as dimmed got-away cards"
        await ctx.send(f"This server: expired unattended cards changed from **{previous}** to **{mode}**; they will be {effect}.")

    @pokemon_set.command(name="mode")
    async def spawn_mode(self,ctx,mode:str):
        """Choose timed or activity spawning.

        `timed` uses the timer setting; `activity` uses pace, threshold, and cooldown.
        Example: `[p]pokeset mode timed`.
        """
        mode=mode.casefold()
        if mode not in {"timed","activity"}:await ctx.send("Choose timed or activity.");return
        section=self.config.guild(ctx.guild);previous=await section.spawn_mode();await section.spawn_mode.set(mode)
        if mode=="timed":
            conf=await section.all();policy=await self.config.all();minutes=effective_timer_minutes(conf,policy);due=jittered_spawn_due(datetime.now(timezone.utc),minutes);await section.next_spawn_at.set(due.isoformat())
            await ctx.send(f"This server: spawn mode changed from **{previous}** to **timed**. Encounters run around every **{minutes}m** with jitter; the next is <t:{int(due.timestamp())}:R>.")
        else:
            await section.next_spawn_at.set(None);await ctx.send(f"This server: spawn mode changed from **{previous}** to **activity**. Timed spawning is paused.")

    async def apply_pace(self,ctx,name,owner_override=False):
        name=name.casefold();profile=SPAWN_PROFILES.get(name)
        if profile is None:
            await ctx.send("Choose active, normal, or relaxed.");return
        section=self.config.guild(ctx.guild);conf=await section.all();previous=selected_pace(conf)
        if conf.get("spawn_mode","timed")=="activity":
            policy=await self.config.all();minimum,maximum,cooldown=bounded_pace(*PACE[name],policy)
            conf.update(pace=name,threshold_min=minimum,threshold_max=maximum,
                        threshold=random.SystemRandom().randrange(minimum,maximum+1),spawn_cooldown=cooldown)
            await section.set(conf)
            await ctx.send(f"This server: activity pace **{previous}** → **{name}**. Effective threshold **{minimum}–{maximum} points** · cooldown **{cooldown}s**. Bot-wide floors apply. Timed settings and spawn mode are unchanged.")
            return
        policy=await self.config.all();timer=profile["timer_minutes"];encounter=profile["encounter_minutes"];concurrency=profile["concurrency"]
        minimum_timer=max(SERVER_TIMER_MINUTES[0],min(SERVER_TIMER_MINUTES[1],int(policy.get("minimum_timer",GLOBAL["minimum_timer"]))))
        maximum_concurrency=max(1,min(5,int(policy.get("maximum_concurrency",GLOBAL["maximum_concurrency"]))))
        minimum_encounter=max(1,int(policy.get("minimum_encounter_timeout",60))//60);maximum_encounter=max(minimum_encounter,int(policy.get("maximum_encounter_timeout",900))//60)
        if not owner_override:
            timer=max(timer,minimum_timer);concurrency=min(concurrency,maximum_concurrency)
            encounter=max(minimum_encounter,min(encounter,maximum_encounter))
        conf.update({"spawn_profile":name,"timer_minutes":timer,"encounter_timeout":encounter*60,"encounter_owner_override":owner_override,"battle_timeout":profile["battle_minutes"]*60,"max_active_encounters":concurrency,"timer_owner_override":owner_override,"concurrency_owner_override":owner_override})
        if conf.get("spawn_mode","timed")=="timed":conf["next_spawn_at"]=jittered_spawn_due(datetime.now(timezone.utc),timer).isoformat()
        await section.set(conf);scope="Bot-owner override for this server" if owner_override else "This server (bot-wide limits applied)"
        await ctx.send(f"{scope}: timed pace **{previous}** → **{name}**. Effective timer **{timer}m** · encounter **{encounter}m** · battle **{profile['battle_minutes']}m** · concurrency **{concurrency}**. Individual edits mark timed pace as **custom**. Activity settings and spawn mode are unchanged.")

    @pokemon_owner_set.command(name="pace")
    async def owner_pace(self,ctx,name:str):
        """Apply active, normal, or relaxed pace for this server's current mode.

        Timed mode applies exact preset values with per-server owner overrides.
        Activity mode still respects bot-wide activity floors. See `[p]pokeset pace`
        for preset values. Neither command switches modes or changes other servers.
        """
        await self.apply_pace(ctx,name,owner_override=True)

    async def set_spawn_timer(self,ctx,minutes,owner_override=False):
        section=self.config.guild(ctx.guild);before=await section.all();policy=await self.config.all();previous=effective_timer_minutes(before,policy);await section.timer_minutes.set(minutes);await section.timer_owner_override.set(owner_override);await section.spawn_profile.set("custom")
        scope="Bot-owner override for this server" if owner_override else "This server";change=f"changed from **{previous}m** to **{minutes}m**" if previous!=minutes else f"remains **{minutes}m**";suffix=" Other servers and bot-wide timer limits are unchanged." if owner_override else ""
        if await section.spawn_mode()=="timed":
            due=jittered_spawn_due(datetime.now(timezone.utc),minutes);await section.next_spawn_at.set(due.isoformat())
            await ctx.send(f"{scope}: the jittered encounter timer {change}. The next encounter is <t:{int(due.timestamp())}:R>.{suffix}")
        else:await ctx.send(f"{scope}: the saved jittered encounter timer {change}. It will apply when timed mode is enabled.{suffix}")

    @pokemon_set.command(name="timer")
    async def spawn_timer(self,ctx,minutes:int):
        """Set the timed encounter interval in minutes (1–10080).

        The bot-owner minimum also applies (15 minutes by default).
        Example: `[p]pokeset timer 60`. Timing includes random jitter.
        """
        minimum=max(SERVER_TIMER_MINUTES[0],min(SERVER_TIMER_MINUTES[1],int(await self.config.minimum_timer())))
        if not minimum<=minutes<=SERVER_TIMER_MINUTES[1]:await ctx.send(f"Use {minimum}–{SERVER_TIMER_MINUTES[1]} minutes.");return
        await self.set_spawn_timer(ctx,minutes,owner_override=False)

    @pokemon_owner_set.command(name="timermin",aliases=["minimumtimer"])
    async def minimum_spawn_timer(self,ctx,minutes:int):
        """Set the fastest timer ordinary server administrators may choose."""
        if not SERVER_TIMER_MINUTES[0]<=minutes<=SERVER_TIMER_MINUTES[1]:await ctx.send("Use 1–10080 minutes.");return
        previous=int(await self.config.minimum_timer());await self.config.minimum_timer.set(minutes);await ctx.send(f"Bot-wide server-admin timer floor changed from **{previous}m** to **{minutes}m**. Administrators may choose **{minutes}–{SERVER_TIMER_MINUTES[1]:,}m**; existing owner overrides are unchanged.")

    @pokemon_owner_set.command(name="timer")
    async def owner_spawn_timer(self,ctx,minutes:int):
        """Override this server’s jittered timer from 1 minute to one week."""
        if not OWNER_TIMER_MINUTES[0]<=minutes<=OWNER_TIMER_MINUTES[1]:await ctx.send("Use 1–10080 minutes.");return
        await self.set_spawn_timer(ctx,minutes,owner_override=True)

    @pokemon_set.command(name="concurrency",aliases=["slots"])
    async def spawn_concurrency(self,ctx,limit:int):
        """Set simultaneous encounters from 1–5, subject to the bot-owner ceiling.

        Example: `[p]pokeset concurrency 2`.
        """
        maximum=max(1,min(5,int(await self.config.maximum_concurrency())))
        if not 1<=limit<=maximum:await ctx.send(f"Use 1–{maximum} active encounters.");return
        section=self.config.guild(ctx.guild);previous=int(await section.max_active_encounters());await section.max_active_encounters.set(limit);await section.concurrency_owner_override.set(False);await section.spawn_profile.set("custom")
        await ctx.send(f"This server: simultaneous encounter limit changed from **{previous}** to **{limit}**. It is bounded by the bot-wide administrator ceiling of **{maximum}**.")

    @pokemon_owner_set.command(name="concurrency",aliases=["slots"])
    async def owner_spawn_concurrency(self,ctx,limit:int):
        """Override this server’s simultaneous encounter limit."""
        if not 1<=limit<=5:await ctx.send("Use 1–5 active encounters.");return
        section=self.config.guild(ctx.guild);previous=int(await section.max_active_encounters());await section.max_active_encounters.set(limit);await section.concurrency_owner_override.set(True);await section.spawn_profile.set("custom")
        await ctx.send(f"Bot-owner override for this server: simultaneous encounter limit changed from **{previous}** to **{limit}**. Other servers and the bot-wide administrator ceiling are unchanged.")

    @pokemon_owner_set.command(name="globalconcurrency")
    async def global_concurrency(self,ctx,limit:int):
        """Set the concurrency ceiling for ordinary server administrators."""
        if not 1<=limit<=5:await ctx.send("Use a global concurrency limit from 1–5.");return
        previous=int(await self.config.maximum_concurrency());await self.config.maximum_concurrency.set(limit)
        await ctx.send(f"Bot-wide server-admin concurrency ceiling changed from **{previous}** to **{limit}** simultaneous encounters. Existing bot-owner server overrides are unchanged.")

    @pokemon_set.command(name="pace")
    async def pace(self,ctx,setting:str):
        """Choose active, normal, or relaxed pace for the current mode.

        Timed mode (timer / encounter lifetime / battle lifetime / slots):
        active: 10m / 5m / 15m / 3; normal: 30m / 15m / 15m / 2;
        relaxed: 60m / 20m / 20m / 1.

        Activity mode:
        active: 5–9 activity points, 60-second cooldown.
        normal: 8–15 activity points, 120-second cooldown.
        relaxed: 18–30 activity points, 300-second cooldown.

        Bot-wide limits adjust presets; the confirmation shows effective values.
        This does not switch modes. Individual settings remain available for tuning;
        timer/lifetimes/slots mark timed pace custom, threshold/cooldown mark activity pace custom.
        Example: `[p]pokeset pace normal`.
        """
        await self.apply_pace(ctx,setting)

    @pokemon_set.command(name="threshold")
    async def threshold(self,ctx,minimum:int,maximum:int):
        """Set minimum and maximum activity points, up to 500.

        Minimum must not exceed maximum or fall below the bot-wide floor
        (8 by default). Example: `[p]pokeset threshold 18 30`.
        Only affects activity mode and marks pace as custom.
        """
        policy=await self.config.all();floor=policy["minimum_threshold"]
        if not floor<=minimum<=maximum<=500:await ctx.send(f"Use {floor}–500 with minimum <= maximum.");return
        section=self.config.guild(ctx.guild);old_min=int(await section.threshold_min());old_max=int(await section.threshold_max());await section.pace.set("custom")
        await section.threshold_min.set(minimum);await section.threshold_max.set(maximum)
        await section.threshold.set(random.SystemRandom().randrange(minimum,maximum+1));await ctx.send(f"This server: activity threshold changed from **{old_min}–{old_max}** to **{minimum}–{maximum} points**. Bot-wide floor: **{floor}**.")
    @pokemon_set.command(name="cooldown")
    async def cooldown(self,ctx,seconds:int):
        """Set the activity spawn cooldown in seconds, up to 86400.

        Must meet the bot-wide floor (120 seconds by default).
        Example: `[p]pokeset cooldown 300`. Marks activity pace as custom.
        """
        policy=await self.config.all();floor=policy["minimum_cooldown"]
        if not floor<=seconds<=86400:await ctx.send(f"Use {floor}–86400 seconds.");return
        section=self.config.guild(ctx.guild);previous=int(await section.spawn_cooldown());await section.pace.set("custom")
        await section.spawn_cooldown.set(seconds);await ctx.send(f"This server: activity spawn cooldown changed from **{previous}s** to **{seconds}s**. Bot-wide floor: **{floor}s**.")
    @pokemon_set.command(name="battleexpiry")
    async def battle_expiry(self,ctx,battle_minutes:int):
        """Set the battle time limit from 5–1440 minutes.

        Example: `[p]pokeset battleexpiry 15`.
        """
        if not 5<=battle_minutes<=1440:await ctx.send("Use 5–1440 minutes.");return
        section=self.config.guild(ctx.guild);previous=max(1,int(await section.battle_timeout())//60);await section.battle_timeout.set(battle_minutes*60);await section.spawn_profile.set("custom");await ctx.send(f"This server: battle lifetime changed from **{previous}m** to **{battle_minutes}m**.")
    @pokemon_set.command(name="encountertime")
    async def server_encounter_time(self,ctx,value:str):
        """Set encounter lifetime in minutes, or use default to inherit.

        Minutes must fit the bot-owner limits (1–15 by default).
        `inherit` and `reset` also restore the bot-wide default.
        Example: `[p]pokeset encountertime 10`.
        """
        policy=await self.config.all();minimum=effective_encounter_timeout({"encounter_timeout":0},policy)//60;maximum=effective_encounter_timeout({"encounter_timeout":10**9},policy)//60
        section=self.config.guild(ctx.guild);previous_raw=await section.encounter_timeout();previous=effective_encounter_timeout({"encounter_timeout":previous_raw},policy)//60
        if value.casefold() in {"default","inherit","reset"}:
            await section.encounter_timeout.set(None);await section.encounter_owner_override.set(False);await section.spawn_profile.set("custom");default=effective_encounter_timeout({"encounter_timeout":None},policy)//60
            await ctx.send(f"This server: wild encounter lifetime changed from **{previous}m** to the inherited bot-wide default of **{default}m**.");return
        try:minutes=int(value)
        except ValueError:await ctx.send(f"Use {minimum}–{maximum} minutes, or `default`.");return
        if not minimum<=minutes<=maximum:await ctx.send(f"Use {minimum}–{maximum} minutes, or `default`.");return
        await section.encounter_timeout.set(minutes*60);await section.encounter_owner_override.set(False);await section.spawn_profile.set("custom");await ctx.send(f"This server: wild encounter lifetime changed from **{previous}m** to a **{minutes}m server override**. Bot-wide defaults and limits are unchanged.")
    @pokemon_set.command(name="region",aliases=["through"])
    async def spawn_region(self,ctx,region:str=None):
        """Set the cumulative region limit for wild encounters.

        Choices: kanto (Gen 1), johto (Gens 1–2), hoenn (Gens 1–3),
        sinnoh (Gens 1–4), unova (Gens 1–5). Each includes earlier regions.
        Example: `[p]pokeset region johto` allows Kanto and Johto Pokemon.
        Run without a region to show this server's requested and active limits.
        Bot-owner limits still apply. Use `[p]pokeset generations` for exact
        generation subsets. This setting does not restrict owned Pokemon or Gyms.
        """
        section=self.config.guild(ctx.guild);allowed=await self.config.allowed_generations()
        if region is None:
            selected=await section.generations();effective=effective_generations(selected,allowed)
            await ctx.send(f"This server requested: **{generation_selection_label(selected)}**. Active: **{generation_selection_label(effective)}**. Use pokeset region kanto|johto|hoenn|sinnoh|unova. Exact subsets: pokeset generations <numbers>.");return
        try:selected=region_generations(region)
        except ValueError as exc:await ctx.send(str(exc));return
        if not set(selected)<=set(allowed):await ctx.send(f"The bot owner must enable generations {', '.join(map(str,selected))} first with pokemonownerset region {list(REGIONS)[max(selected)-1]} (or globalgenerations). Nothing changed.");return
        previous=await section.generations();await section.generations.set(selected)
        await ctx.send(f"This server: wild encounters changed from **{generation_selection_label(previous)}** to **{generation_selection_label(selected)}** (generations {', '.join(map(str,selected))}). Global collections, trainer progress, and other servers are preserved.")

    @pokemon_set.command(name="generations")
    async def generations(self,ctx,*values:int):
        """Choose one or more bot-enabled generation numbers, separated by spaces.

        Example: `[p]pokeset generations 1`. Run without numbers to list
        the generations currently allowed by the bot owner.
        """
        selected=sorted(set(values));allowed=await self.config.allowed_generations()
        if not selected or not set(selected)<=set(allowed):await ctx.send(f"Choose from bot-enabled generations: {', '.join(map(str,allowed))}.");return
        section=self.config.guild(ctx.guild);previous=sorted(set(await section.generations()));await section.generations.set(selected);old=", ".join(map(str,previous)) or "none";new=", ".join(map(str,selected));await ctx.send(f"This server: enabled generations changed from **{old}** to **{new}**. Bot-wide allowed generations are unchanged.")
    @pokemon_set.command(name="spawn")
    async def force_spawn(self,ctx,target:str=None):
        """Trigger a test encounter here, in a text channel, or with shiny.

        Omit the target to use this channel, or supply a channel mention or ID.
        Only the bot owner may use `shiny` to force a shiny encounter here.
        Example: `[p]pokeset spawn #pokemon`.
        """
        force_shiny=(target or "").casefold()=="shiny"
        owner=await self.bot.is_owner(ctx.author)
        if force_shiny and not owner:
            await ctx.send("Only the bot owner can force a shiny encounter.");return
        if target and not force_shiny:
            try:channel=await commands.TextChannelConverter().convert(ctx,target)
            except commands.BadArgument:
                await ctx.send("Choose a text channel, or use `pokemonset spawn shiny` as the bot owner.");return
        else:channel=ctx.channel
        conf=await self.config.guild(ctx.guild).all()
        async with self.lock(("spawn",ctx.guild.id)):
            policy=await self.config.all();active=await self.guild_encounters(ctx.guild.id,conf);limit=effective_concurrency(conf,policy)
            if len(active)>=limit:await ctx.send(f"This server is already using all {limit} active encounter slots.");return
            if channel.id in {int(raw.get("channel_id",0)) for raw in active.values()}:await ctx.send("This channel already has an active encounter or Gym battle.");return
            if not owner and conf["last_spawn_at"]:
                try:last=datetime.fromisoformat(conf["last_spawn_at"])
                except (TypeError,ValueError):last=None
                if conf.get("spawn_mode","timed")=="timed":
                    due=last+timedelta(minutes=effective_timer_minutes(conf,policy)) if last else None
                    remaining=max(0,round((due-datetime.now(timezone.utc)).total_seconds())) if due else 0
                    if remaining:await ctx.send(f"The server spawn timer is active for another {remaining}s.");return
                else:
                    policy=await self.config.all();_,_,cooldown=bounded_pace(conf["threshold_min"],conf["threshold_max"],conf["spawn_cooldown"],policy)
                    remaining=max(0,round((last+timedelta(seconds=cooldown)-datetime.now(timezone.utc)).total_seconds())) if last else 0
                    if remaining:await ctx.send(f"The activity spawn cooldown is active for another {remaining}s.");return
            await self.spawn(channel,force_shiny=force_shiny,automatic=False)
    @pokemon_owner_set.command(name="viprole")
    async def vip_role(self,ctx,guild_id:int=None,role_id:int=None):
        """Set or show the trusted guild and role for global VIP benefits."""
        if guild_id is None or role_id is None:
            current_guild=await self.config.vip_guild_id();current_role=await self.config.vip_role_id();await ctx.send(f"VIP guild ID: **{current_guild or 'not set'}** · role ID: **{current_role or 'not set'}**");return
        guild=self.bot.get_guild(guild_id);role=guild.get_role(role_id) if guild else None
        if guild is None or role is None:await ctx.send("The bot must be in that guild and the role ID must exist there.");return
        previous_guild=await self.config.vip_guild_id();previous_role=await self.config.vip_role_id();old_guild=previous_guild or "not set";old_role=previous_role or "not set";await self.config.vip_guild_id.set(guild_id);await self.config.vip_role_id.set(role_id);self.vip_cache.clear();await ctx.send(f"Bot-wide VIP source changed from guild **{old_guild}** / role **{old_role}** to **{guild.name}** / **{role.name}**. VIP capacity and monthly packs now use this role.")

    @pokemon_owner_set.command(name="vipclear")
    async def vip_clear(self,ctx):
        """Disable the trusted VIP role without removing prior rewards or Pokemon."""
        previous_guild=await self.config.vip_guild_id();previous_role=await self.config.vip_role_id();old_guild=previous_guild or "not set";old_role=previous_role or "not set";await self.config.vip_guild_id.set(None);await self.config.vip_role_id.set(None);self.vip_cache.clear();await ctx.send(f"Bot-wide VIP source changed from guild **{old_guild}** / role **{old_role}** to **disabled**. Existing collections and delivered supplies were not removed.")

    @pokemon_owner_set.command(name="vippack")
    async def vip_pack(self,ctx,balls:int,great_balls:int,ultra_balls:int,potions:int,revives:int):
        """Set the monthly VIP supply pack."""
        values=(balls,great_balls,ultra_balls,potions,revives)
        if any(value<0 or value>1000 for value in values) or not any(values):await ctx.send("Use five amounts from 0–1000, with at least one item.");return
        previous=vip_pack_values(await self.config.vip_monthly_pack());pack=dict(zip(("balls","great_ball","ultra_ball","potion","revive"),values));await self.config.vip_monthly_pack.set(pack);await ctx.send(f"Bot-wide monthly VIP pack changed from **{reward_summary(previous)}** to **{reward_summary(pack)}**. Previously delivered packs are unchanged.")

    @pokemon_owner_set.command(name="martprice")
    async def mart_price(self,ctx,item:str,price:int):
        """Set a bot-wide Poke Mart item price."""
        key=mart_item_key(item)
        if not key:await ctx.send("Choose pokeball, greatball, ultraball, potion, or revive.");return
        if not 1<=price<=1_000_000_000:await ctx.send("Use a price from 1 to 1,000,000,000 credits.");return
        prices=mart_prices(await self.config.mart_prices());previous=prices[key];prices[key]=price;await self.config.mart_prices.set(prices)
        await ctx.send(f"Bot-wide Poke Mart price for {MART_ITEMS[key][0]} changed from **{previous:,}** to **{price:,} credits**. This affects every server using this bot.")

    @pokemon_owner_set.command(name="pokedexstyle")
    async def default_pokedex_style(self,ctx,style:str=None):
        """Choose the default Pokedex style for users following the default."""
        current=resolve_style(await self.config.pokedex_default_style()).key
        if style is None:
            await ctx.send(f"Default Pokedex style: **{current}**. Choices: "+", ".join(POKEDEX_STYLES)+".")
            return
        style=style.casefold()
        if style not in POKEDEX_STYLES:
            await ctx.send("Unknown style. Choose: "+", ".join(POKEDEX_STYLES)+".")
            return
        await self.config.pokedex_default_style.set(style)
        await ctx.send(f"Bot-wide default Pokedex style changed from **{POKEDEX_STYLES[current].label}** to **{POKEDEX_STYLES[style].label}**. Existing personal choices are unchanged.")

    @pokemon_owner_set.command(name="globalstatus",aliases=["settings","status"])
    async def global_status(self,ctx):
        """Show all bot-wide Pokemon policies and owner limits."""
        policy=await self.config.all();minimum_timer=max(SERVER_TIMER_MINUTES[0],min(SERVER_TIMER_MINUTES[1],int(policy.get("minimum_timer",GLOBAL["minimum_timer"]))));prices=mart_prices(policy.get("mart_prices",{}));generations=", ".join(map(str,policy.get("allowed_generations",[1])))
        price_text=" · ".join(f"{MART_ITEMS[key][0]}: **{prices[key]:,}**" for key in list(MART_ITEMS)[:5])+" · All item prices: poke mart (paginated)."
        await ctx.send(
            f"**Pokemon bot-wide policy**\n"
            f"Fresh-install defaults: admin timer floor **{GLOBAL['minimum_timer']}m** · wild lifetime **{GLOBAL['encounter_timeout']//60}m** · Center cooldown **{GLOBAL['center_cooldown']//60}m** · admin concurrency ceiling **{GLOBAL['maximum_concurrency']}**\n"
            f"Timer limits: server administrators **{minimum_timer}–{SERVER_TIMER_MINUTES[1]:,}m** · bot-owner override **{OWNER_TIMER_MINUTES[0]}–{OWNER_TIMER_MINUTES[1]:,}m**\n"
            f"Encounter lifetime: bot-wide default **{effective_encounter_timeout({'encounter_timeout':None},policy)//60}m** · server range **{max(60,min(900,int(policy.get('minimum_encounter_timeout',60))))//60}–{max(60,min(900,int(policy.get('maximum_encounter_timeout',900))))//60}m** (owner-configured; hard range **1–15m**)\n"
            f"Inherited free-Center cooldown: current **{max(60,int(policy.get('center_cooldown',1800)))//60}m** · owner-set range **1–1,440m** · server-admin overrides **1–1,440m**\n"
            f"Activity-mode floors: **{policy.get('minimum_threshold',8)} points** · **{policy.get('minimum_cooldown',120)}s cooldown**\n"
            f"Concurrency limits: server-admin ceiling **{max(1,min(5,int(policy.get('maximum_concurrency',5))))}** (owner-set range **1–5**) · per-server owner override **1–5**\n"
            f"Allowed generations: **{generations}** · Rarity: **{policy.get('rarity_profile','friendly')}** · Special species: **{'enabled' if policy.get('allow_special_species') else 'event-only'}**\n"
            f"VIP benefits: guild **{policy.get('vip_guild_id') or 'not set'}** · role **{policy.get('vip_role_id') or 'not set'}** · storage **{STORAGE_CAPACITY}/{VIP_STORAGE_CAPACITY}** + **{PARTY_SIZE}** party · monthly {reward_summary(vip_pack_values(policy.get('vip_monthly_pack')))}\n"
            f"Default Pokedex style: **{resolve_style(policy.get('pokedex_default_style','retro')).label}**\n"
            f"Poke Mart prices: {price_text}"
        )

    @pokemon_owner_set.command(name="encountertime")
    async def encounter_time(self,ctx,minutes:int):
        """Set the inherited bot-wide wild encounter lifetime."""
        policy=await self.config.all();minimum=max(60,min(900,int(policy.get("minimum_encounter_timeout",60))))//60;maximum=max(minimum*60,min(900,int(policy.get("maximum_encounter_timeout",900))))//60
        if not minimum<=minutes<=maximum:await ctx.send(f"Use {minimum}–{maximum} minutes.");return
        previous=effective_encounter_timeout({"encounter_timeout":None},policy)//60;await self.config.encounter_timeout.set(minutes*60);await ctx.send(f"Bot-wide default wild encounter lifetime changed from **{previous}m** to **{minutes}m**. Servers using `default` inherit it; server overrides are unchanged.")

    @pokemon_owner_set.command(name="encounterlimits")
    async def encounter_limits(self,ctx,minimum:int,maximum:int):
        """Set server wild-encounter lifetime boundaries."""
        if not 1<=minimum<=maximum<=15:await ctx.send("Use a minimum and maximum from 1–15 minutes.");return
        old_min=int(await self.config.minimum_encounter_timeout())//60;old_max=int(await self.config.maximum_encounter_timeout())//60;current=int(await self.config.encounter_timeout());await self.config.minimum_encounter_timeout.set(minimum*60);await self.config.maximum_encounter_timeout.set(maximum*60)
        clamped=max(minimum*60,min(maximum*60,current));await self.config.encounter_timeout.set(clamped)
        clamp_note=f" Default clamped from **{current//60}m** to **{clamped//60}m**." if clamped!=current else f" Default remains **{clamped//60}m**.";await ctx.send(f"Bot-wide server encounter-lifetime range changed from **{old_min}–{old_max}m** to **{minimum}–{maximum}m**.{clamp_note}")

    @pokemon_owner_set.command(name="globallimits")
    async def global_limits(self,ctx,minimum_threshold:int,minimum_cooldown:int):
        """Set global spawn-rate floors."""
        if not 5<=minimum_threshold<=500 or not 60<=minimum_cooldown<=86400:await ctx.send("Threshold: 5–500; cooldown: 60–86400 seconds.");return
        old_threshold=int(await self.config.minimum_threshold());old_cooldown=int(await self.config.minimum_cooldown());await self.config.minimum_threshold.set(minimum_threshold);await self.config.minimum_cooldown.set(minimum_cooldown);await ctx.send(f"Bot-wide activity floors changed from **{old_threshold} points / {old_cooldown}s** to **{minimum_threshold} points / {minimum_cooldown}s**. Servers may only use slower settings.")

    @pokemon_owner_set.command(name="region")
    async def global_region(self,ctx,region:str):
        """Set the bot-wide region ceiling for wild encounters.

        Choices: kanto (Gen 1), johto (Gens 1–2), hoenn (Gens 1–3),
        sinnoh (Gens 1–4), unova (Gens 1–5). Each includes earlier regions.
        Example: `[p]pokemonownerset region unova` allows servers to select
        any region through Unova. Existing server selections are preserved;
        administrators opt in with `[p]pokeset region <region>`.
        """
        try:selected=region_generations(region)
        except ValueError as exc:await ctx.send(str(exc));return
        previous=await self.config.allowed_generations();await self.config.allowed_generations.set(selected)
        await ctx.send(f"Bot-wide wild-encounter availability changed from **{generation_selection_label(previous)}** to **{generation_selection_label(selected)}**. Existing server selections stay configured within this ceiling; use pokeset region in each server to opt in.")

    @pokemon_owner_set.command(name="globalgenerations")
    async def global_generations(self,ctx,*values:int):
        """Set bot-wide available generations."""
        selected=sorted(set(values))
        if not selected or any(value<1 or value>9 for value in selected):await ctx.send("Choose generations 1–9.");return
        previous=sorted(set(await self.config.allowed_generations()));await self.config.allowed_generations.set(selected);old=", ".join(map(str,previous)) or "none";new=", ".join(map(str,selected));await ctx.send(f"Bot-wide allowed generations changed from **{old}** to **{new}**. Server selections remain configured but are limited by this policy.")

    @pokemon_owner_set.command(name="rarity")
    async def rarity(self,ctx,profile:str):
        """Choose the global rarity profile."""
        profile=profile.casefold()
        if profile not in RARITY_PROFILES:await ctx.send("Choose friendly, standard, or challenging.");return
        previous=await self.config.rarity_profile();await self.config.rarity_profile.set(profile);await ctx.send(f"Bot-wide encounter rarity changed from **{previous}** to **{profile}**. This affects wild species weighting on every server.")

    @pokemon_owner_set.command(name="specials")
    async def specials(self,ctx,enabled:bool):
        """Allow or gate special species."""
        previous=bool(await self.config.allow_special_species());await self.config.allow_special_species.set(enabled);old="enabled" if previous else "event-only";new="enabled" if enabled else "event-only";await ctx.send(f"Bot-wide special-species policy changed from **{old}** to **{new}**. This affects every server.")

    @pokemon_owner_set.command(name="catalogsync")
    async def catalog_sync(self,ctx,generation:int):
        """Cache catalog data for a generation."""
        async with ctx.typing():
            try:count=await self.catalog.sync_generation(generation)
            except CatalogError as exc:await ctx.send(str(exc));return
        await ctx.send(f"Cached {count} generation {generation} species.")
    @pokemon_owner_set.command(name="resetplayer")
    async def reset_player(self,ctx,user:discord.Member,confirmation:str):
        """Reset one complete Pokemon profile.

        This permanently clears the trainer starter, collection, party, Pokedex, badges, inventory, and active Pokemon battle. The final argument must be `confirm`.
        """
        if confirmation.casefold()!="confirm":
            await ctx.send(f"This clears all Pokemon progress for {user.mention}. Run `{ctx.clean_prefix}pokemonownerset resetplayer {user.mention} confirm` to proceed.")
            return
        removed=await self.reset_player_data(user.id)
        for raw in removed:
            channel=self.bot.get_channel(int(raw.get("channel_id",0)))
            if channel:
                try:
                    message=await channel.fetch_message(int(raw["message_id"]));await message.edit(content="This battle ended because the trainer profile was reset.",view=None)
                except (discord.Forbidden,discord.NotFound,discord.HTTPException,KeyError,TypeError,ValueError):pass
        await ctx.send(f"Reset {user.mention}'s Pokemon profile. They can run `{ctx.clean_prefix}pokemon` to choose a new starter.")

    @pokemon_set.command(name="clear")
    async def clear_encounter(self,ctx):
        """End the encounter in this channel, or the server’s only encounter."""
        raw=None;eid=None
        async with self.lock("encounters"):
            encounters=await self.config.encounters();active=active_guild_encounters(encounters,ctx.guild.id)
            channel_id=int(getattr(getattr(ctx,"channel",None),"id",0))
            matches=[key for key,value in active.items() if int(value.get("channel_id",0))==channel_id]
            if matches:eid=matches[0]
            elif len(active)==1:eid=next(iter(active))
            elif len(active)>1:
                await ctx.send("Multiple encounters are active. Run this command in the channel whose encounter you want to end.");return
            if eid is not None:
                raw=encounters.pop(str(eid),None);await self.config.encounters.set(encounters);self.battles.pop(eid,None)
        if eid is not None:await self.clear_guild(ctx.guild.id,eid)
        if raw and not raw.get("battle") and raw.get("kind")!="gym":await self.expire_unclaimed_message(raw)
        elif raw:
            channel=self.bot.get_channel(int(raw.get("channel_id",0)))
            if channel:
                try:
                    message=await channel.fetch_message(int(raw["message_id"]))
                    await message.edit(content=None,embed=self.closed_encounter_embed(raw,staff=True),attachments=[],view=None)
                except (discord.Forbidden,discord.NotFound,discord.HTTPException,KeyError,TypeError,ValueError):pass
        await ctx.send("Active encounter cleared." if raw else "There is no active encounter to clear here.")
    @pokemon_set.command(name="enable")
    async def enable(self,ctx):
        """Enable wild encounters using this server's saved channels.

        Configure a channel first with `[p]pokeset channel #channel`.
        Use `[p]pokeset disable` to pause encounters without losing settings.
        """
        section=self.config.guild(ctx.guild)
        if not await section.channels():
            await ctx.send("Choose a spawn channel first with `"+ctx.clean_prefix+"pokeset channel #channel`.");return
        if await section.enabled():
            await ctx.send("Wild encounters are already enabled in this server.");return
        if await section.spawn_mode()=="timed":
            now=datetime.now(timezone.utc)
            try:due=datetime.fromisoformat(await section.next_spawn_at() or "")
            except (TypeError,ValueError):due=None
            if due is None or due.tzinfo is None or due<=now:
                conf=await section.all();policy=await self.config.all()
                await section.next_spawn_at.set(jittered_spawn_due(now,effective_timer_minutes(conf,policy)).isoformat())
        await section.enabled.set(True)
        await ctx.send("Wild encounters enabled in this server's configured channels.")

    @pokemon_set.command(name="disable")
    async def disable(self,ctx):
        """Pause wild encounters; use `[p]pokeset enable` to resume saved channels."""
        section=self.config.guild(ctx.guild);was_enabled=await section.enabled()
        await section.enabled.set(False)
        await ctx.send("Wild encounters disabled. Use `"+ctx.clean_prefix+"pokeset enable` to resume." if was_enabled else "Wild encounters are already disabled. Use `"+ctx.clean_prefix+"pokeset enable` to resume.")
    async def reset_player_data(self,user_id):
        await self.recover_trades();removed=[];cancelled=[]
        async with self.lock("trades"),self.lock(("user",user_id)),self.lock("encounters"):
            trades=await self.config.trades()
            for raw in trades.values():
                if raw.get("state") in {"lobby","review","offered","settling"} and user_id in {int(value) for value in (raw.get("offerer_id"),raw.get("recipient_id")) if value is not None}:raw["state"]="cancelled_deleted_user";cancelled.append(dict(raw))
            await self.config.trades.set(trades);await self.config.user_from_id(user_id).clear()
            avatars=getattr(self,'_battle_avatar_cache',{})
            for key in list(avatars):
                if key[0]==user_id:avatars.pop(key,None)
            encounters=await self.config.encounters()
            for key in list(encounters):
                raw=encounters[key]
                if int(raw.get("battle",{}).get("user_id",0))==user_id:
                    removed.append(dict(raw));encounters.pop(key);self.battles.pop(int(key),None)
            await self.config.encounters.set(encounters)
        for raw in removed:await self.clear_guild(int(raw["guild_id"]),int(raw.get("battle",{}).get("encounter_id",0)))
        for raw in cancelled:await self.close_trade_message(raw,"This Pokemon trade was cancelled because a trainer's data was deleted.")
        return removed

    async def red_delete_data_for_user(self,*,requester,user_id):
        await self.reset_player_data(user_id)
        for minutes in self.recent_trainers.values():
            for users in minutes.values():
                users.discard(user_id)
