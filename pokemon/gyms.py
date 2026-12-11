import io
from dataclasses import dataclass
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
GYMS={gym.key:gym for gym in KANTO_GYMS}
COMPLETED_GYMS=set(GYMS)
GYM_LEADER_ASSETS={"boulder":"brock-frlg.png","cascade":"misty-frlg.png","thunder":"lt_surge-frlg.png","rainbow":"erika-frlg.png","soul":"koga-frlg.png","marsh":"sabrina-frlg.png","volcano":"blaine-frlg.png","earth":"giovanni-frlg.png"}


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
        if image.mode!="P" or "transparency" in image.info:return data
        output=io.BytesIO()
        image.save(output,"PNG",transparency=image.getpixel((0,0)))
        return output.getvalue()


def earned_badges(raw):
    known=set(GYMS)
    return [key for key in dict.fromkeys(raw or []) if key in known]


def next_gym(raw):
    badges=set(earned_badges(raw))
    return next((gym for gym in KANTO_GYMS if gym.key not in badges),None)


def gym_by_key(value):
    key=(value or "").casefold().replace(" badge","").replace(" ","")
    for gym in KANTO_GYMS:
        if key in {gym.key,gym.leader.casefold().replace(" ","").replace(".","")}:
            return gym
    return None


def badge_case(raw):
    badges=set(earned_badges(raw))
    return " ".join(gym.symbol if gym.key in badges else "◻️" for gym in KANTO_GYMS)


def gym_status_embed(user,conf,challenge_command="[p]poke gym challenge",leader_image_url=None):
    badges=earned_badges(conf.get("badges",[]));upcoming=next_gym(badges)
    embed=discord.Embed(title="Kanto Gym Challenge",color=discord.Color.gold())
    if leader_image_url:embed.set_thumbnail(url=leader_image_url)
    names=", ".join(GYMS[key].badge for key in badges) or "No badges earned yet."
    embed.description=badge_case(badges)+"\n"+names
    embed.add_field(name="Badges",value=f"{len(badges)}/{len(KANTO_GYMS)}",inline=True)
    if upcoming:
        if upcoming.key in COMPLETED_GYMS:
            embed.add_field(name="Next challenge",value=f"{upcoming.leader} · {upcoming.city}",inline=True);embed.set_footer(text=f"Use {challenge_command} when your party is ready, or press Challenge {upcoming.leader} below.")
        else:
            embed.add_field(name="Next challenge · Locked",value=f"{upcoming.leader} · {upcoming.city}\nThis Gym is still under development.",inline=True);embed.set_footer(text="Only completed Gym Leader battles can be challenged.")
    else:
        embed.add_field(name="Journey",value="All eight Kanto badges earned.",inline=True)
        embed.set_footer(text="You completed the Kanto Gym challenge.")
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
    badge_names=", ".join(GYMS[key].badge for key in badges) or "No badges earned yet."
    embed.add_field(name=f"Badge Case · {len(badges)}/8",value=badge_case(badges)+"\n"+badge_names,inline=False)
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
    upcoming=next_gym(badges)
    embed.set_footer(text=(f"Next: {upcoming.leader} in {upcoming.city}" if upcoming and upcoming.key in COMPLETED_GYMS else f"Next: {upcoming.leader} · Locked while under development" if upcoming else "Kanto Gym challenge complete"))
    return embed
