"""Trainer evolution requirements independent of Discord and persistence."""
from zlib import crc32
from datetime import datetime,timezone
from .data import EVOLUTIONS, MOVE_EVOLUTIONS, MOVES, PARTY_EVOLUTIONS, REGIONAL_CONTENT, SPECIES
from .training import stat_value

FRIENDSHIP_EVOLUTIONS={42:169,113:242,172:25,173:35,174:39,175:176,298:183,446:143,427:428,527:528,541:542}
FRIENDSHIP_THRESHOLD=220
from .battle_items import BATTLE_HELD_ITEMS

HELD_ITEMS={"metal_coat":"Metal Coat","kings_rock":"King's Rock","dragon_scale":"Dragon Scale","upgrade":"Upgrade",**BATTLE_HELD_ITEMS}
HELD_TRADE_EVOLUTIONS={(95,"metal_coat"):208,(123,"metal_coat"):212,(61,"kings_rock"):186,(79,"kings_rock"):199,(117,"dragon_scale"):230,(137,"upgrade"):233}


TIMED_FRIENDSHIP = {406:(315,"day"), 433:(358,"night"), 447:(448,"day")}
TIMED_HELD = {440:(113,"oval_stone","day"), 207:(472,"razor_fang","night"), 215:(461,"razor_claw","night")}
GENDER_LEVEL = {412:(20,{"female":413,"male":414}), 415:(21,{"female":416})}
LANDMARK_EVOLUTIONS = {
    "magnetic": {82:462, 299:476},
    "moss": {133:470},
    "ice": {133:471},
}
TRADE_EVOLUTIONS = {64:65,67:68,75:76,93:94,525:526,533:534}
PAIRED_TRADES = {588:(616,589), 616:(588,617)}
HELD_TRADE_EVOLUTIONS.update({
    (112,"protector"):464, (125,"electirizer"):466, (126,"magmarizer"):467,
    (233,"dubious_disc"):474, (356,"reaper_cloth"):477, (349,"prism_scale"):350,
    (366,"deep_sea_tooth"):367, (366,"deep_sea_scale"):368,
})
for _item in sorted({item for _,item in HELD_TRADE_EVOLUTIONS} | {item for _,item,_ in TIMED_HELD.values()}):
    HELD_ITEMS.setdefault(_item, _item.replace("_"," ").title())


STONE_EVOLUTIONS={
    "fire_stone":{37:38,58:59,133:136},
    "water_stone":{61:62,90:91,120:121,133:134},
    "thunder_stone":{25:26,133:135},
    "leaf_stone":{44:45,70:71,102:103},
    "moon_stone":{30:31,33:34,35:36,39:40},
    "sun_stone":{44:182,191:192},
}

for _stone, _targets in REGIONAL_CONTENT["stone_evolutions"].items():
    STONE_EVOLUTIONS.setdefault(_stone, {}).update({int(source):target for source,target in _targets.items()})

DAWN_GENDERS = {281: "male", 361: "female"}


def stone_target(stone, raw):
    source = int(raw["species_id"])
    if stone == "dawn_stone" and raw.get("gender") != DAWN_GENDERS.get(source):
        return None
    return STONE_EVOLUTIONS.get(stone, {}).get(source)


def friendship_gain(value):
    return 5 if value<100 else 3 if value<200 else 2


def level_evolution(pokemon,now=None,*,party_species=(),landmark=None):
    """Resolve an eligible level-up without substituting unrelated conditions."""
    if pokemon.held_item=="everstone":return None
    sid=pokemon.species_id
    landmark_target = LANDMARK_EVOLUTIONS.get(landmark, {}).get(sid)
    if landmark_target:
        return landmark_target
    move_rule = MOVE_EVOLUTIONS.get(sid)
    if move_rule:
        return move_rule["target"] if move_rule["move"] in pokemon.moves else None
    party_rule = PARTY_EVOLUTIONS.get(sid)
    if party_rule:
        return party_rule["target"] if party_rule["party_species"] in party_species else None
    ordinary=EVOLUTIONS.get(sid)
    if ordinary and pokemon.level>=ordinary[1]:return ordinary[0]
    if sid==236 and pokemon.level>=20:
        species=SPECIES[sid]
        attack=stat_value(pokemon,"attack");defense=stat_value(pokemon,"defense")
        return 106 if attack>defense else 107 if defense>attack else 237
    if sid == 265 and pokemon.level >= 7:
        # Owned instance IDs survive trades and reloads, including older captures.
        personality = crc32(pokemon.instance_id.encode())
        return 266 if (personality >> 16) % 10 < 5 else 268
    if sid in GENDER_LEVEL:
        minimum, branches = GENDER_LEVEL[sid]
        return branches.get(pokemon.gender) if pokemon.level >= minimum else None
    now = now or datetime.now(timezone.utc)
    period = "day" if 4 <= now.astimezone(timezone.utc).hour < 18 else "night"
    if sid in TIMED_HELD:
        target, item, required = TIMED_HELD[sid]
        return target if pokemon.held_item == item and period == required else None
    if pokemon.friendship<FRIENDSHIP_THRESHOLD:return None
    if sid in TIMED_FRIENDSHIP:
        target, required = TIMED_FRIENDSHIP[sid]
        return target if period == required else None
    if sid in FRIENDSHIP_EVOLUTIONS:return FRIENDSHIP_EVOLUTIONS[sid]
    if sid==133:
        return 196 if period == "day" else 197
    return None


def evolution_hint(pokemon):
    other = non_stone_hint(pokemon)
    hints = [other] if other else []
    if pokemon.species_id in EVOLUTIONS and any(source == pokemon.species_id for source, _ in HELD_TRADE_EVOLUTIONS):
        target, level = EVOLUTIONS[pokemon.species_id]
        hints.append(f"Level {level} → {SPECIES[target].name}.")
    for stone, targets in STONE_EVOLUTIONS.items():
        if pokemon.species_id in targets:
            target = targets[pokemon.species_id]
            label = stone.replace("_", " ").title()
            gender = f" ({DAWN_GENDERS[pokemon.species_id]} only)" if stone == "dawn_stone" else ""
            hints.append(f"Use a {label}{gender} → {SPECIES[target].name}.")
    return " ".join(hints) or "No supported evolution for this species."


def non_stone_hint(pokemon):
    sid=pokemon.species_id
    if sid in MOVE_EVOLUTIONS:
        rule = MOVE_EVOLUTIONS[sid]
        move = MOVES[rule["move"]].name
        return f"Level up knowing {move} to evolve into {SPECIES[rule['target']].name}. Learn or relearn {move} from Lv. {rule['level_learned']}."
    if sid in PARTY_EVOLUTIONS:
        rule = PARTY_EVOLUTIONS[sid]
        return f"Level up with {SPECIES[rule['party_species']].name} in your party to evolve into {SPECIES[rule['target']].name}."
    if sid in (82,299):
        return "Level up in a wild encounter at Mt. Coronet or Chargestone Cave."
    if sid == 290:
        return "At level 20, evolve into Ninjask. Keep a regular Poké Ball and a free party and collection slot to also receive Shedinja."
    if sid==133:return "Level up at a Moss Rock for Leafeon or an Ice Rock for Glaceon. Friendship 220, then level up: Espeon 04:00–17:59 UTC; Umbreon 18:00–03:59 UTC."
    if sid in TIMED_HELD:
        target, item, period = TIMED_HELD[sid]
        return f"Level up at {period} holding {HELD_ITEMS[item]} to evolve into {SPECIES[target].name}."
    if sid in TIMED_FRIENDSHIP:
        target, period = TIMED_FRIENDSHIP[sid]
        return f"Reach friendship 220, then level up during the {period} to evolve into {SPECIES[target].name}."
    if sid in GENDER_LEVEL:
        minimum, branches = GENDER_LEVEL[sid]
        return " / ".join(f"{gender.title()} at level {minimum} → {SPECIES[target].name}" for gender, target in branches.items()) + "."
    if sid == 265:
        return "At level 7, Wurmple becomes Silcoon or Cascoon according to its individual personality."
    if sid in PAIRED_TRADES:
        partner, target = PAIRED_TRADES[sid]
        return f"Trade specifically for {SPECIES[partner].name} to evolve into {SPECIES[target].name}."
    if sid in TRADE_EVOLUTIONS:
        return f"Trade to evolve into {SPECIES[TRADE_EVOLUTIONS[sid]].name}."
    if sid in FRIENDSHIP_EVOLUTIONS:return f"Friendship 220, then level up to evolve into {SPECIES[FRIENDSHIP_EVOLUTIONS[sid]].name}."
    matches=[(item,target) for (source,item),target in HELD_TRADE_EVOLUTIONS.items() if source==sid]
    if matches:return " / ".join(f"Trade holding {HELD_ITEMS[item]} → {SPECIES[target].name}" for item,target in matches)+"."
    if sid==236:return "Level 20: Attack > Defense → Hitmonlee; Defense > Attack → Hitmonchan; equal → Hitmontop."
    if sid in EVOLUTIONS:
        target,level=EVOLUTIONS[sid];return f"Level {level} → {SPECIES[target].name}."
    return None
