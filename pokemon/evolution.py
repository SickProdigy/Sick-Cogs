"""Trainer evolution requirements independent of Discord and persistence."""
from datetime import datetime,timezone
from .data import EVOLUTIONS, MOVE_EVOLUTIONS, MOVES, PARTY_EVOLUTIONS, SPECIES
from .training import stat_value

FRIENDSHIP_EVOLUTIONS={42:169,113:242,172:25,173:35,174:39,175:176}
FRIENDSHIP_THRESHOLD=220
from .battle_items import BATTLE_HELD_ITEMS

HELD_ITEMS={"metal_coat":"Metal Coat","kings_rock":"King's Rock","dragon_scale":"Dragon Scale","upgrade":"Upgrade",**BATTLE_HELD_ITEMS}
HELD_TRADE_EVOLUTIONS={(95,"metal_coat"):208,(123,"metal_coat"):212,(61,"kings_rock"):186,(79,"kings_rock"):199,(117,"dragon_scale"):230,(137,"upgrade"):233}


def friendship_gain(value):
    return 5 if value<100 else 3 if value<200 else 2


def level_evolution(pokemon,now=None,*,party_species=()):
    """Resolve an eligible level-up without substituting unrelated conditions."""
    if pokemon.held_item=="everstone":return None
    sid=pokemon.species_id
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
    if pokemon.friendship<FRIENDSHIP_THRESHOLD:return None
    if sid in FRIENDSHIP_EVOLUTIONS:return FRIENDSHIP_EVOLUTIONS[sid]
    if sid==133:
        now=now or datetime.now(timezone.utc)
        hour=now.astimezone(timezone.utc).hour
        return 196 if 4<=hour<18 else 197
    return None


def evolution_hint(pokemon):
    sid=pokemon.species_id
    if sid in MOVE_EVOLUTIONS:
        rule = MOVE_EVOLUTIONS[sid]
        move = MOVES[rule["move"]].name
        return f"Level up knowing {move} to evolve into {SPECIES[rule['target']].name}. Learn or relearn {move} from Lv. {rule['level_learned']}."
    if sid in PARTY_EVOLUTIONS:
        rule = PARTY_EVOLUTIONS[sid]
        return f"Level up with {SPECIES[rule['party_species']].name} in your party to evolve into {SPECIES[rule['target']].name}."
    if sid==133:return "Friendship 220, then level up: Espeon 04:00–17:59 UTC; Umbreon 18:00–03:59 UTC."
    if sid in FRIENDSHIP_EVOLUTIONS:return f"Friendship 220, then level up to evolve into {SPECIES[FRIENDSHIP_EVOLUTIONS[sid]].name}."
    matches=[(item,target) for (source,item),target in HELD_TRADE_EVOLUTIONS.items() if source==sid]
    if matches:return " / ".join(f"Trade holding {HELD_ITEMS[item]} → {SPECIES[target].name}" for item,target in matches)+"."
    if sid==236:return "Level 20: Attack > Defense → Hitmonlee; Defense > Attack → Hitmonchan; equal → Hitmontop."
    if sid in EVOLUTIONS:
        target,level=EVOLUTIONS[sid];return f"Level {level} → {SPECIES[target].name}."
    return "No supported level, friendship, or held-item evolution for this species."
