import io
import json
from dataclasses import dataclass,replace
from pathlib import Path

import discord
from PIL import Image

from .data import SPECIES,experience_to_next
from .models import OwnedPokemon,pokemon_max_hp


@dataclass(frozen=True)
class Gym:
    key: str
    badge: str
    symbol: str
    leader: str
    city: str
    team: tuple
    region: str = "kanto"

    @property
    def species_id(self):return self.team[-1][0]

    @property
    def level(self):return self.team[-1][1]


KANTO_GYMS=(
    Gym("boulder","Boulder Badge","🪨","Brock","Pewter City",((74,12),(95,14))),
    Gym("cascade","Cascade Badge","💧","Misty","Cerulean City",((120,18),(121,21))),
    Gym("thunder","Thunder Badge","⚡","Lt. Surge","Vermilion City",((100,21),(25,18),(26,24))),
    Gym("rainbow","Rainbow Badge","🌈","Erika","Celadon City",((71,29),(114,24),(45,29))),
    Gym("soul","Soul Badge","☠️","Koga","Fuchsia City",((109,37),(89,39),(109,37),(110,43))),
    Gym("marsh","Marsh Badge","🔮","Sabrina","Saffron City",((64,38),(122,37),(49,38),(65,43))),
    Gym("volcano","Volcano Badge","🔥","Blaine","Cinnabar Island",((58,42),(77,40),(78,42),(59,47))),
    Gym("earth","Earth Badge","🌍","Giovanni","Viridian City",((111,45),(51,42),(31,44),(34,45),(112,50))),
)
JOHTO_GYMS=(
    Gym("zephyr","Zephyr Badge","🪽","Falkner","Violet City",((16,7),(17,9)),"johto"),
    Gym("hive","Hive Badge","🐞","Bugsy","Azalea Town",((11,14),(14,14),(123,16)),"johto"),
    Gym("plain","Plain Badge","⚪","Whitney","Goldenrod City",((35,18),(241,20)),"johto"),
    Gym("fog","Fog Badge","👻","Morty","Ecruteak City",((92,21),(93,21),(94,25),(93,23)),"johto"),
    Gym("storm","Storm Badge","👊","Chuck","Cianwood City",((57,27),(62,30)),"johto"),
    Gym("mineral","Mineral Badge","⚙️","Jasmine","Olivine City",((81,30),(81,30),(208,35)),"johto"),
    Gym("glacier","Glacier Badge","❄️","Pryce","Mahogany Town",((86,27),(87,29),(221,31)),"johto"),
    Gym("rising","Rising Badge","🐉","Clair","Blackthorn City",((148,37),(148,37),(148,37),(230,40)),"johto"),
)
REGION_GYMS={"kanto":KANTO_GYMS,"johto":JOHTO_GYMS}
for _region,_rows in json.loads(Path(__file__).with_name("regional_gyms.json").read_text(encoding="utf-8")).items():
    REGION_GYMS[_region]=tuple(Gym(key,badge,"🏅",leader,city,tuple(tuple(member) for member in team),_region) for key,badge,leader,city,team in _rows)
GYMS={gym.key:gym for gyms in REGION_GYMS.values() for gym in gyms}
COMPLETED_GYMS=set(GYMS)
GYM_LEADER_ASSETS={"boulder":"brock-frlg.png","cascade":"misty-frlg.png","thunder":"lt_surge-frlg.png","rainbow":"erika-frlg.png","soul":"koga-frlg.png","marsh":"sabrina-frlg.png","volcano":"blaine-frlg.png","earth":"giovanni-frlg.png"}

GYM_LEADER_ASSETS.update({gym.key:f"{gym.leader.lower()}-crystal.png" for gym in JOHTO_GYMS})

for _region in ("hoenn","sinnoh","unova"):
    for _gym in REGION_GYMS[_region]:GYM_LEADER_ASSETS[_gym.key]=f"{_gym.key}-staged.png"

GYM_LEADER_ASSETS.update({key:f"{key}-staged.png" for key in ("unova_chili","unova_cress")})

def gym_portrait_key(gym):
    if gym.key=="unova_trio" and gym.leader in {"Chili","Cress"}:return "unova_"+gym.leader.lower()
    return gym.key


def story_badges(conf):
    """Count only the completed prefix; preserve other earned badges unchanged."""
    earned=set(earned_badges(conf.get("badges",[])));progress=[]
    for gyms in REGION_GYMS.values():
        for gym in gyms:
            if gym.key not in earned:return progress
            progress.append(gym.key)
    return progress


def story_region(conf):
    earned=set(earned_badges(conf.get("badges",[])))
    return next((region for region,gyms in REGION_GYMS.items() if any(gym.key not in earned for gym in gyms)),"unova")


def campaign_unlocked(conf,region):
    if region not in REGION_GYMS:return False
    earned=set(earned_badges(conf.get("badges",[])))
    for earlier,gyms in REGION_GYMS.items():
        if earlier==region:return True
        if any(gym.key not in earned for gym in gyms):return False
    return False


def campaign_lock_message(conf,region):
    required=story_region(conf);earned=set(earned_badges(conf.get("badges",[])))
    count=sum(gym.key in earned for gym in REGION_GYMS[required])
    return f"{region.title()} is locked. Finish {required.title()}'s eight Gym badges first ({count}/8). Use poke gym region {required}."


def gym_region(conf):
    value=str(conf.get("gym_region","kanto")).casefold()
    value=value if value in REGION_GYMS else "kanto"
    return value if campaign_unlocked(conf,value) else story_region(conf)


@dataclass(frozen=True)
class WildArea:
    name: str
    badges: int
    low: int = 2
    high: int = 5
    landmark: str = ""


WILD_AREAS = (
    WildArea("Opening Route", 0),
    WildArea("Woodland Trail", 1),
    WildArea("River Path", 2),
    WildArea("Mountain Pass", 4),
    WildArea("Highlands", 6),
    WildArea("Summit", 8),
)


REGIONAL_LANDMARKS = {
    "sinnoh": (
        WildArea("Eterna Forest · Moss Rock", 1, landmark="moss"),
        WildArea("Mt. Coronet", 4, landmark="magnetic"),
        WildArea("Route 217 · Ice Rock", 6, landmark="ice"),
    ),
    "unova": (
        WildArea("Pinwheel Forest · Moss Rock", 1, landmark="moss"),
        WildArea("Chargestone Cave", 4, landmark="magnetic"),
        WildArea("Twist Mountain · Ice Rock", 6, landmark="ice"),
    ),
}


def unlocked_areas(conf):
    region = gym_region(conf)
    badges = set(story_badges(conf))
    count = sum(gym.key in badges for gym in REGION_GYMS[region])
    return [area for area in (*REGIONAL_LANDMARKS.get(region, ()), *WILD_AREAS) if area.badges <= count]


def scaled_wild_level(player_level, offset):
    return max(1, min(100, player_level + offset))


def party_level_range(conf):
    party = set(conf.get("party", ()))
    highest = max((int(member["level"]) for member in conf.get("collection", ())
                   if member.get("instance_id") in party and not member.get("in_daycare")), default=0)
    if highest:
        return scaled_wild_level(highest, -2), scaled_wild_level(highest, 2)
    return None


def selected_area(conf, levels=None, *, rng=None):
    areas = unlocked_areas(conf)
    area = areas[-1]
    low, high = levels or party_level_range(conf) or (area.low, area.high)
    # Landmarks affect evolution only. Visiting one never changes the spawn range.
    if rng is not None:
        landmarks = [candidate for candidate in areas if candidate.landmark]
        if landmarks:
            area = rng.choice([area, *landmarks])
    return replace(area, low=low, high=high)


def gym_leader_path(key):
    filename=GYM_LEADER_ASSETS.get(str(key))
    path=Path(__file__).with_name("assets")/"gym_leaders"/filename if filename else None
    return path if path and path.is_file() else None


def gym_leader_image(key):
    """Apply the source sprite's palette transparency for Discord and battle art."""
    path=gym_leader_path(key)
    if path is None:return None
    data=path.read_bytes()
    with Image.open(io.BytesIO(data)) as image:
        if image.convert("RGBA").getchannel("A").getextrema()[0]<255:return data
        output=io.BytesIO()
        if image.mode=="P":image.save(output,"PNG",transparency=image.getpixel((0,0)))
        else:
            image=image.convert("RGBA");background=image.getpixel((0,0))[:3]
            image.putdata([(*pixel[:3],0 if pixel[:3]==background else 255) for pixel in image.get_flattened_data()])
            image.save(output,"PNG")
        return output.getvalue()


def earned_badges(raw):
    known=set(GYMS)
    return [key for key in dict.fromkeys(raw or []) if key in known]


def next_gym(raw,region="kanto",context=None):
    badges=set(earned_badges(raw));gym=next((gym for gym in REGION_GYMS[region] if gym.key not in badges),None)
    if gym and gym.key=="unova_trio":
        conf=context or {};sid=conf.get("starter_species")
        if sid not in SPECIES:sid=next((item["species_id"] for item in conf.get("collection",[]) if item.get("origin")=="starter"),None)
        kind=SPECIES[sid].types[0] if sid in SPECIES else "water"
        leader,species={"grass":("Chili",513),"fire":("Cress",515)}.get(kind,("Cilan",511));gym=replace(gym,leader=leader,team=((506,12),(species,14)))
    return gym


def gym_by_key(value):
    key=(value or "").casefold().replace(" badge","").replace(" ","")
    for gym in GYMS.values():
        if key in {gym.key,gym.leader.casefold().replace(" ","").replace(".","")}:
            return gym
    return None


def gym_status_embed(user,conf,challenge_command="[p]poke gym challenge",leader_image_url=None):
    region=gym_region(conf);badges=[key for key in earned_badges(conf.get("badges",[])) if GYMS[key].region==region];upcoming=next_gym(badges,region,context=conf)
    embed=discord.Embed(title=f"{region.title()} Gym Challenge",color=discord.Color.gold())
    if leader_image_url:embed.set_thumbnail(url=leader_image_url)
    embed.add_field(name="Badges",value=f"{len(badges)}/{len(REGION_GYMS[region])}",inline=True)
    if upcoming:
        if upcoming.key in COMPLETED_GYMS:
            embed.add_field(name="Next challenge",value=f"{upcoming.leader} · {upcoming.city}",inline=True);embed.set_footer(text=f"Use {challenge_command} when your party is ready, or press Challenge {upcoming.leader} below.")
        else:
            embed.add_field(name="Next challenge · Locked",value=f"{upcoming.leader} · {upcoming.city}\nThis Gym is still under development.",inline=True);embed.set_footer(text="Only completed Gym Leader battles can be challenged.")
    else:
        embed.add_field(name="Journey",value=f"All eight {region.title()} badges earned.",inline=True)
        order=list(REGION_GYMS);following=order[order.index(region)+1] if order.index(region)+1<len(order) else None
        travel=f" Press Enter {following.title()} to continue." if following else " All five Gym campaigns complete."
        league=f" League: poke league {region}." if region in {"kanto","johto"} else " This region’s League is a later stage."
        embed.set_footer(text=f"You completed the {region.title()} Gym challenge."+travel+league)
    if upcoming:
        embed.add_field(name="Next badge",value=upcoming.badge,inline=True)
    return embed


def trainer_profile_embed(user,conf,max_collection):
    badges=earned_badges(conf.get("badges",[]))
    owned={item["instance_id"]:item for item in conf.get("collection",[])}
    lead=owned.get(conf.get("party",[None])[0]) if conf.get("party") else None
    name=getattr(user,"display_name",getattr(user,"name","Trainer"))
    embed=discord.Embed(title=f"{name}'s {'VIP ' if conf.get('vip') else ''}Trainer Profile",color=discord.Color.gold() if conf.get("vip") else discord.Color.red())
    if conf.get("vip"):embed.description="💎 SickGaming VIP Trainer · Expanded storage and monthly supplies"
    avatar=getattr(getattr(user,"display_avatar",None),"url",None)
    if avatar:embed.set_thumbnail(url=avatar)
    region = gym_region(conf)
    upcoming = next_gym(badges, region, context=conf)
    progress = f"{region.title()} · {sum(gym.key in badges for gym in REGION_GYMS[region])}/8"
    if upcoming:
        progress += f" · Next badge: {upcoming.badge}"
    embed.add_field(name=f"Badge Case · {len(badges)}/{len(GYMS)}",value=progress,inline=False)
    embed.add_field(name="Pokedex",value=f"{len(conf.get('pokedex_seen',[]))} seen · {len(conf.get('pokedex_caught',[]))} caught",inline=False)
    embed.add_field(name="Collection",value=f"{len(conf.get('collection',[]))}/{max_collection} Pokemon · {len(conf.get('party',[]))}/6 in party",inline=False)
    if lead:
        needed=experience_to_next(lead["species_id"],lead["level"])
        progress="MAX" if not needed else f"{lead.get('experience',0)}/{needed} XP"
        partner=OwnedPokemon.from_raw(lead);maximum=pokemon_max_hp(partner)
        current=maximum if partner.current_hp is None else partner.current_hp
        embed.add_field(name="Partner",value=f"{SPECIES[lead['species_id']].name} · Lv. {lead['level']}\nHP {current}/{maximum} · {progress}",inline=False)
    else:
        embed.add_field(name="Partner",value="Choose a starter to begin your journey.",inline=False)
    titles=[f"{key.replace('_',' ').title()}: {value.get('wins',0)}" for key,value in conf.get("league",{}).items() if value.get("wins",0)]
    if titles:embed.add_field(name="League victories",value=" · ".join(titles),inline=False)
    embed.set_footer(text=f"Story {len(story_badges(conf))}/40 · "+(f"Next: {upcoming.leader} in {upcoming.city}" if upcoming and upcoming.key in COMPLETED_GYMS else f"Next: {upcoming.leader} · Locked while under development" if upcoming else f"{gym_region(conf).title()} Gym challenge complete"))
    return embed
