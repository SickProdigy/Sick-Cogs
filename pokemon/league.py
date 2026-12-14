"""Regional League gauntlets and Hall of Fame without extra badge keys."""
from dataclasses import dataclass
import json
from pathlib import Path
from datetime import datetime,timezone
from .gyms import Gym,REGION_GYMS,GYMS,campaign_unlocked,GYM_LEADER_ASSETS


@dataclass(frozen=True)
class LeagueTrainer(Gym):
    title:str='Elite Four'


KANTO_LEAGUE=(
    LeagueTrainer('league_kanto_lorelei','Elite Four Victory','🏆','Lorelei','Indigo Plateau',((87,52),(91,51),(80,52),(124,54),(131,54))),
    LeagueTrainer('league_kanto_bruno','Elite Four Victory','🏆','Bruno','Indigo Plateau',((95,51),(107,53),(106,53),(95,54),(68,56))),
    LeagueTrainer('league_kanto_agatha','Elite Four Victory','🏆','Agatha','Indigo Plateau',((94,54),(42,54),(93,53),(24,56),(94,58))),
    LeagueTrainer('league_kanto_lance','Elite Four Victory','🏆','Lance','Indigo Plateau',((130,56),(148,54),(148,54),(142,58),(149,60))),
    LeagueTrainer('league_kanto_blue','Kanto Champion','🏆','Blue','Indigo Plateau',((18,59),(65,57),(112,59),(103,59),(130,61),(6,63)),title='Champion'),
)
KANTO_REMATCH=(
    LeagueTrainer('league_rematch_lorelei','Elite Four Victory','🏆','Lorelei','Indigo Plateau',((87,64),(91,63),(221,63),(124,66),(131,66))),
    LeagueTrainer('league_rematch_bruno','Elite Four Victory','🏆','Bruno','Indigo Plateau',((208,65),(107,65),(106,65),(208,66),(68,68))),
    LeagueTrainer('league_rematch_agatha','Elite Four Victory','🏆','Agatha','Indigo Plateau',((94,66),(169,66),(200,65),(24,68),(94,70))),
    LeagueTrainer('league_rematch_lance','Elite Four Victory','🏆','Lance','Indigo Plateau',((130,68),(149,66),(230,66),(142,70),(149,72))),
    LeagueTrainer('league_rematch_blue','Kanto Champion','🏆','Blue','Indigo Plateau',((214,72),(65,73),(248,72),(103,73),(130,73),(6,75)),title='Champion'),
)
JOHTO_LEAGUE=(
    LeagueTrainer('league_johto_will','Elite Four Victory','🏆','Will','Indigo Plateau',((178,40),(124,41),(103,41),(80,41),(178,42)),'johto'),
    LeagueTrainer('league_johto_koga','Elite Four Victory','🏆','Koga','Indigo Plateau',((168,40),(49,41),(205,43),(89,42),(169,44)),'johto'),
    LeagueTrainer('league_johto_bruno','Elite Four Victory','🏆','Bruno','Indigo Plateau',((237,42),(106,42),(107,42),(95,43),(68,46)),'johto'),
    LeagueTrainer('league_johto_karen','Elite Four Victory','🏆','Karen','Indigo Plateau',((197,42),(45,42),(94,45),(198,44),(229,47)),'johto'),
    LeagueTrainer('league_johto_lance','Johto Champion','🏆','Lance','Indigo Plateau',((130,44),(149,47),(149,47),(142,46),(6,46),(149,50)),'johto',title='Champion'),
)
RED=LeagueTrainer('league_red','Mt. Silver Victory','🏆','Red','Mt. Silver',((25,81),(196,73),(143,75),(3,77),(6,77),(9,77)),'johto',title='Trainer')
TRAINER_LOADOUTS=json.loads(Path(__file__).with_name('trainer_loadouts.json').read_text(encoding='utf-8'))['trainers']
LEAGUE_ROUTES={'kanto':KANTO_LEAGUE,'kanto_rematch':KANTO_REMATCH,'johto':JOHTO_LEAGUE,'red':(RED,)}
LEAGUE_TRAINERS={trainer.key:trainer for route in LEAGUE_ROUTES.values() for trainer in route}
TRAINERS={**GYMS,**LEAGUE_TRAINERS}
for _trainer in LEAGUE_TRAINERS.values():
    _name=_trainer.leader.casefold()
    if _trainer.region=="johto" and _name=="lance":_name="champion"
    GYM_LEADER_ASSETS[_trainer.key]=f"league-{_name}-{'crystal' if _trainer.region=='johto' else 'frlg'}.png"


def league_state(conf,route):
    state=conf.setdefault('league',{}).setdefault(route,{})
    for key,value in [('active',False),('next',0),('roster',[]),('wins',0),('hall_of_fame',[])]:state.setdefault(key,value)
    return state


def league_unlocked(conf,route):
    if route not in LEAGUE_ROUTES:return False
    region='johto' if route in {'johto','red'} else 'kanto'
    if not campaign_unlocked(conf,region) and not conf.get('league',{}).get(route,{}).get('active'):return False
    badges=set(conf.get('badges',[]))
    required=REGION_GYMS['johto' if route in {'johto','red'} else 'kanto']
    if not all(gym.key in badges for gym in required):return False
    if route=='kanto_rematch':return int(conf.get('league',{}).get('kanto',{}).get('wins',0))>0
    if route=='red':return all(gym.key in badges for region in ('kanto','johto') for gym in REGION_GYMS[region]) and int(conf.get('league',{}).get('johto',{}).get('wins',0))>0
    return True


def clear_league_run(conf,route):
    state=league_state(conf,route);identities=set(state.get('roster',[]))
    for raw in conf.get('collection',[]):
        if raw.get('instance_id') in identities:raw['in_league']=False
    state.update(active=False,next=0,roster=[],battle_id=None)


def settle_league(conf,battle):
    route=battle.effects.get('league_route')
    if route not in LEAGUE_ROUTES or battle.state=='active':return ''
    state=league_state(conf,route)
    if not state.get('active') or str(state.get('battle_id'))!=str(battle.encounter_id):return ''
    index=int(state.get('next',0));trainers=LEAGUE_ROUTES[route]
    if index>=len(trainers) or trainers[index].key!=battle.gym_key:return ''
    results=conf.setdefault('league_results',{});results[str(battle.encounter_id)]={'state':battle.state,'route':route}
    while len(results)>100:results.pop(next(iter(results)))
    state['battle_id']=None
    if battle.state!='won':clear_league_run(conf,route);return 'The League run ended. Your team is available again.'
    state['next']=index+1
    if state['next']<len(trainers):return f"League stage {index+1}/{len(trainers)} complete. Next: {trainers[index+1].leader}."
    state['wins']=int(state.get('wins',0))+1
    members=[{'species_id':int(raw['species_id']),'level':int(raw['level']),'shiny':bool(raw.get('shiny')),'nickname':raw.get('nickname')} for raw in conf.get('collection',[]) if raw.get('instance_id') in state['roster']]
    state['hall_of_fame']=[*state.get('hall_of_fame',[]),{'at':datetime.now(timezone.utc).isoformat(),'team':members}][-10:]
    clear_league_run(conf,route)
    return 'Hall of Fame recorded! Your League team is available again.' if route!='red' else 'Red was defeated at Mt. Silver! Your team is available again.'
