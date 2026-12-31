"""Bounded Pokemon encounter and handheld battle rendering."""

import asyncio
import io
import random
import textwrap
import tempfile
from pathlib import Path
from urllib.parse import quote,urlparse

import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .archive_sprites import RenderError
from .data import MOVES, SPECIES, sprite
from .models import OwnedPokemon,pokemon_max_hp
from .evolution import HELD_ITEMS
from .gyms import GYM_LEADER_ASSETS,GYMS,REGION_GYMS,earned_badges,gym_leader_image
from .league import TRAINERS
from .gyms import gym_region
from .themes import battlefield, finish_card, regional_menu, sparkle
from .navigation import MENU_PAGES,menu_page

SPRITE_HOST = "raw.githubusercontent.com"
ITEM_SPRITES={key:key.replace("_","-") for key in ("poke_ball","great_ball","ultra_ball","potion","revive","fire_stone","water_stone","thunder_stone","leaf_stone","moon_stone","sun_stone","dawn_stone","dusk_stone","shiny_stone","metal_coat","kings_rock","dragon_scale","upgrade")}
ITEM_SPRITES["upgrade"]="up-grade"
MAX_SPRITE_BYTES = 2 * 1024 * 1024
MAX_RENDER_BYTES = 8 * 1024 * 1024
MAX_COVER_BYTES = 6 * 1024 * 1024
GYM_LEADER_SPRITES={key:Path(__file__).with_name("assets")/"gym_leaders"/filename for key,filename in GYM_LEADER_ASSETS.items()}
# Midtones for the monochrome Kanto sheet. Preserve its outlines and highlights.
KANTO_BADGE_COLORS = {
    "boulder": "#90805e", "cascade": "#249bd0", "thunder": "#e7a820",
    "rainbow": "#d95794", "soul": "#b45195", "marsh": "#dfa637",
    "volcano": "#d95535", "earth": "#519557",
}

KANTO_BADGE_SPRITES=Path(__file__).with_name("assets")/"badges-frlg.png"
JOHTO_BADGE_SPRITES=Path(__file__).with_name("assets")/"badges-crystal.png"
KANTO_COVERS = (
    ("Red Version","Nintendo_-_Game_Boy","Pokemon - Red Version (USA, Europe) (SGB Enhanced).png"),
    ("Blue Version","Nintendo_-_Game_Boy","Pokemon - Blue Version (USA, Europe) (SGB Enhanced).png"),
    ("Yellow Version","Nintendo_-_Game_Boy","Pokemon - Yellow Version - Special Pikachu Edition (USA, Europe) (CGB+SGB Enhanced).png"),
    ("Gold Version","Nintendo_-_Game_Boy_Color","Pokemon - Gold Version (USA, Europe) (SGB Enhanced) (GB Compatible).png"),
    ("Silver Version","Nintendo_-_Game_Boy_Color","Pokemon - Silver Version (USA, Europe) (SGB Enhanced) (GB Compatible).png"),
    ("Crystal Version","Nintendo_-_Game_Boy_Color","Pokemon - Crystal Version (USA).png"),
    ("FireRed Version","Nintendo_-_Game_Boy_Advance","Pokemon - FireRed Version (USA).png"),
    ("LeafGreen Version","Nintendo_-_Game_Boy_Advance","Pokemon - LeafGreen Version (USA).png"),
    ("HeartGold Version","Nintendo_-_Nintendo_DS","Pokemon - HeartGold Version (USA).png"),
    ("SoulSilver Version","Nintendo_-_Nintendo_DS","Pokemon - SoulSilver Version (USA).png"),
    ("Let’s Go, Pikachu! / Eevee!",None,"https://upload.wikimedia.org/wikipedia/en/4/47/Pok%C3%A9mon_Let%27s_Go%2C_Pikachu%21_and_Let%27s_Go%2C_Eevee%21.jpg"),
)
REGION_COVERS={
    'kanto':KANTO_COVERS[:3],
    'johto':KANTO_COVERS[3:6],
    'hoenn':tuple((name,'Nintendo_-_Game_Boy_Advance',f'Pokemon - {name} (USA, Europe).png') for name in ('Ruby Version','Sapphire Version')),
    'sinnoh':tuple((name,'Nintendo_-_Nintendo_DS',f'Pokemon - {name} (USA) (Rev 5).png') for name in ('Diamond Version','Pearl Version')),
    'unova':tuple((name,'Nintendo_-_Nintendo_DS',f'Pokemon - {name} (USA, Europe) (NDSi Enhanced).png') for name in ('Black Version','White Version')),
}

RETRO = [
    (15, 56, 15),
    (48, 98, 48),
    (139, 172, 15),
    (155, 188, 15),
    (202, 220, 159),
    (224, 238, 207),
    (68, 72, 56),
    (255, 255, 255),
]
ENCOUNTER_BACKDROPS = (
    ((116,190,232),(210,238,220),(116,170,104),(72,142,76),"hills"),
    ((118,201,224),(225,240,207),(103,166,91),(63,131,68),"forest"),
    ((244,185,112),(255,226,174),(180,139,82),(120,111,66),"sunset"),
    ((107,128,190),(194,196,224),(98,111,139),(61,83,91),"mountains"),
    ((184,221,241),(238,243,220),(157,191,116),(95,151,77),"meadow"),
    ((89,157,190),(187,222,218),(80,137,124),(52,107,91),"water"),
    ((204,174,224),(239,222,231),(143,119,162),(89,83,126),"mist"),
    ((236,213,146),(249,237,190),(190,159,91),(137,116,68),"plains"),
    ((119,183,160),(213,232,192),(82,137,92),(49,104,70),"grove"),
    ((145,194,227),(226,238,244),(137,160,171),(81,116,131),"coast"),
    ((221,156,126),(247,213,176),(159,112,82),(105,83,64),"canyon"),
    ((103,104,162),(190,176,210),(80,91,126),(48,67,86),"night"),
)


class BattleRenderer:
    def __init__(self, cache_dir: Path):
        self.archive = None
        self.cache_dir = cache_dir
        self.session = None
        self.lock = asyncio.Lock()
        self.render_slots = asyncio.Semaphore(2)

    async def close(self):
        if self.session and not self.session.closed:
            await self.session.close()

    async def _session(self):
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=20),
                cookie_jar=aiohttp.DummyCookieJar(),
                headers={"User-Agent": "Sick-Cogs-Pokemon/0.2"},
            )
        return self.session

    @staticmethod
    def _cached_bytes(path,limit):
        try:
            if 0<path.stat().st_size<=limit:return path.read_bytes()
        except OSError:pass
        return None

    @staticmethod
    def _cache_image(path,data):
        with Image.open(io.BytesIO(data)) as image:image.verify()
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,suffix='.tmp',delete=False) as stream:
                temporary=Path(stream.name);stream.write(data)
            temporary.replace(path)
        finally:
            if temporary is not None:temporary.unlink(missing_ok=True)

    async def get_sprite(self, species_id: int, *, back=False, shiny=False):
        if self.archive is not None:
            return await self.archive.get(species_id, back=back, shiny=shiny)
        variant = f"{species_id}-{'back' if back else 'front'}-{'shiny' if shiny else 'normal'}.png"
        path = self.cache_dir / variant
        cached=await asyncio.to_thread(self._cached_bytes,path,MAX_SPRITE_BYTES)
        if cached is not None:return cached
        url = sprite(species_id, back=back, shiny=shiny)
        if (urlparse(url).hostname or "").casefold() != SPRITE_HOST:
            raise RenderError("Sprite provider host is not allowed.")
        session = await self._session()
        try:
            async with session.get(url) as response:
                if response.status != 200:
                    raise RenderError(f"Sprite provider returned HTTP {response.status}.")
                if (response.url.host or "").casefold() != SPRITE_HOST:
                    raise RenderError("Sprite provider redirected to an untrusted host.")
                data = await response.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise RenderError("Sprite download failed.") from exc
        if not 0 < len(data) <= MAX_SPRITE_BYTES:
            raise RenderError("Sprite file size is invalid.")
        try:await asyncio.to_thread(self._cache_image,path,data)
        except Exception as exc:raise RenderError("Sprite image could not be cached.") from exc
        await self._prune()
        return data

    async def get_item_sprite(self,key):
        if key.startswith(("tm_","hm_","tutor_")):raise RenderError("Teaching items use local icons.")
        name=ITEM_SPRITES.get(str(key))
        if name is None:raise RenderError("Unknown Mart item sprite.")
        path=self.cache_dir/f"item-{name}.png"
        cached=await asyncio.to_thread(self._cached_bytes,path,MAX_SPRITE_BYTES)
        if cached is not None:return cached
        url=f"https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/{name}.png"
        session=await self._session()
        try:
            async with session.get(url) as response:
                if response.status!=200:raise RenderError(f"Item sprite provider returned HTTP {response.status}.")
                if (response.url.host or "").casefold()!=SPRITE_HOST:raise RenderError("Item sprite provider redirected to an untrusted host.")
                data=await response.read()
        except (aiohttp.ClientError,asyncio.TimeoutError) as exc:raise RenderError("Item sprite download failed.") from exc
        if not 0<len(data)<=MAX_SPRITE_BYTES:raise RenderError("Item sprite file size is invalid.")
        try:await asyncio.to_thread(self._cache_image,path,data)
        except Exception as exc:raise RenderError("Item sprite could not be cached.") from exc
        await self._prune();return data

    async def get_cover(self,entry):
        label,repo,path=entry;key=label.casefold().replace(" ","-").replace("!","").replace("/","-").replace(",","").replace("’","")
        cached=self.cache_dir/f"cover-{key}.img"
        data=await asyncio.to_thread(self._cached_bytes,cached,MAX_COVER_BYTES)
        if data is not None:return data
        url=path if repo is None else f"https://raw.githubusercontent.com/libretro-thumbnails/{repo}/master/Named_Boxarts/{quote(path)}"
        host=(urlparse(url).hostname or "").casefold()
        if host not in {"raw.githubusercontent.com","upload.wikimedia.org"}:raise RenderError("Cover-art provider host is not allowed.")
        session=await self._session()
        try:
            async with session.get(url) as response:
                if response.status!=200:raise RenderError(f"Cover-art provider returned HTTP {response.status}.")
                if (response.url.host or "").casefold() not in {"raw.githubusercontent.com","upload.wikimedia.org"}:raise RenderError("Cover art redirected to an untrusted host.")
                data=await response.read()
        except (aiohttp.ClientError,asyncio.TimeoutError) as exc:raise RenderError("Cover-art download failed.") from exc
        if not 0<len(data)<=MAX_COVER_BYTES:raise RenderError("Cover-art file size is invalid.")
        try:await asyncio.to_thread(self._cache_image,cached,data)
        except Exception as exc:raise RenderError("Cover-art image could not be cached.") from exc
        return data

    async def _prune(self):
        await asyncio.to_thread(self._prune_sync)

    def _prune_sync(self):
        files=[]
        for path in self.cache_dir.glob('*.png'):
            try:files.append((path.stat().st_mtime,path))
            except OSError:continue
        for _,path in sorted(files,reverse=True)[500:]:
            try:path.unlink()
            except OSError:pass

    async def _render(self, callback, *args):
        async with self.render_slots:
            return await asyncio.to_thread(callback, *args)

    async def encounter(self,species_id:int,level:int=5,gender:str="unknown",backdrop:int=0,expired:bool=False,shiny:bool=False):
        data=await self.get_sprite(species_id,shiny=shiny)
        try:
            return await self._render(self._encounter_sync,species_id,data,level,gender,backdrop,expired,shiny)
        except (OSError, ValueError) as exc:
            raise RenderError("Encounter rendering failed.") from exc

    async def starter(self,pokemon,trainer_name):
        data=await self.get_sprite(pokemon.species_id,shiny=pokemon.shiny)
        try:
            return await self._render(self._starter_sync,pokemon,data,trainer_name)
        except (OSError,ValueError) as exc:
            raise RenderError("Starter reveal rendering failed.") from exc

    async def starter_choice(self,species_id):
        data=await self.get_sprite(species_id)
        try:
            return await self._render(self._starter_sync,None,data,"",species_id)
        except (OSError,ValueError) as exc:
            raise RenderError("Starter selection rendering failed.") from exc

    async def party_card(self,pokemon,trainer_name):
        data=await asyncio.gather(*(self.get_sprite(item.species_id,shiny=item.shiny) for item in pokemon))
        try:return await self._render(self._party_card_sync,pokemon,data,trainer_name)
        except (OSError,ValueError) as exc:raise RenderError("Party card rendering failed.") from exc

    async def collection_card(self,pokemon,page,pages,total,trainer_name,party_slots=None):
        data=await asyncio.gather(*(self.get_sprite(item.species_id,shiny=item.shiny) for item in pokemon))
        try:return await self._render(self._collection_card_sync,pokemon,data,page,pages,total,trainer_name,party_slots)
        except (OSError,ValueError) as exc:raise RenderError("Collection card rendering failed.") from exc

    async def bag_card(self,items,trainer_name):
        async def item_data(key):
            try:return await self.get_item_sprite(key)
            except RenderError:return None
        data=await asyncio.gather(*(item_data(key) for key,_,_ in items))
        try:return await self._render(self._bag_card_sync,items,trainer_name,data)
        except (OSError,ValueError) as exc:raise RenderError("Poke Bag card rendering failed.") from exc

    async def mart_card(self,items,balance,currency,scope,department="Supplies"):
        async def item_data(key):
            try:return await self.get_item_sprite(key)
            except RenderError:return None
        data=await asyncio.gather(*(item_data(key) for key,_,_ in items))
        try:return await self._render(self._mart_card_sync,items,balance,currency,scope,data,department)
        except (OSError,ValueError) as exc:raise RenderError("Poke Mart card rendering failed.") from exc

    async def pokedex_registration(self,pokemon,trainer_name,registered_count,registered_total):
        data=await self.get_sprite(pokemon.species_id,shiny=pokemon.shiny)
        try:return await self._render(self._pokedex_registration_sync,pokemon,data,trainer_name,registered_count,registered_total)
        except (OSError,ValueError) as exc:raise RenderError("Pokedex registration rendering failed.") from exc

    @staticmethod
    def trainer_party(conf):
        owned={item["instance_id"]:item for item in conf.get("collection",[]) if "instance_id" in item}
        result=[]
        for identity in conf.get("party",[])[:6]:
            raw=owned.get(identity)
            if raw:
                try:result.append(OwnedPokemon.from_raw(raw))
                except (KeyError,TypeError,ValueError):continue
        return result

    async def main_menu(self,user_name,conf,style="retro",avatar_data=None):
        party=self.trainer_party(conf);lead=party[0] if party else None;data=None;cover_label=None
        if style=="modern" and REGION_COVERS[gym_region(conf)]:
            choices=REGION_COVERS[gym_region(conf)];entry=choices[(lead.species_id if lead else 0)%len(choices)]
            try:data=await self.get_cover(entry);cover_label=entry[0]
            except RenderError:pass
        if data is None and lead:
            try:data=await self.get_sprite(lead.species_id,shiny=lead.shiny)
            except RenderError:pass
        try:return await self._render(self._main_menu_sync,user_name,conf,lead,data,style,cover_label,avatar_data)
        except (OSError,ValueError) as exc:raise RenderError("Main-menu rendering failed.") from exc

    async def trainer_card(self,user_name,conf,style="retro"):
        party=self.trainer_party(conf)
        data=await asyncio.gather(*(self.get_sprite(item.species_id,shiny=item.shiny) for item in party))
        try:return await self._render(self._trainer_card_sync,user_name,conf,party,data,style)
        except (OSError,ValueError) as exc:raise RenderError("Trainer card rendering failed.") from exc

    async def pokemon_center(self,party,trainer_name,complete=False):
        party=list(party)[:6];data=await asyncio.gather(*(self.get_sprite(item.species_id,shiny=item.shiny) for item in party))
        try:return await self._render(self._pokemon_center_sync,party,data,trainer_name,complete)
        except (OSError,ValueError) as exc:raise RenderError("Pokemon Center rendering failed.") from exc

    async def progression(self,pokemon,evolved_from=None,move_key=None,pending=False,style="gba"):
        current=await self.get_sprite(pokemon.species_id,shiny=pokemon.shiny)
        previous=await self.get_sprite(evolved_from,shiny=pokemon.shiny) if evolved_from else None
        try:return await self._render(self._progression_sync,pokemon,current,previous,evolved_from,move_key,pending,style)
        except (OSError,ValueError) as exc:raise RenderError("Progression rendering failed.") from exc

    async def battle(self, battle, avatar_data=None):
        if battle.state!="active":
            participant_sprites=None
            if battle.state=="won" and battle.gym_key:
                used=[item for item in battle.party if item.instance_id in battle.participants]
                winner=battle.victory_player()
                if all(item.instance_id!=winner.instance_id for item in used):used.append(winner)
                result_sprite=await asyncio.gather(*(self.get_sprite(item.species_id,shiny=item.shiny) for item in used))
            elif battle.state=="won":
                result_sprite=await self.get_sprite(battle.wild_species_id,shiny=battle.wild_shiny)
                used=[item for item in battle.party if item.instance_id in battle.participants]
                winner=battle.victory_player()
                if all(item.instance_id!=winner.instance_id for item in used):used.append(winner)
                participant_sprites=await asyncio.gather(*(self.get_sprite(item.species_id,shiny=item.shiny) for item in used))
            else:
                result_sprite=await self.get_sprite(battle.wild_species_id,shiny=battle.wild_shiny)
            ball_sprite=None
            if battle.state=="caught" and battle.last_ball in {"poke_ball","great_ball","ultra_ball"}:
                try:ball_sprite=await self.get_item_sprite(battle.last_ball)
                except RenderError:pass
            try:
                if battle.state=="won" and battle.gym_key:return await self._render(self._gym_victory_sync,battle,result_sprite,avatar_data)
                return await self._render(self._battle_result_sync,battle,result_sprite,avatar_data,ball_sprite,participant_sprites)
            except (OSError,ValueError) as exc:raise RenderError("Battle result rendering failed.") from exc
        front = await self.get_sprite(battle.effect_species_id(False),shiny=battle.wild_shiny)
        try:
            back = await self.get_sprite(
                battle.effect_species_id(True), back=True, shiny=battle.player.shiny
            )
        except RenderError:
            back = await self.get_sprite(
                battle.effect_species_id(True), shiny=battle.player.shiny
            )
        try:
            return await self._render(self._battle_sync, battle, front, back, avatar_data)
        except (OSError, ValueError) as exc:
            raise RenderError("Battle rendering failed.") from exc

    @staticmethod
    def _open(data, size, *, trim=False, upscale=False):
        image = Image.open(io.BytesIO(data)).convert("RGBA")
        if trim:
            bounds=image.getchannel("A").getbbox()
            if bounds:image=image.crop(bounds)
        maximum_width,maximum_height=size
        scale=min(maximum_width/max(1,image.width),maximum_height/max(1,image.height))
        if not upscale:scale=min(1.0,scale)
        else:scale=min(3.5,scale)
        target=(max(1,round(image.width*scale)),max(1,round(image.height*scale)))
        if target!=image.size:image=image.resize(target,Image.Resampling.NEAREST)
        return image

    @staticmethod
    def _save(image):
        output = io.BytesIO()
        image.save(output, "PNG", optimize=True)
        if output.tell() > MAX_RENDER_BYTES:
            raise RenderError("Rendered image exceeds Discord's upload limit.")
        output.seek(0)
        return output

    @staticmethod
    def _dialogue(draw,text,origin,width=88,max_lines=2,size=16):
        lines=[]
        for paragraph in str(text).splitlines() or [""]:
            lines.extend(textwrap.wrap(" ".join(paragraph.split()),width=width,break_long_words=False,break_on_hyphens=False) or [""])
        font=ImageFont.load_default(size=size);x,y=origin
        for index,line in enumerate(lines[:max_lines]):draw.text((x,y+index*(size+3)),line,fill=RETRO[0],font=font)

    @staticmethod
    def _gender_mark(draw,origin,gender,fill=RETRO[0],width=1):
        x,y=origin
        if gender=="male":
            draw.ellipse((x,y+5,x+7,y+12),outline=fill,width=width);draw.line((x+6,y+6,x+12,y),fill=fill,width=width)
            draw.line((x+9,y,x+12,y,x+12,y+3),fill=fill,width=width)
        elif gender=="female":
            draw.ellipse((x,y+3,x+7,y+10),outline=fill,width=width);draw.line((x+3,y+10,x+3,y+17),fill=fill,width=width);draw.line((x,y+14,x+7,y+14),fill=fill,width=width)
        else:draw.line((x,y+9,x+9,y+9),fill=fill,width=width)

    @staticmethod
    def _pokeball(draw,center,radius,dimmed=False):
        cx,cy=center;box=(cx-radius,cy-radius,cx+radius,cy+radius)
        shell=(151,154,148) if dimmed else RETRO[7]
        top=(95,99,96) if dimmed else (205,63,58)
        band=(54,58,55) if dimmed else RETRO[0]
        stroke=max(2,radius//5)
        draw.ellipse(box,fill=shell,outline=band,width=stroke)
        draw.pieslice(box,180,360,fill=top,outline=band,width=stroke)
        draw.rectangle((cx-radius+stroke,cy-2,cx+radius-stroke,cy+2),fill=band)
        button=max(3,radius//3)
        draw.ellipse((cx-button,cy-button,cx+button,cy+button),fill=shell,outline=band,width=2)
        inner=max(1,button//2)
        draw.ellipse((cx-inner,cy-inner,cx+inner,cy+inner),fill=RETRO[5] if not dimmed else shell,outline=RETRO[1] if not dimmed else band,width=2)

    @staticmethod
    def _party_markers(draw,states,origin):
        x,y=origin
        for index,conscious in enumerate(list(states)[:6]):
            BattleRenderer._pokeball(draw,(x+34*index,y),10,dimmed=not conscious)

    @staticmethod
    def _battle_party_markers(draw,battle):
        player_states=[]
        for pokemon in battle.party[:6]:
            hp=battle.player_hp if pokemon.instance_id==battle.player.instance_id else battle.party_hp.get(pokemon.instance_id,0)
            player_states.append(int(hp)>0)
        BattleRenderer._party_markers(draw,player_states,(450,374))
        if battle.battle_kind=="gym":
            BattleRenderer._party_markers(draw,(index>=battle.opponent_index for index in range(battle.opponent_total)),(60,140))

    def _starter_sync(self,pokemon,data,trainer_name,choice_species_id=None):
        canvas=Image.new("RGB",(800,450),(224,227,222));draw=ImageDraw.Draw(canvas)
        # Original retro research lab inspired by the early games: stocked shelves and woodwork.
        draw.rectangle((0,0,800,245),fill=(218,222,216))
        for y in range(24,246,28):draw.line((0,y,800,y),fill=(178,185,181),width=2)
        # Computer workstation on the left.
        draw.rectangle((24,145,245,226),fill=(119,124,126),outline=RETRO[0],width=5)
        draw.rectangle((42,35,222,145),fill=(92,98,101),outline=RETRO[0],width=5)
        draw.rectangle((57,49,207,125),fill=(126,183,177),outline=RETRO[0],width=4)
        draw.rectangle((76,162,207,186),fill=(179,184,181),outline=RETRO[0],width=3)
        for x in range(85,199,18):draw.line((x,168,x+9,168),fill=RETRO[1],width=3)
        draw.rectangle((48,193,221,215),fill=(78,84,87),outline=RETRO[0],width=3)
        for x,color in ((61,(151,157,154)),(91,(124,143,145)),(121,(167,153,117)),(151,(151,157,154))):draw.ellipse((x,197,x+13,210),fill=color,outline=RETRO[0],width=2)
        # Stocked research shelving on the right.
        left,right=555,775
        draw.rectangle((left,20,right,235),fill=(112,118,122),outline=RETRO[0],width=5)
        for shelf_y in (65,112,159,206):draw.rectangle((left+7,shelf_y,right-7,shelf_y+8),fill=(75,82,86),outline=RETRO[0],width=2)
        for row_y in (32,79,126,173):
            for column,color in enumerate(((165,168,163),(125,151,158),(172,157,117),(145,148,145))):
                x=left+14+column*47;draw.rectangle((x,row_y,x+29,row_y+29),fill=color,outline=RETRO[0],width=2)
        # Muted region survey and evolution research displays.
        panel=(213,222,216);ink=(74,105,108);accent=(111,145,140)
        draw.rectangle((275,40,390,165),fill=panel,outline=RETRO[0],width=4)
        draw.text((287,48),"REGION SURVEY",fill=ink,font=ImageFont.load_default(size=11))
        draw.polygon(((297,83),(315,69),(335,77),(349,67),(371,82),(361,98),(371,111),(351,126),(333,119),(317,137),(295,124),(304,105),(290,96)),fill=(157,178,164),outline=ink)
        draw.line((301,111,321,101,337,106,354,90,367,93),fill=(224,227,218),width=3)
        for x,y in ((304,91),(322,119),(347,82),(356,111)):draw.ellipse((x-3,y-3,x+3,y+3),fill=(173,151,99),outline=ink)
        draw.rectangle((405,40,520,165),fill=panel,outline=RETRO[0],width=4)
        draw.text((417,48),"EVOLUTION",fill=ink,font=ImageFont.load_default(size=11))
        draw.line((425,105,497,105),fill=accent,width=3)
        for x in (449,481):draw.polygon(((x-5,101),(x,105),(x-5,109)),fill=accent)
        draw.ellipse((416,94,434,112),fill=(139,162,158),outline=ink,width=2)
        draw.ellipse((443,89,466,113),fill=(126,153,151),outline=ink,width=2)
        draw.polygon(((447,91),(451,80),(456,90),(462,81),(464,94)),fill=(126,153,151),outline=ink)
        draw.ellipse((476,84,505,113),fill=(112,142,145),outline=ink,width=2)
        draw.polygon(((480,87),(484,73),(491,84),(499,74),(502,90)),fill=(112,142,145),outline=ink)
        draw.line((420,137,506,137),fill=(139,151,148),width=2)
        draw.line((432,145,493,145),fill=(139,151,148),width=2)
        draw.rectangle((0,235,800,350),fill=(222,226,223))
        for x in range(-160,961,80):draw.line((400,235,x,350),fill=(184,191,188),width=2)
        for y in (270,310):draw.line((0,y,800,y),fill=(184,191,188),width=2)
        # A broad wooden presentation table holds the two unchosen starter balls.
        draw.polygon(((165,258),(635,258),(700,350),(100,350)),fill=(132,82,48),outline=RETRO[0])
        draw.polygon(((180,245),(620,245),(650,280),(150,280)),fill=(189,125,67),outline=RETRO[0])
        draw.line((180,258,620,258),fill=(231,170,94),width=5)
        self._pokeball(draw,(255,276),34)
        self._pokeball(draw,(545,276),34)
        image=self._open(data,(250,220),trim=True,upscale=True)
        canvas.paste(image,(400-image.width//2,310-image.height),image)
        species=SPECIES[choice_species_id or pokemon.species_id]
        draw.rounded_rectangle((20,350,780,440),12,fill=RETRO[5],outline=RETRO[0],width=5)
        if choice_species_id is not None:
            draw.text((45,370),f"Would you like {species.name}?",fill=RETRO[0],font=ImageFont.load_default(size=25))
            draw.text((45,407),"Use Previous and Next, then choose your partner.",fill=RETRO[1],font=ImageFont.load_default(size=18))
        else:
            trainer=" ".join(str(trainer_name).split())[:24] or "Trainer"
            draw.text((45,370),f"{trainer} received {species.name}!",fill=RETRO[0],font=ImageFont.load_default(size=26))
            draw.text((45,407),f"Lv.{pokemon.level}",fill=RETRO[1],font=ImageFont.load_default(size=18))
            self._gender_mark(draw,(84,410),pokemon.gender,RETRO[1])
            draw.text((104,407),"Your journey begins.",fill=RETRO[1],font=ImageFont.load_default(size=18))
        return self._save(canvas)

    def _party_card_sync(self,pokemon,data,trainer_name):
        canvas=Image.new("RGB",(1200,360),(236,205,105));draw=ImageDraw.Draw(canvas)
        for y in range(360):
            ratio=y/359;draw.line((0,y,1200,y),fill=(int(246-66*ratio),int(220-74*ratio),int(132-63*ratio)))
        draw.rounded_rectangle((20,18,1180,342),20,fill=(255,244,194),outline=(92,66,25),width=5)
        trainer=" ".join(str(trainer_name).split())[:24] or "Trainer"
        draw.text((46,34),f"{trainer}'s Party",fill=(92,66,25),font=ImageFont.load_default(size=28))
        self._pokeball(draw,(1138,56),26)
        slots=list(zip(pokemon,data))
        for index in range(6):
            left=38+188*index;cx=left+86;top=78
            draw.rounded_rectangle((left,top,left+172,top+238),16,fill=(242,224,157),outline=(126,91,34),width=3)
            draw.ellipse((cx-66,top+137,cx+66,top+181),fill=(190,151,62),outline=(104,75,28),width=3)
            if index>=len(slots):
                draw.text((cx-32,top+99),"EMPTY",fill=(143,118,67),font=ImageFont.load_default(size=16));continue
            item,raw=slots[index];image=self._open(raw,(142,132),trim=True,upscale=True)
            canvas.paste(image,(cx-image.width//2,top+166-image.height),image)
            species=SPECIES[item.species_id];maximum=pokemon_max_hp(item);current=maximum if item.current_hp is None else item.current_hp
            name=item.nickname or species.name;draw.text((left+10,top+10),f"{index+1}. {name}",fill=(61,48,25),font=ImageFont.load_default(size=16))
            if item.shiny:draw.text((left+10,top+34),"SHINY",fill=(126,91,34),font=ImageFont.load_default(size=12))
            draw.text((left+10,top+190),f"Lv.{item.level}",fill=(82,62,29),font=ImageFont.load_default(size=15))
            draw.text((left+10,top+211),f"HP {current}/{maximum}",fill=(82,62,29),font=ImageFont.load_default(size=14))
            self._gender_mark(draw,(left+145,top+207),item.gender,(82,62,29))
        return self._save(canvas)

    @staticmethod
    def _mart_icon(draw,key,center):
        x,y=center
        if key in {"poke_ball","great_ball","ultra_ball"}:
            colors={"poke_ball":(205,63,58),"great_ball":(55,103,170),"ultra_ball":(55,55,48)};color=colors[key]
            draw.ellipse((x-25,y-25,x+25,y+25),fill=color,outline=(42,70,58),width=3);draw.rectangle((x-24,y-2,x+24,y+6),fill=(245,239,207));draw.ellipse((x-7,y-7,x+7,y+7),fill=(245,239,207),outline=(42,70,58),width=2)
        elif key in {"potion","revive"}:
            color=(205,90,119) if key=="potion" else (238,190,64);draw.rounded_rectangle((x-17,y-19,x+17,y+25),7,fill=color,outline=(42,70,58),width=3);draw.rectangle((x-9,y-28,x+9,y-18),fill=(225,231,216),outline=(42,70,58),width=2);draw.line((x-9,y+2,x+9,y+2),fill=(245,239,207),width=4)
        elif key.startswith(("tm_","hm_","tutor_")) or key=="heart_scale":
            draw.ellipse((x-22,y-22,x+22,y+22),fill=(145,186,187),outline=(42,70,58),width=3);draw.text((x,y),key.split("_")[0].upper() if key!="heart_scale" else "HS",fill=(42,70,58),font=ImageFont.load_default(size=17),anchor="mm")
        elif key in HELD_ITEMS:
            draw.ellipse((x-22,y-22,x+22,y+22),fill=(201,177,97),outline=(42,70,58),width=3)
            draw.text((x,y),{"metal_coat":"M","kings_rock":"K","dragon_scale":"D","upgrade":"U"}.get(key,"".join(word[0] for word in key.split("_")[:2]).upper()),fill=(42,70,58),font=ImageFont.load_default(size=24),anchor="mm")
        else:
            palettes={"fire_stone":((126,48,31),(226,78,39),(255,177,72)),"water_stone":((34,78,142),(52,132,211),(151,219,255)),"thunder_stone":((156,111,18),(239,190,32),(255,242,116)),"leaf_stone":((42,104,53),(72,154,70),(166,218,111)),"moon_stone":((69,58,111),(125,104,170),(206,190,232)),"sun_stone":((167,72,15),(241,142,34),(255,225,110)),"dawn_stone":((51,116,115),(93,197,186),(157,245,230)),"dusk_stone":((60,39,88),(114,74,153),(164,117,202)),"shiny_stone":((129,109,42),(217,189,88),(255,238,182))};dark,base,glow=palettes[key]
            layers=(((0,-29),(22,-8),(17,23),(-17,23),(-22,-8)),((0,-23),(17,-6),(13,18),(-13,18),(-17,-6)),((-2,-17),(11,-5),(8,10),(-8,10),(-11,-5)))
            for points,color in zip(layers,(dark,base,glow)):
                polygon=[(x+dx,y+dy) for dx,dy in points];draw.polygon(polygon,fill=color)
            outer=[(x+dx,y+dy) for dx,dy in layers[0]];draw.line(outer+[outer[0]],fill=(42,70,58),width=3)
            spots={"fire_stone":[(-8,-5,4),(8,7,3)],"water_stone":[(-7,5,4),(8,-8,3),(10,10,2)],"thunder_stone":[(-9,9,3),(9,-8,3)],"leaf_stone":[(-9,-4,3),(9,8,3)],"moon_stone":[(-8,-5,5),(8,8,4),(7,-12,2)],"sun_stone":[(-10,-8,3),(10,-8,3),(0,10,5)]}.get(key,[(0,0,4)])
            for dx,dy,radius in spots:draw.ellipse((x+dx-radius,y+dy-radius,x+dx+radius,y+dy+radius),fill=dark,outline=base,width=1)
            if key=="fire_stone":draw.line((x-5,y+14,x+3,y+2,x-2,y-7,x+8,y-17),fill=(255,232,139),width=3)
            elif key=="water_stone":
                for dx,dy,radius in ((-8,-10,3),(7,2,2),(1,13,2)):draw.ellipse((x+dx-radius,y+dy-radius,x+dx+radius,y+dy+radius),outline=(225,248,255),width=2)
            elif key=="thunder_stone":draw.line((x+7,y-17,x-4,y-3,x+3,y-3,x-8,y+16),fill=(255,255,218),width=4)
            elif key=="leaf_stone":draw.line((x,y-18,x,y+16),fill=(215,239,155),width=3);draw.line((x,y-7,x-9,y-13,x,y-2,x+10,y-9,x,y+5,x-9,y+11),fill=(215,239,155),width=2)
            else:draw.ellipse((x-5,y-14,x+1,y-8),fill=(238,226,250));draw.ellipse((x+7,y-2,x+10,y+1),fill=(238,226,250))

    def _bag_card_sync(self,items,trainer_name,item_data=None):
        rows=max(1,(len(items)+1)//2);height=112+rows*72
        canvas=Image.new("RGB",(640,height),(225,217,177));draw=ImageDraw.Draw(canvas)
        draw.rounded_rectangle((12,12,628,height-12),14,fill=(245,239,207),outline=(54,83,70),width=4)
        trainer=" ".join(str(trainer_name).split())[:24] or "Trainer"
        draw.text((28,27),f"{trainer.upper()}'S POKE BAG",fill=(42,70,58),font=ImageFont.load_default(size=23))
        if not items:draw.text((28,86),"Your Bag is empty.",fill=(65,91,78),font=ImageFont.load_default(size=18))
        for index,(key,label,count) in enumerate(items):
            left=26+296*(index%2);top=70+72*(index//2)
            draw.rounded_rectangle((left,top,left+288,top+64),9,fill=(221,229,200),outline=(78,105,88),width=2)
            data=item_data[index] if item_data and index<len(item_data) else None
            if data:
                icon=self._open(data,(42,42),trim=True,upscale=True);canvas.paste(icon,(left+28-icon.width//2,top+32-icon.height//2),icon)
            else:self._mart_icon(draw,key,(left+29,top+32))
            font=ImageFont.load_default(size=16)
            while draw.textlength(label,font=font)>218:font=ImageFont.load_default(size=font.size-1)
            draw.text((left+59,top+11),label,fill=(42,70,58),font=font)
            draw.text((left+59,top+36),f"x{count:,}",fill=(65,91,78),font=ImageFont.load_default(size=17))
        draw.text((28,height-35),"OWNED ITEMS",fill=(65,91,78),font=ImageFont.load_default(size=12))
        return self._save(canvas)

    def _mart_card_sync(self,items,balance,currency,scope,item_data=None,department='Supplies'):
        rows=max(1,(len(items)+1)//2);height=140+rows*70
        canvas=Image.new('RGB',(640,height),(225,217,177));draw=ImageDraw.Draw(canvas)
        draw.rounded_rectangle((12,12,628,height-12),14,fill=(245,239,207),outline=(54,83,70),width=4)
        draw.text((28,25),'POKE MART - '+department.upper(),fill=(42,70,58),font=ImageFont.load_default(size=21))
        draw.text((28,55),f'Balance: {balance:,} {currency}',fill=(55,80,68),font=ImageFont.load_default(size=18))
        if not items:draw.text((28,108),'No matching items. Try another search.',fill=(55,80,68),font=ImageFont.load_default(size=17))
        for index,(key,label,price) in enumerate(items):
            left=26+296*(index%2);top=88+70*(index//2)
            draw.rounded_rectangle((left,top,left+288,top+62),9,fill=(221,229,200),outline=(78,105,88),width=2)
            data=item_data[index] if item_data and index<len(item_data) else None
            if data:
                icon=self._open(data,(40,40),trim=True,upscale=True);canvas.paste(icon,(left+28-icon.width//2,top+31-icon.height//2),icon)
            else:self._mart_icon(draw,key,(left+29,top+31))
            font=ImageFont.load_default(size=16)
            while draw.textlength(label,font=font)>218:font=ImageFont.load_default(size=font.size-1)
            draw.text((left+59,top+10),label,fill=(42,70,58),font=font)
            draw.text((left+59,top+34),f'{price:,} {currency}'[:31],fill=(55,80,68),font=ImageFont.load_default(size=16))
        draw.text((28,height-33),f'{scope.upper()} BANK - CHOOSE AN ITEM, THEN PRESS BUY',fill=(65,91,78),font=ImageFont.load_default(size=12))
        return self._save(canvas)

    def _collection_card_sync(self,pokemon,data,page,pages,total,trainer_name,party_slots=None):
        canvas=Image.new("RGB",(900,720),(225,217,177));draw=ImageDraw.Draw(canvas)
        for y in range(720):
            ratio=y/719;draw.line((0,y,900,y),fill=(int(240-36*ratio),int(230-40*ratio),int(181-34*ratio)))
        draw.rounded_rectangle((20,18,880,702),18,fill=(245,239,207),outline=(54,83,70),width=5)
        trainer=" ".join(str(trainer_name).split())[:24] or "Trainer"
        draw.text((44,34),f"{trainer}'s Collection · {total} POKEMON",fill=(42,70,58),font=ImageFont.load_default(size=28))
        draw.text((735,43),f"PAGE {page}/{pages}",fill=(65,91,78),font=ImageFont.load_default(size=16))
        party_slots=party_slots or [None]*len(pokemon)
        for index,(item,raw) in enumerate(zip(pokemon,data)):
            col=index%3;row=index//3;left=43+280*col;top=82+198*row;cx=left+127
            draw.rounded_rectangle((left,top,left+254,top+178),14,fill=(221,229,200),outline=(78,105,88),width=3)
            draw.ellipse((cx-69,top+102,cx+69,top+145),fill=(169,188,132),outline=(76,104,76),width=2)
            image=self._open(raw,(142,120),trim=True,upscale=True);canvas.paste(image,(cx-image.width//2,top+126-image.height),image)
            species=SPECIES[item.species_id];name=item.nickname or species.name;number=(page-1)*9+index+1
            shiny=" · SHINY" if item.shiny else ""
            draw.text((left+12,top+152),f"{number}. {name}",fill=(42,70,58),font=ImageFont.load_default(size=19))
            level_text=f"Lv. {item.level}";level_font=ImageFont.load_default(size=19);level_x=left+176
            draw.text((level_x,top+152),level_text,fill=(42,70,58),font=level_font)
            mark_x=min(left+239,level_x+int(draw.textlength(level_text,font=level_font))+8)
            self._gender_mark(draw,(mark_x,top+151),item.gender,(42,70,58),width=2)
            if shiny:draw.text((left+190,top+12),"SHINY",fill=(126,91,34),font=ImageFont.load_default(size=11))
            slot=party_slots[index] if index<len(party_slots) else None
            if slot:
                label=f"P{slot}";font=ImageFont.load_default(size=19)
                draw.rounded_rectangle((left+12,top+8,left+54,top+40),7,fill=(54,83,70),outline=(245,239,207),width=2)
                draw.text((left+33,top+25),label,fill=(245,239,207),font=font,anchor="mm")
        return self._save(canvas)

    @staticmethod
    def battle_result_text(battle):
        wild=SPECIES[battle.effect_species_id(False)];player=SPECIES[battle.effect_species_id(True)]
        trainer=" ".join(str(battle.trainer_name or "Trainer").split())[:24] or "Trainer"
        if battle.state=="caught":return f"Gotcha! {wild.name} was caught by {trainer}!"
        if battle.state=="won":return f"{trainer} defeated {wild.name}!"
        if battle.state=="lost":return (f"Gym challenge lost, {trainer}! Go to a Pokemon Center to heal." if battle.gym_key else f"{wild.name} escaped from {trainer}! Your party has no conscious Pokemon. Go to a Pokemon Center to heal.")
        if battle.state=="ran":return f"{wild.name} escaped!" if getattr(battle,"escape_reason","") else f"{trainer} got away safely!"
        return f"{wild.name} escaped from {trainer}!"

    @classmethod
    def _trainer_portrait(cls,canvas,draw,data,center=(145,245),diameter=124):
        if not data:return False
        try:
            avatar=Image.open(io.BytesIO(data)).convert("RGBA")
            side=min(avatar.size);left=(avatar.width-side)//2;top=(avatar.height-side)//2
            avatar=avatar.crop((left,top,left+side,top+side)).resize((diameter,diameter),Image.Resampling.LANCZOS)
        except (OSError,ValueError):return False
        mask=Image.new("L",(diameter,diameter),0);ImageDraw.Draw(mask).ellipse((0,0,diameter-1,diameter-1),fill=255)
        x=center[0]-diameter//2;y=center[1]-diameter//2
        draw.ellipse((x-7,y-7,x+diameter+7,y+diameter+7),fill=RETRO[5],outline=RETRO[0],width=5)
        canvas.paste(avatar,(x,y),mask)
        return True

    def _gym_leader_sprite(self,key,size):
        path=GYM_LEADER_SPRITES.get(key)
        if not path or not path.is_file():return None
        return self._open(gym_leader_image(key),size,trim=True,upscale=True)

    @staticmethod
    def _badge_icon(key,size):
        gym=GYMS[key];index=[item.key for item in REGION_GYMS[gym.region]].index(key)
        if gym.region not in {"kanto","johto"}:
            with Image.open(Path(__file__).with_name("assets")/"badges"/f"{key}.png") as source:
                icon=source.convert("RGBA")
            bounds=icon.getchannel("A").getbbox()
            if bounds:icon=icon.crop(bounds)
            scale=size/max(icon.size);icon=icon.resize((max(1,round(icon.width*scale)),max(1,round(icon.height*scale))),Image.Resampling.NEAREST)
            result=Image.new("RGBA",(size,size),(0,0,0,0));result.paste(icon,((size-icon.width)//2,(size-icon.height)//2),icon)
            return result
        with Image.open(JOHTO_BADGE_SPRITES if gym.region=="johto" else KANTO_BADGE_SPRITES) as source:
            sheet=source.convert("RGBA")
        tile=sheet.crop((0,index*16,16,index*16+16) if gym.region=="johto" else (index*16,0,index*16+16,16))
        background=tile.getpixel((0,0))[:3]
        tile.putdata([(*pixel[:3],0 if pixel[:3]==background else pixel[3]) for pixel in tile.get_flattened_data()])
        if key in KANTO_BADGE_COLORS:
            alpha = tile.getchannel("A")
            tile = ImageOps.colorize(tile.convert("L"), "#181d26", "#fffbed",
                                     mid=KANTO_BADGE_COLORS[key], midpoint=180).convert("RGBA")
            tile.putalpha(alpha)
        return tile.resize((size,size),Image.Resampling.NEAREST)

    @classmethod
    def _badge_slot(cls, key, size, earned):
        icon = cls._badge_icon(key, size)
        if earned:
            return icon
        silhouette = Image.new("RGBA", icon.size, (111, 119, 119))
        silhouette.putalpha(icon.getchannel("A").point(lambda alpha: alpha // 2))
        return silhouette

    @classmethod
    def gym_badge_strip(cls, region, badges, next_key):
        canvas = Image.new("RGB", (480, 66), (238, 242, 235))
        draw = ImageDraw.Draw(canvas)
        for index, gym in enumerate(REGION_GYMS[region]):
            x = index * 60
            if gym.key == next_key:
                draw.rounded_rectangle((x+2, 3, x+57, 62), radius=8, outline=(55, 108, 80), width=3)
            icon = cls._badge_slot(gym.key, 44, gym.key in badges)
            canvas.paste(icon, (x+8, 11), icon)
        return cls._save(canvas)

    def _gym_victory_sync(self,battle,participant_data,avatar_data=None):
        labels={key:gym.badge for key,gym in TRAINERS.items()}
        badge=labels.get(battle.gym_key,"Gym Badge");canvas=Image.new("RGB",(800,450),(229,214,145));draw=ImageDraw.Draw(canvas)
        for y in range(450):
            ratio=y/449;draw.line((0,y,800,y),fill=(int(244-49*ratio),int(232-58*ratio),int(174-69*ratio)))
        draw.rounded_rectangle((24,20,776,430),22,fill="#e3f4ff" if battle.battle_style=="ds" else (250,243,205),outline=RETRO[0],width=5)
        title_font=ImageFont.load_default(size=36);draw.text((400-int(draw.textlength(badge,font=title_font))//2,42),badge,fill=RETRO[0],font=title_font)

        self._trainer_portrait(canvas,draw,avatar_data,center=(135,145),diameter=108)
        draw.ellipse((42,240,258,326),fill=(169,188,132),outline=RETRO[0],width=4)
        used=[item for item in battle.party if item.instance_id in battle.participants]
        winner=battle.victory_player()
        if all(item.instance_id!=winner.instance_id for item in used):used.append(winner)
        sprites=list(participant_data or [])[:len(used)]
        layouts={1:[(150,312)],2:[(105,312),(195,312)],3:[(82,305),(150,318),(218,305)],4:[(105,278),(195,278),(105,318),(195,318)],5:[(82,278),(150,286),(218,278),(115,322),(190,322)],6:[(82,278),(150,286),(218,278),(82,322),(150,326),(218,322)]}
        for raw,(x,bottom) in zip(sprites,layouts.get(len(sprites),[])):
            image=self._open(raw,(62,58),trim=True,upscale=True);canvas.paste(image,(x-image.width//2,bottom-image.height),image)

        try:
            icon=self._badge_icon(battle.gym_key,176)
            canvas.paste(icon,(400-icon.width//2,102),icon)
        except (OSError,ValueError,KeyError):
            draw.ellipse((320,102,480,262),fill=(151,154,148),outline=RETRO[0],width=6)
            if battle.gym_key not in GYMS:
                draw.polygon(((355,130),(445,130),(435,199),(400,220),(365,199)),fill=(236,192,54),outline=RETRO[0],width=3)
                draw.arc((337,133,377,192),80,280,fill=RETRO[0],width=5);draw.arc((423,133,463,192),-100,100,fill=RETRO[0],width=5)
                draw.rectangle((391,218,409,241),fill=(236,192,54),outline=RETRO[0],width=3);draw.rectangle((369,241,431,252),fill=(236,192,54),outline=RETRO[0],width=3)
        earned_font=ImageFont.load_default(size=18);earned="BADGE EARNED" if battle.gym_key in GYMS else "LEAGUE VICTORY";draw.text((400-int(draw.textlength(earned,font=earned_font))//2,286),earned,fill=RETRO[1],font=earned_font)

        leader=self._gym_leader_sprite(battle.effects.get("gym_portrait",battle.gym_key),(125,165))
        if leader:canvas.paste(leader,(665-leader.width//2,322-leader.height),leader)
        draw.rounded_rectangle((48,350,752,410),12,fill=RETRO[5],outline=RETRO[0],width=4)
        self._dialogue(draw,battle.result or f"{badge} earned!",(70,360),width=76,size=16)
        return self._save(finish_card(canvas, battle.battle_style))

    def _battle_result_sync(self,battle,data,avatar_data=None,ball_data=None,participant_data=None):
        wild=SPECIES[battle.wild_species_id];message=self.battle_result_text(battle)
        if battle.state=="ran":
            canvas=Image.new("RGB",(800,450),RETRO[4]);draw=ImageDraw.Draw(canvas)
            draw.rectangle((0,0,800,315),fill=RETRO[5])
            for y in range(0,315,12):draw.line((0,y,800,y),fill=RETRO[4])
            draw.ellipse((465,190,750,255),fill=RETRO[2],outline=RETRO[0],width=4)
            draw.ellipse((55,300,390,390),fill=RETRO[2],outline=RETRO[0],width=4)
            heading="WILD POKEMON ESCAPED!" if getattr(battle,"escape_reason","") else "GOT AWAY SAFELY!";draw.text((400,45),heading,fill=RETRO[0],font=ImageFont.load_default(size=32),anchor="mt")
            image=self._open(data,(220,185),trim=True,upscale=True)
            if battle.wild_shiny: sparkle(draw,495,122)
            sprite_left=625-image.width//2
            canvas.paste(image,(sprite_left,245-image.height),image)
            draw.rectangle((0,390,800,450),fill=RETRO[5],outline=RETRO[0],width=5)
            self._dialogue(draw,message,(20,400))
            return self._save(finish_card(canvas, battle.battle_style))

        if battle.state=="lost":
            canvas=Image.new("RGB",(800,450),RETRO[5]);draw=ImageDraw.Draw(canvas)
            for y in range(0,360,12):draw.line((0,y,800,y),fill=RETRO[4])
            draw.ellipse((465,190,750,255),fill=RETRO[2],outline=RETRO[0],width=4)
            draw.ellipse((55,300,390,390),fill=RETRO[2],outline=RETRO[0],width=4)
            image=self._open(data,(210,185),trim=True,upscale=True)
            sprite_left=595-image.width//2;sprite_top=220-image.height
            if not battle.gym_key:
                center_y=min(sprite_top+image.height//2-12,150)
                for start_y,end_y in ((center_y-16,center_y-8),(center_y,center_y),(center_y+16,center_y+8)):
                    draw.line((sprite_left-70,start_y,sprite_left-10,end_y),fill=RETRO[1],width=5)
            canvas.paste(image,(sprite_left,sprite_top),image)
            self._status_box(draw,(40,35),wild.name,battle.wild_level,battle.wild_hp,battle.wild_max_hp,battle.wild_status,battle.wild_gender,shiny=battle.wild_shiny,style=battle.battle_style)
            if battle.state=="lost":
                draw.rounded_rectangle((430,275,750,345),12,fill=RETRO[7],outline=RETRO[0],width=4)
                label="CHALLENGE LOST" if battle.gym_key else "ESCAPED"
                draw.text((474,298),label,fill=RETRO[0],font=ImageFont.load_default(size=20 if battle.gym_key else 24))
            draw.rectangle((0,390,800,450),fill=RETRO[5],outline=RETRO[0],width=5)
            self._dialogue(draw,message,(20,400))
            return self._save(finish_card(canvas, battle.battle_style))

        canvas=Image.new("RGB",(800,450),(229,214,145));draw=ImageDraw.Draw(canvas)
        for y in range(450):
            ratio=y/449;draw.line((0,y,800,y),fill=(int(244-49*ratio),int(232-58*ratio),int(174-69*ratio)))
        draw.rounded_rectangle((24,20,776,430),22,fill="#e3f4ff" if battle.battle_style=="ds" else (250,243,205),outline=RETRO[0],width=5)
        has_avatar=self._trainer_portrait(canvas,draw,avatar_data) if battle.state=="caught" else False
        pokemon_x=525 if has_avatar else 400
        if battle.state=="caught":
            heading="Gotta catch 'em all!";heading_font=ImageFont.load_default(size=34)
            draw.text((400-int(draw.textlength(heading,font=heading_font))//2,42),heading,fill=RETRO[0],font=heading_font)
            draw.ellipse((pokemon_x-155,225,pokemon_x+155,330),fill=(182,168,89),outline=RETRO[0],width=4)
            image=self._open(data,(230,190),trim=True,upscale=True);canvas.paste(image,(pokemon_x-image.width//2,300-image.height),image)
            if battle.wild_shiny: sparkle(draw,pokemon_x+128,154)
            ball_center=((295 if has_avatar else 400),290)
            if ball_data:
                ball=self._open(ball_data,(86,86),trim=True,upscale=True);canvas.paste(ball,(ball_center[0]-ball.width//2,ball_center[1]-ball.height//2),ball)
            else:self._pokeball(draw,ball_center,43)
        else:
            self._trainer_portrait(canvas,draw,avatar_data,center=(100,112),diameter=94)
            heading="Victory!";heading_font=ImageFont.load_default(size=34)
            draw.text((400-int(draw.textlength(heading,font=heading_font))//2,42),heading,fill=RETRO[0],font=heading_font)
            draw.ellipse((445,118,735,215),fill=(182,168,89),outline=RETRO[0],width=4)
            defeated=self._open(data,(155,110),trim=True,upscale=True);alpha=defeated.getchannel("A")
            gray=ImageOps.autocontrast(ImageOps.grayscale(defeated),mask=alpha);defeated=ImageOps.colorize(gray,(35,42,25),(242,235,188)).convert("RGBA");defeated.putalpha(alpha)
            canvas.paste(defeated,(590-defeated.width//2,195-defeated.height),defeated)
            draw.ellipse((45,215,405,330),fill=(169,188,132),outline=RETRO[0],width=4)
            used=[item for item in battle.party if item.instance_id in battle.participants]
            winner=battle.victory_player()
            if all(item.instance_id!=winner.instance_id for item in used):used.append(winner)
            sprites=list(participant_data or [data])[:len(used)]
            layouts={1:[(225,292)],2:[(170,292),(280,292)],3:[(225,250),(150,300),(300,300)],4:[(170,250),(280,250),(155,302),(295,302)],5:[(170,245),(280,245),(120,302),(225,312),(330,302)],6:[(130,245),(225,235),(320,245),(120,302),(225,312),(330,302)]}
            for raw,(x,bottom) in zip(sprites,layouts.get(len(sprites),[])):
                image=self._open(raw,(82,76),trim=True,upscale=True);canvas.paste(image,(x-image.width//2,bottom-image.height),image)
        draw.rounded_rectangle((48,350,752,410),12,fill=RETRO[5],outline=RETRO[0],width=4)
        display_message=message.removeprefix("Gotcha! ") if battle.state=="caught" else message
        if battle.state == "caught" and battle.collection_usage:
            # Reserve the right side for both counts, even with a long trainer name.
            font = ImageFont.load_default(size=16)
            while draw.textlength(display_message, font=font) > 455 and font.size > 10:
                font = ImageFont.load_default(size=font.size - 1)
            draw.text((70,360), display_message, fill=RETRO[0], font=font)
        else:
            self._dialogue(draw,display_message,(70,360),width=76,size=16)
        if battle.state=="caught":
            font=ImageFont.load_default(size=18);level=f"Lv. {battle.wild_level}";draw.text((70,384),level,fill=RETRO[1],font=font)
            mark_x=70+int(draw.textlength(level,font=font))+8;self._gender_mark(draw,(mark_x,382),battle.wild_gender,RETRO[1])
            caught = f"Caught: {max(1,int(battle.caught_count))}"
            count_font = ImageFont.load_default(size=18 if battle.collection_usage else 20)
            draw.text((730,358 if battle.collection_usage else 382),caught,fill=RETRO[1],font=count_font,anchor="ra")
            if battle.collection_usage:
                draw.text((730,382),f"Collection: {battle.collection_usage}",fill=RETRO[1],font=count_font,anchor="ra")
        return self._save(finish_card(canvas, battle.battle_style))

    def _encounter_sync(self,species_id,data,level=5,gender="unknown",backdrop=0,expired=False,shiny=False):
        canvas=Image.new("RGB",(800,450),RETRO[4]);draw=ImageDraw.Draw(canvas)
        self._encounter_backdrop(draw,backdrop)
        pokemon=self._open(data,(250,220),trim=True,upscale=True)
        if expired:
            alpha=pokemon.getchannel("A");pokemon=ImageOps.grayscale(pokemon).convert("RGBA");pokemon.putalpha(alpha)
        canvas.paste(pokemon,(440-pokemon.width//2,300-pokemon.height),pokemon)
        maximum=((2*SPECIES[species_id].hp)*level)//100+level+10
        self._status_box(draw,(30,28),SPECIES[species_id].name,level,maximum,maximum,"",gender,shiny=shiny)
        if expired:
            canvas=Image.blend(canvas,Image.new("RGB",canvas.size,(105,105,105)),0.42);draw=ImageDraw.Draw(canvas)
        draw.rounded_rectangle((20,360,780,440),12,fill=RETRO[5],outline=RETRO[0],width=5)
        display=("Shiny " if shiny else "")+SPECIES[species_id].name
        message=f"The wild {display} got away!" if expired else f"A wild {display} appeared!"
        draw.text((45,385),message,fill=RETRO[0],font=ImageFont.load_default(size=24))
        return self._save(canvas)

    @staticmethod
    def _encounter_backdrop(draw,index):
        sky,low,far,near,kind=ENCOUNTER_BACKDROPS[int(index)%len(ENCOUNTER_BACKDROPS)]
        for y in range(330):
            ratio=y/329
            color=tuple(round(a+(b-a)*ratio) for a,b in zip(sky,low))
            draw.line((0,y,800,y),fill=color)
        if kind in {"mountains","canyon","night"}:
            draw.polygon(((0,275),(120,150),(230,260),(345,125),(500,270),(650,165),(800,260),(800,330),(0,330)),fill=far)
        elif kind in {"forest","grove"}:
            for x in range(-30,850,70):draw.ellipse((x,150,x+105,335),fill=far)
        elif kind in {"water","coast"}:
            draw.rectangle((0,245,800,330),fill=far)
            for y in range(260,325,18):draw.line((0,y,800,y),fill=low,width=3)
        else:
            draw.ellipse((-180,205,470,430),fill=far);draw.ellipse((300,190,980,430),fill=far)
        draw.rectangle((0,300,800,360),fill=near)
        draw.ellipse((255,267,630,352),fill=RETRO[2],outline=RETRO[0],width=4)
        draw.ellipse((275,280,612,341),fill=(183,205,112),outline=RETRO[1],width=2)
        for x in range(280,615,28):draw.line((x,289,x+7,275),fill=RETRO[0],width=3)

    @staticmethod
    def pokedex_registration_details(species):
        types=" / ".join(kind.replace("_"," ").title() for kind in species.types) or "Unknown"
        abilities=", ".join(str(value).replace("_"," ").title() for value in species.abilities) or "Unknown"
        return f"Type: {types}",f"Abilities: {abilities}"


    @staticmethod
    def pokedex_registration_message(species,trainer_name,registered_count,registered_total):
        trainer=" ".join(str(trainer_name or "Trainer").split())[:24] or "Trainer";total=max(1,int(registered_total));count=max(0,min(total,int(registered_count)))
        return f"{species.name} was registered in {trainer}'s Pokedex.\nPokedex progress: {count}/{total} registered."

    def _pokedex_registration_sync(self,pokemon,data,trainer_name,registered_count,registered_total):
        species=SPECIES[pokemon.species_id];trainer=" ".join(str(trainer_name or "Trainer").split())[:24] or "Trainer";canvas=Image.new("RGB",(800,450),RETRO[5]);draw=ImageDraw.Draw(canvas)
        draw.rectangle((28,25,772,340),fill=RETRO[7],outline=RETRO[0],width=6)
        draw.rectangle((48,48,330,315),fill=RETRO[4],outline=RETRO[1],width=4)
        image=self._open(data,(245,225),trim=True,upscale=True);canvas.paste(image,(189-image.width//2,285-image.height),image)
        if pokemon.shiny: sparkle(draw,312,100)
        draw.text((370,62),"POKEDEX REGISTRATION",fill=RETRO[0],font=ImageFont.load_default(size=27))
        draw.text((370,120),f"No. {species.id:03d}  {species.name}",fill=RETRO[1],font=ImageFont.load_default(size=25))
        type_text,ability_text=self.pokedex_registration_details(species)
        draw.text((370,175),type_text,fill=RETRO[0],font=ImageFont.load_default(size=20))
        self._dialogue(draw,ability_text,(370,211),width=34,max_lines=2,size=18)
        draw.rectangle((0,350,800,450),fill=RETRO[5],outline=RETRO[0],width=5);self._dialogue(draw,self.pokedex_registration_message(species,trainer,registered_count,registered_total),(25,372),width=84,size=19)
        return self._save(canvas)

    def _main_menu_sync(self,user_name,conf,lead,data,style,cover_label=None,avatar_data=None):
        region=gym_region(conf);page=menu_page(conf.get('_menu_page',0));title,items=MENU_PAGES[page];modern=style=='modern'
        if not modern:
            canvas, center = regional_menu(region, page, MENU_PAGES, user_name)
            draw = ImageDraw.Draw(canvas)
            self._trainer_portrait(canvas,draw,avatar_data,center=(738,46),diameter=64)
            if lead and data:
                image = self._open(data,(236,201),trim=True,upscale=True)
                draw.ellipse((center-106,302,center+106,343),fill="#42546a")
                canvas.paste(image,(center-image.width//2,325-image.height),image)
            label = region.title()+" Journey"
            if lead:
                label = ("Shiny " if lead.shiny else "") + (lead.nickname or SPECIES[lead.species_id].name)[:18] + f"   Lv.{lead.level}"
            draw.text((center,382),label,font=ImageFont.load_default(size=19),fill="#182535",anchor="mm")
            self._menu_badges(canvas,conf,region)
            return self._save(canvas)
        colors={'kanto':((205,227,172),(70,121,76)), 'johto':((241,221,169),(165,112,57)), 'hoenn':((190,226,237),(39,131,154)), 'sinnoh':((217,222,242),(104,113,169)), 'unova':((217,225,232),(78,96,120))}
        paper,accent=colors[region];ink=(238,244,252);panel=(30,40,58)
        canvas=Image.new('RGB',(800,500),(14,21,34));draw=ImageDraw.Draw(canvas)
        draw.rounded_rectangle((22,20,778,102),14,fill=panel,outline=accent,width=3)
        draw.text((42,33),f'POKEMON - {title.upper()}',fill=ink,font=ImageFont.load_default(size=28))
        draw.text((42,71),str(user_name)[:26],fill=ink,font=ImageFont.load_default(size=18))
        draw.text((675,71),region.upper(),fill=ink,font=ImageFont.load_default(size=18),anchor='ra');self._trainer_portrait(canvas,draw,avatar_data,center=(729,60),diameter=54)
        draw.rounded_rectangle((22,116,362,402),14,fill=panel,outline=accent,width=3)
        for index,(_,label,_) in enumerate(items):
            y=137+index*49;draw.rounded_rectangle((38,y,346,y+38),8,fill=accent)
            draw.text((53,y+8),label.upper(),fill=(255,255,244),font=ImageFont.load_default(size=20))
        # Original regional landscapes remain available if a cover or sprite is unavailable.
        draw.rounded_rectangle((378,116,778,402),14,fill=paper,outline=accent,width=3)
        if region=='unova':
            for index in range(7):
                x=392+index*52;top=190+(index%3)*23;draw.rectangle((x,top,x+40,365),fill=accent)
                for y in range(top+10,350,25):draw.rectangle((x+10,y,x+18,y+8),fill=paper)
        elif region in {'johto','sinnoh'}:
            for x,y in ((385,180),(500,150),(598,200)):
                draw.polygon(((x,365),(x+85,y),(x+170,365)),fill=accent)
                if region=='sinnoh':draw.polygon(((x+60,y+75),(x+85,y),(x+110,y+75)),fill=(248,250,254))
        else:
            draw.ellipse((390,250,760,390),fill=accent)
            if region=='hoenn':
                draw.rectangle((384,310,772,380),fill=(70,153,188))
                for y in (326,348,370):draw.line((395,y,760,y),fill=paper,width=3)
        if data and cover_label:
            image=Image.open(io.BytesIO(data)).convert('RGBA');image.thumbnail((330,235),Image.Resampling.LANCZOS);canvas.paste(image,(578-image.width//2,130),image)
            draw.text((578,377),str(cover_label)[:30],fill=(26,47,57),font=ImageFont.load_default(size=17),anchor='mt')
        elif lead and data:
            image=self._open(data,(235,190),trim=True,upscale=True);canvas.paste(image,(578-image.width//2,355-image.height),image)
            label=f'{lead.nickname or SPECIES[lead.species_id].name}  Lv.{lead.level}'
            draw.text((578,375),label[:30],fill=(26,47,57),font=ImageFont.load_default(size=18),anchor='mt')
        else:draw.text((578,148),region.title()+' Journey',fill=(26,47,57),font=ImageFont.load_default(size=23),anchor='mt')
        draw.rounded_rectangle((22,416,778,478),12,fill=panel,outline=accent,width=3)
        draw.text((40,428),f'{page+1} / {len(MENU_PAGES)} - {title.upper()}',fill=ink,font=ImageFont.load_default(size=18))
        draw.text((40,453),'PREVIOUS / NEXT TO BROWSE',fill=ink,font=ImageFont.load_default(size=13))
        self._menu_badges(canvas,conf,region)
        return self._save(canvas)

    def _menu_badges(self,canvas,conf,region):
        earned=set(earned_badges(conf.get('badges',[])))
        for index,gym in enumerate(REGION_GYMS[region]):
            icon=self._badge_slot(gym.key,28,gym.key in earned)
            canvas.paste(icon,(430+index*40,433),icon)


    def _trainer_card_sync(self,user_name,conf,party,data,style):
        extra=36*max(0,len(REGION_GYMS)-2)
        gold=style=="gold";paper=(247,225,153) if gold else RETRO[4];panel=(255,241,190) if gold else RETRO[5];ink=(91,60,27) if gold else RETRO[0]
        canvas=Image.new("RGB",(800,(610+extra)),paper);draw=ImageDraw.Draw(canvas)
        draw.rounded_rectangle((24,24,776,(586+extra)),22,fill=panel,outline=ink,width=7)
        draw.text((55,48),"TRAINER CARD",fill=ink,font=ImageFont.load_default(size=32));draw.text((55,96),user_name[:28],fill=ink,font=ImageFont.load_default(size=27))
        if conf.get("vip"):
            vip_font=ImageFont.load_default(size=22);draw.rounded_rectangle((650,48,744,91),12,fill=(214,165,52),outline=ink,width=3);draw.text((675,58),"VIP",fill=ink,font=vip_font)
        earned=set(earned_badges(conf.get("badges",[])))
        draw.text((55,150),f"BADGES  {len(earned)}/{len(GYMS)}",fill=ink,font=ImageFont.load_default(size=20))
        selected_region = gym_region(conf)
        next_key = next((gym.key for gym in REGION_GYMS[selected_region] if gym.key not in earned), None)
        for row,(region,gyms) in enumerate(REGION_GYMS.items()):
            y=177+row*36
            draw.text((55,y+8),region.upper(),fill=ink,font=ImageFont.load_default(size=14))
            for index,gym in enumerate(gyms):
                x=150+index*66
                if region == selected_region and gym.key == next_key:
                    draw.rounded_rectangle((x-4,y-2,x+35,y+33),radius=5,outline=ink,width=2)
                try:icon=self._badge_slot(gym.key,32,gym.key in earned)
                except (OSError,ValueError):
                    color=(214,165,52) if gym.key in earned else (170,174,151);draw.ellipse((x,y,x+30,y+30),fill=color,outline=ink,width=2);continue
                canvas.paste(icon,(x,y),icon)
        draw.text((55,(252+extra)),f"POKEDEX  {len(conf.get('pokedex_caught',[]))} caught / {len(conf.get('pokedex_seen',[]))} seen",fill=ink,font=ImageFont.load_default(size=19))
        draw.text((55,(284+extra)),f"COLLECTION  {len(conf.get('collection',[]))}    PARTY  {len(party)}/6",fill=ink,font=ImageFont.load_default(size=19))
        draw.line((48,(322+extra),752,(322+extra)),fill=ink,width=3);draw.text((55,(333+extra)),"CURRENT PARTY",fill=ink,font=ImageFont.load_default(size=20))
        slot_width=112;gap=8;left=44
        for index in range(6):
            x=left+index*(slot_width+gap);draw.rounded_rectangle((x,(370+extra),x+slot_width,(550+extra)),12,fill=paper,outline=ink,width=3)
            if index>=len(party):
                label="EMPTY";font=ImageFont.load_default(size=14);draw.text((x+(slot_width-int(draw.textlength(label,font=font)))//2,(447+extra)),label,fill=ink,font=font);continue
            pokemon=party[index];image=self._open(data[index],(96,100),trim=True,upscale=True);canvas.paste(image,(x+slot_width//2-image.width//2,(483+extra)-image.height),image)
            name=pokemon.nickname or SPECIES[pokemon.species_id].name;font=ImageFont.load_default(size=14);name=name[:13]
            draw.text((x+(slot_width-int(draw.textlength(name,font=font)))//2,(495+extra)),name,fill=ink,font=font)
            level=f"Lv. {pokemon.level}";small=ImageFont.load_default(size=12);draw.text((x+10,(526+extra)),level,fill=ink,font=small)
            self._gender_mark(draw,(x+92,(525+extra)),pokemon.gender,ink)
        return self._save(canvas)

    @staticmethod
    def _center_attendant(canvas,origin=(830,4),scale=3):
        rows=(
            "       KKK       ","     KKWWWKK     ","    KWWWRWWWK    ","   KWWWRRRWWWK   ",
            "   KPPPPPPPPPK   ","  KPPSSSSSSSPPK  ","  KPSSDSSSDSSPK  ","  KPSSSSSSSSSPK  ",
            "   KSSSDSDSSSK   ","    KSSSSSSSK    ","    KPPSSSPPK    ","   KWWKSSSKWWK   ",
            "  KWWWWRRRWWWWK  ","  KWWRWWRWWRWWK  ","   KWWRRRRRWWK   ","   KWWWWWWWWWK   ",
            "    KKK KKK     ","    KWW KWW     ",
        )
        colors={"K":(40,48,61),"W":(245,242,226),"R":(202,52,70),"P":(222,112,139),"S":(242,191,151),"D":(57,59,66)}
        pixels=ImageDraw.Draw(canvas);ox,oy=origin
        for row,line in enumerate(rows):
            for column,key in enumerate(line):
                if key in colors:pixels.rectangle((ox+column*scale,oy+row*scale,ox+(column+1)*scale-1,oy+(row+1)*scale-1),fill=colors[key])

    @staticmethod
    def pokemon_center_state(pokemon,complete=False):
        maximum=pokemon_max_hp(pokemon);current=maximum if pokemon.current_hp is None else max(0,min(maximum,int(pokemon.current_hp)))
        if complete:return "READY",(72,196,117),current,maximum
        if current<=0:return "FAINTED",(202,62,67),current,maximum
        status={"burn":"BURNED","poison":"POISONED","paralysis":"PARALYZED","sleep":"ASLEEP","freeze":"FROZEN"}.get(str(pokemon.status),str(pokemon.status).upper())
        if status:return status,(221,119,48),current,maximum
        ratio=current/maximum if maximum else 0
        if ratio<=.2:return "CRITICAL",(202,62,67),current,maximum
        if ratio<=.5:return "LOW HP",(224,164,46),current,maximum
        if any(int(pokemon.move_pp.get(key,MOVES[key].pp))<MOVES[key].pp for key in pokemon.moves):return "LOW PP",(80,137,196),current,maximum
        return "STABLE",(72,196,117),current,maximum

    @staticmethod
    def pokemon_center_message(trainer_name,complete=False):
        trainer=" ".join(str(trainer_name or "Trainer").split())[:24] or "Trainer"
        return f"{trainer}, your Pokemon are back to perfect health!" if complete else f"Restoring {trainer}’s party… Please wait."

    def _pokemon_center_sync(self,party,data,trainer_name,complete=False):
        canvas=Image.new("RGB",(900,540),(218,228,225));draw=ImageDraw.Draw(canvas);ink=(39,61,66);metal=(105,126,130);glass=(179,225,232);light=(72,196,117) if complete else (244,177,62)
        for y in range(0,430,28):draw.line((0,y,900,y),fill=(197,211,208),width=2)
        emblem=(188,91,96);draw.ellipse((298,83,602,387),fill=(224,207,204),outline=emblem,width=14);draw.rectangle((298,220,602,250),fill=emblem);draw.ellipse((414,199,486,271),fill=(224,207,204),outline=emblem,width=14)
        draw.rectangle((0,0,900,62),fill=(213,70,76));draw.rectangle((0,55,900,68),fill=(248,240,214));draw.text((28,14),"POKEMON CENTER · RESTORATION ROOM",fill=(255,255,255),font=ImageFont.load_default(size=28))
        for index in range(6):
            column=index%3;row=index//3;x=38+column*288;y=86+row*164
            draw.rounded_rectangle((x,y,x+246,y+145),20,fill=(151,169,171),outline=ink,width=4);draw.rounded_rectangle((x+15,y+13,x+231,y+106),18,fill=glass,outline=metal,width=3)
            draw.rectangle((x+22,y+108,x+224,y+137),fill=(72,84,87),outline=ink,width=2)
            if index>=len(party):
                label="EMPTY";font=ImageFont.load_default(size=17);draw.text((x+123-int(draw.textlength(label,font=font))//2,y+54),label,fill=metal,font=font);draw.ellipse((x+195,y+115,x+210,y+128),fill=(120,139,142),outline=ink,width=2);continue
            pokemon=party[index];state,state_color,current,maximum=self.pokemon_center_state(pokemon,complete);image=self._open(data[index],(112,84),trim=True,upscale=True)
            if current<=0 and not complete:
                alpha=image.getchannel("A");image=ImageOps.colorize(ImageOps.grayscale(image),(50,58,60),(155,165,162)).convert("RGBA");image.putalpha(alpha.point(lambda value:value*2//3))
            canvas.paste(image,(x+123-image.width//2,y+98-image.height),image)
            badge=ImageFont.load_default(size=11);badge_width=int(draw.textlength(state,font=badge))+12;draw.rounded_rectangle((x+24,y+18,x+24+badge_width,y+34),5,fill=state_color);draw.text((x+30,y+20),state,fill=(255,255,255),font=badge)
            name=pokemon.nickname or SPECIES[pokemon.species_id].name;font=ImageFont.load_default(size=13);label=f"{name} · Lv.{pokemon.level}";draw.text((x+31,y+111),label[:21],fill=(238,244,240),font=font)
            hp=f"HP {current}/{maximum}";small=ImageFont.load_default(size=12);draw.text((x+31,y+124),hp,fill=(238,244,240),font=small);bar=(x+100,y+124,x+187,y+132);draw.rectangle(bar,fill=(236,241,236),outline=ink,width=1);ratio=current/maximum if maximum else 0;fill=(74,177,79) if ratio>.5 else (225,171,41) if ratio>.2 else (202,62,67);draw.rectangle((x+102,y+126,x+102+round(83*ratio),y+130),fill=fill)
            draw.ellipse((x+195,y+115,x+210,y+128),fill=state_color,outline=ink,width=2)
        self._center_attendant(canvas)
        draw.rounded_rectangle((250,400,650,455),14,fill=(69,85,88),outline=ink,width=4)
        for index in range(7):draw.ellipse((278+index*48,418,292+index*48,432),fill=light if index<6 else (112,159,218),outline=ink,width=2)
        draw.rectangle((0,466,900,540),fill=(239,247,224),outline=ink,width=5)
        self._dialogue(draw,self.pokemon_center_message(trainer_name,complete),(28,490),width=78,size=21)
        return self._save(canvas)

    def _progression_sync(self,pokemon,current_data,previous_data,evolved_from,move_key,pending,style="gba"):
        canvas=Image.new("RGB",(800,450),RETRO[4]);draw=ImageDraw.Draw(canvas)
        for y in range(0,360,12):draw.line((0,y,800,y),fill=RETRO[5])
        if evolved_from:
            old=SPECIES[evolved_from];new=SPECIES[pokemon.species_id]
            draw.text((400-int(draw.textlength("EVOLUTION!",font=ImageFont.load_default(size=34)))//2,28),"EVOLUTION!",fill=RETRO[0],font=ImageFont.load_default(size=34))
            left=self._open(previous_data,(230,210),trim=True,upscale=True);right=self._open(current_data,(250,225),trim=True,upscale=True)
            canvas.paste(left,(205-left.width//2,290-left.height),left);canvas.paste(right,(595-right.width//2,290-right.height),right)
            draw.line((340,205,455,205),fill=RETRO[0],width=7);draw.polygon(((455,205),(430,188),(430,222)),fill=RETRO[0])
            message=f"What? {old.name} evolved into {new.name}!"
        else:
            species=SPECIES[pokemon.species_id];image=self._open(current_data,(245,220),trim=True,upscale=True);canvas.paste(image,(205-image.width//2,300-image.height),image)
            draw.rounded_rectangle((355,40,755,315),14,fill=RETRO[7],outline=RETRO[0],width=5)
            draw.text((380,60),f"{species.name}'s moves",fill=RETRO[0],font=ImageFont.load_default(size=24))
            for index,key in enumerate(pokemon.moves):draw.text((390,110+38*index),f"{index+1}. {MOVES[key].name}  PP {pokemon.move_pp.get(key,MOVES[key].pp)}",fill=RETRO[1],font=ImageFont.load_default(size=19))
            move=MOVES[move_key].name if move_key else "a new move"
            message=f"{species.name} is trying to learn {move}!" if pending else f"{species.name} learned {move}!"
        draw.rectangle((0,360,800,450),fill=RETRO[5],outline=RETRO[0],width=5);self._dialogue(draw,message,(25,382),width=84,size=19)
        if pokemon.shiny: sparkle(draw,320,90)
        return self._save(finish_card(canvas, style))

    def _battle_sync(self, battle, front_data, back_data, avatar_data=None):
        style = battle.battle_style
        canvas = battlefield(style, SPECIES[battle.wild_species_id].types)
        draw = ImageDraw.Draw(canvas)
        front = self._open(front_data,(210,185),trim=True,upscale=True)
        back = self._open(back_data,(250,220),trim=True,upscale=True)
        leader=self._gym_leader_sprite(battle.effects.get("gym_portrait",battle.gym_key),(62,72)) if battle.battle_kind=="gym" else None
        if leader:
            draw.ellipse((682,18,772,108),fill=RETRO[5],outline=RETRO[0],width=5)
            canvas.paste(leader,(727-leader.width//2,100-leader.height),leader)
        if battle.battle_kind=="gym" and avatar_data:
            self._trainer_portrait(canvas,draw,avatar_data,center=(62,255),diameter=68)
        canvas.paste(front, (595 - front.width // 2, 220 - front.height), front)
        canvas.paste(back, (205 - back.width // 2, 350 - back.height), back)
        wild = SPECIES[battle.effect_species_id(False)]
        player = SPECIES[battle.effect_species_id(True)]
        self._status_box(draw,(40,35),wild.name,battle.wild_level,battle.wild_hp,battle.wild_max_hp,battle.wild_status,battle.wild_gender,shiny=battle.wild_shiny,style=style)
        self._status_box(draw,(430,270),player.name,battle.player.level,battle.player_hp,battle.max_hp(battle.player),battle.player_status,battle.player.gender,shiny=battle.player.shiny,style=style)
        self._battle_party_markers(draw,battle)
        paper, border = {
            "ds": ("#e9f7ff","#25324b"), "gba": ("#fffdf1","#244355"),
            "gb": ("white","black"), "gbc": ("#f6ffdc","#345438"),
        }.get(style, (RETRO[5],RETRO[0]))
        draw.rectangle((0,390,799,449),fill=paper,outline=border,width=5)
        text = battle.result or battle.last_action or f"What will {player.name} do?"
        self._dialogue(draw,text,(20,398),width=77,size=18)
        return self._save(finish_card(canvas,style))

    @staticmethod
    def _retro(image):
        palette = Image.new("P", (1, 1))
        flat = []
        for color in RETRO:
            flat.extend(color)
        flat.extend([0] * (768 - len(flat)))
        palette.putpalette(flat)
        alpha = image.getchannel("A")
        rgb = image.convert("RGB").quantize(palette=palette, dither=Image.Dither.NONE).convert("RGBA")
        rgb.putalpha(alpha)
        return rgb

    @staticmethod
    def _status_box(draw,origin,name,level,hp,maximum,status,gender="unknown",*,shiny=False,style="gba"):
        x, y = origin
        dark = style == "ds"
        ink = "#ffffff" if dark else "#1b303b"
        draw.rounded_rectangle((x,y,x+320,y+88),20 if dark else 8,
                               fill="#21304a" if dark else "#fffdf1",
                               outline="#98def1" if dark else "#263943",width=4)
        if shiny:
            sparkle(draw,x+293,y+23)
        font = ImageFont.load_default(size=20)
        while draw.textlength(name,font=font)>174 and font.size>13:
            font = ImageFont.load_default(size=font.size-1)
        draw.text((x+14,y+12),name,fill=ink,font=font)
        BattleRenderer._gender_mark(draw,(x+192,y+16),gender,ink,width=2)
        draw.text((x+216,y+12),f"Lv.{level}",fill=ink,font=ImageFont.load_default(size=18))
        draw.rounded_rectangle((x+14,y+41,x+305,y+56),6,fill="#4a5960",outline=ink,width=2)
        fraction = min(1,max(0,hp)/max(1,maximum))
        if fraction:
            color = "#2bd399" if fraction>.5 else "#ffbf35" if fraction>.2 else "#ff5656"
            if style == "gb": color = "white"
            draw.rectangle((x+17,y+44,x+16+max(1,round(286*fraction)),y+53),color)
        label = f"HP {hp}/{maximum}"
        if status:
            label += f" · {status.upper()}"
        draw.text((x + 14, y + 61), label, fill=ink, font=ImageFont.load_default(size=17))
