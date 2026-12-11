"""Bounded, deterministic Day Care progress driven by settled victories."""
import hashlib
import random
from .data import SPECIES,MECHANICS,MOVE_ACQUISITION,MOVES
from .models import OwnedPokemon
from .training import STAT_KEYS
from .abilities import ability_key

MAX_EGGS=10
EGG_INTERVAL=5


def daycare_state(conf):
    state=conf.setdefault('daycare',{})
    for key,value in [('parents',[]),('eggs',[]),('progress',0),('sequence',0)]:state.setdefault(key,value)
    return state


def breeding_pair(parents):
    if len(parents)!=2:return None,'Deposit two compatible Pokemon.'
    left,right=parents
    if left.instance_id==right.instance_id:return None,'Two different Pokemon are required.'
    groups=[set(MECHANICS['species'].get(str(owned.species_id),{}).get('egg_groups',[])) for owned in parents]
    if any(not group or 'no-eggs' in group or 'undiscovered' in group for group in groups):return None,'An Undiscovered-group Pokemon cannot breed.'
    if left.species_id==132 and right.species_id==132:return None,'Two Ditto cannot produce an Egg.'
    if 132 in {left.species_id,right.species_id}:return (right,left) if left.species_id==132 else (left,right),'Compatible with Ditto.'
    if not groups[0]&groups[1]:return None,'Their Egg Groups do not match.'
    if {left.gender,right.gender}!={'male','female'}:return None,'This pair needs a female and a male, or Ditto.'
    return (left,right) if left.gender=='female' else (right,left),'Compatible Egg Groups.'


def egg_species(species_id):
    current=int(species_id);seen=set()
    while current not in seen:
        seen.add(current);parent=MECHANICS['species'].get(str(current),{}).get('evolves_from')
        if parent not in SPECIES or parent>251:return current
        current=parent
    return current


def create_egg(parents,seed,sequence,guild_id=None):
    pair,reason=breeding_pair(parents)
    if pair is None:raise ValueError(reason)
    mother,father=pair;digest=hashlib.sha256(f'{seed}:{sequence}:egg'.encode()).hexdigest();rng=random.Random(digest)
    sid=egg_species(mother.species_id)
    if sid in {29,32}:sid=(29,32)[rng.randrange(2)]
    owned=OwnedPokemon.create('egg-'+digest[:24],sid,1,seed=rng.getrandbits(128),shiny=rng.randrange(4096)==0,guild_id=guild_id)
    owned.origin='daycare';owned.caught_at=None;owned.friendship=70
    for stat in rng.sample(list(STAT_KEYS),3):owned.ivs[stat]=parents[rng.randrange(2)].ivs.get(stat,0)
    stones=[parent for parent in parents if parent.held_item=='everstone']
    if stones:owned.nature=stones[rng.randrange(len(stones))].nature
    slots=SPECIES[mother.species_id].abilities;slot=slots.index(mother.ability) if mother.ability in slots else 0
    abilities=SPECIES[sid].abilities
    if abilities:
        slot=min(slot,len(abilities)-1)
        if len(abilities)>1 and rng.randrange(100)>=80:slot=1-slot if len(abilities)==2 else rng.randrange(len(abilities))
        owned.ability=abilities[slot]
    entry=MOVE_ACQUISITION[str(sid)];known=[*owned.moves]
    common=set(mother.moves)&set(father.moves)
    known.extend(key for level,key in entry['level'] if key in common)
    known.extend(key for key in (mother.moves if father.species_id==132 else father.moves) if key in entry['machine'])
    known.extend(key for parent in parents for key in parent.moves if key in entry['egg'])
    owned.moves=tuple(dict.fromkeys(known))[-4:];owned.move_pp={key:MOVES[key].pp for key in owned.moves}
    cycles=max(1,int(MECHANICS['species'][str(sid)].get('hatch_cycles',20)))
    return {'id':digest[:24],'pokemon':owned.raw(),'cycles_remaining':cycles}


def advance_daycare(conf,battle):
    if battle.state not in {'won','caught'}:return []
    state=daycare_state(conf);messages=[];owned={raw['instance_id']:OwnedPokemon.from_raw(raw) for raw in conf.get('collection',[])}
    warm=any(ability_key(owned[identity].ability) in {'flame_body','magma_armor'} for identity in conf.get('party',[]) if identity in owned and not owned[identity].in_daycare and owned[identity].current_hp!=0)
    for index,egg in enumerate(state['eggs'],1):
        before=max(0,int(egg.get('cycles_remaining',0)));egg['cycles_remaining']=max(0,before-(2 if warm else 1))
        if before and not egg['cycles_remaining']:messages.append(f'Day Care Egg {index} is ready to hatch: poke daycare hatch {index}.')
    parents=[owned[identity] for identity in state['parents'] if identity in owned and owned[identity].in_daycare]
    pair,_=breeding_pair(parents)
    if pair is None or not state.get('seed'):return messages
    state['progress']=min(EGG_INTERVAL,int(state.get('progress',0))+1)
    if state['progress']>=EGG_INTERVAL and len(state['eggs'])<MAX_EGGS:
        state['sequence']=int(state.get('sequence',0))+1;state['eggs'].append(create_egg(parents,state['seed'],state['sequence'],battle.guild_id));state['progress']=0
        messages.append('The Day Care found an Egg! Check poke daycare.')
    return messages
