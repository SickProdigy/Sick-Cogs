"""Modern IV/EV/nature stats with bounded, species-authentic effort rewards."""
from .data import SPECIES,NATURES,MECHANICS

STAT_KEYS=('hp','attack','defense','special_attack','special_defense','speed')
NATURE_STATS=('attack','defense','speed','special_attack','special_defense')


def effective_evs(pokemon):
    remaining=510;result={}
    for stat in STAT_KEYS:
        amount=min(remaining,max(0,min(252,int(pokemon.evs.get(stat,0)))))
        result[stat]=amount;remaining-=amount
    return result


def stat_value(pokemon,name):
    if pokemon.species_id==292 and name=="hp":return 1
    species=SPECIES[pokemon.species_id];base=getattr(species,name)
    if not base and name=='special_attack':base=species.attack
    if not base and name=='special_defense':base=species.defense
    value=((2*base+max(0,min(31,int(pokemon.ivs.get(name,0))))+effective_evs(pokemon)[name]//4)*pokemon.level)//100
    if name=='hp':return value+pokemon.level+10
    value+=5
    index=NATURES.index(pokemon.nature) if pokemon.nature in NATURES else 0
    raised,lowered=NATURE_STATS[index//5],NATURE_STATS[index%5]
    if raised!=lowered:
        if name==raised:value=value*110//100
        elif name==lowered:value=value*90//100
    return max(1,value)


def grant_effort(pokemon,defeated_species):
    gained={};remaining=max(0,510-sum(max(0,int(value)) for value in pokemon.evs.values()))
    factor=2 if pokemon.held_item=='macho_brace' else 1
    for name,amount in MECHANICS['species'].get(str(defeated_species),{}).get('ev_yield',{}).items():
        value=max(0,int(pokemon.evs.get(name,0)));delta=min(remaining,max(0,252-value),int(amount)*factor)
        if delta:pokemon.evs[name]=value+delta;remaining-=delta;gained[name]=delta
    return gained
