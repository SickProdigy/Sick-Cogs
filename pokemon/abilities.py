"""Supported active ability behavior for bundled species."""
from .data import MOVES,SPECIES,MECHANICS,effectiveness


def ability_key(name):return str(name).casefold().replace(' ','_').replace('-','_')


class AbilityEffects:
    def ability(self,player,*,attacking=None):
        raw=self.kanto_ability(player);key=ability_key(raw)
        own=ability_key(self.kanto_ability(True));other=ability_key(self.kanto_ability(False))
        if key!='neutralizing_gas' and ((own=='neutralizing_gas' and self.player_hp>0) or (other=='neutralizing_gas' and self.wild_hp>0)):return ''
        if attacking is not None and attacking!=player and ability_key(self.kanto_ability(attacking)) in {'mold_breaker','teravolt','turboblaze'} and 'breakable' in MECHANICS['ability_flags'].get(raw,[]):return ''
        return key

    def active_weather(self):
        if any(self.ability(side) in {'cloud_nine','air_lock'} and self.effect_hp(side)>0 for side in (True,False)):return ''
        return self.effects.get('weather',{}).get('kind','')

    def ability_gender(self,player):
        if player:return self.player.gender
        return self.wild_gender if self.wild_gender!='unknown' else self.wild_native()['gender']

    def ability_stage(self,target,stat,delta,*,opposing=True):
        key=self.ability(target,attacking=not target if opposing else None)
        if delta<0 and opposing and (key in {'clear_body','white_smoke'} or (stat=='attack' and key=='hyper_cutter') or (stat=='accuracy' and key in {'keen_eye','illuminate'})):return False
        if key=='simple':delta*=2
        stages=self.player_stages if target else self.wild_stages;before=int(stages.get(stat,0));stages[stat]=max(-6,min(6,before+delta))
        if stages[stat]<before and opposing and key in {'competitive','defiant'}:
            boosted='special_attack' if key=='competitive' else 'attack';stages[boosted]=min(6,int(stages.get(boosted,0))+2)
        return stages[stat]!=before

    def ability_enter(self,player):
        side=self.effect_side(player);identity=self.effect_identity(player)
        if self.effect_hp(player)<=0:return
        key=self.ability(player);stamp=f"{identity}:{key}"
        if side.get('ability_entered')==stamp:return
        side['ability_entered']=stamp;lines=self.effects.setdefault('entry_messages',[])
        if key=='trace':
            raw=self.kanto_ability(not player)
            if raw and ability_key(raw)!='trace' and 'notrace' not in MECHANICS['ability_flags'].get(raw,[]):side['ability_override']=raw;key=self.ability(player);lines.append(f"Trace copied {raw}.")
        side['ability_entered']=f"{identity}:{key}"
        if key=='intimidate':
            immune=self.ability(not player) in {'inner_focus','own_tempo','oblivious','scrappy'}
            if not immune and self.ability_stage(not player,'attack',-1):lines.append(f"Intimidate lowered {self.effect_name(not player)}'s Attack.")
        elif key=='download':
            stat='attack' if self.effect_stat(not player,'defense')<self.effect_stat(not player,'special_defense') else 'special_attack'
            self.ability_stage(player,stat,1,opposing=False);lines.append(f"Download raised {stat.replace('_',' ')}.")
        elif key in {'sand_stream','drizzle','drought','snow_warning'}:
            weather={'sand_stream':'sand','drizzle':'rain','drought':'sun','snow_warning':'hail'}[key];self.effects['weather']={'kind':weather,'turns':5};lines.append(f"{self.kanto_ability(player)} changed the weather to {weather}.")
        elif key=='frisk':
            item=self.ability_held_item(not player)
            if item:lines.append(f"Frisk revealed {item.replace('_',' ')}.")
        elif key=='forewarn':
            keys=self.effect_moves(not player)
            if keys:lines.append(f"Forewarn sensed {MOVES[max(keys,key=lambda key:MOVES[key].power)].name}.")

    def ability_held_item(self,player):
        if player:return self.player.held_item
        if self.opponent_party:return self.opponent_party[self.opponent_index].get('held_item','')
        return self.wild_native().get('held_item','')

    def ability_pp_cost(self,player,key):
        move=MOVES[key]
        return 2 if self.ability(not player)=='pressure' and move.target not in {'self','allySide','allies','allyTeam','all'} else 1

    def ability_consume_pp(self,player,key):
        if key=="struggle" or self.effect_free_continuation(player,key):return 0
        pp=self.effect_pp(player);before=int(pp.get(key,MOVES[key].pp));paid=min(before,self.ability_pp_cost(player,key));pp[key]=max(0,before-paid)
        return paid

    def ability_trapped(self,player):
        if 'ghost' in self.effect_types(player):return False
        other=self.ability(not player)
        if other=='shadow_tag':return self.ability(player)!='shadow_tag'
        if other=='magnet_pull':return 'steel' in self.effect_types(player)
        if other=='arena_trap':return 'flying' not in self.effect_types(player) and self.ability(player)!='levitate'
        return False

    def ability_status_immune(self,player,status):
        key=self.ability(player,attacking=not player)
        return (key=='leaf_guard' and self.active_weather()=='sun') or (status in {'poison','toxic'} and key=='immunity') or (status=='burn' and key=='water_veil') or (status=='freeze' and key=='magma_armor') or (status=='paralysis' and key=='limber') or (status=='sleep' and key in {'insomnia','vital_spirit'}) or (status=='confusion' and key=='own_tempo') or (status=='flinch' and key=='inner_focus')

    def ability_stat(self,player,stat,value):
        key=self.ability(player);status=self.player_status if player else self.wild_status;weather=self.active_weather()
        if stat=='attack':
            if key in {'huge_power','pure_power'}:value*=2
            elif key=='hustle' or (key=='guts' and status):value=value*3//2
        elif stat=='special_attack' and key=='solar_power' and weather=='sun':value=value*3//2
        elif stat=='speed':
            if (key=='chlorophyll' and weather=='sun') or (key=='swift_swim' and weather=='rain'):value*=2
            elif key=='quick_feet' and status:value=value*3//2
        if key=='defeatist' and stat in {'attack','special_attack'} and self.effect_hp(player)*2<=self.effect_max_hp(player):value=max(1,value//2)
        if stat=='speed' and key=='sand_rush' and weather=='sand':value*=2
        return self.item_stats(player,stat,value)

    def ability_accuracy(self,player,move,accuracy):
        own=self.ability(player);target=self.ability(not player,attacking=player)
        if own=='no_guard' or target=='no_guard':return 1000000
        if own=='compound_eyes':accuracy*=1.3
        if own=='hustle' and move.category=='physical':accuracy*=0.8
        if target=='tangled_feet' and (self.wild_confusion_turns if player else self.player_confusion_turns)>0:accuracy*=0.5
        if (target=='sand_veil' and self.active_weather()=='sand') or (target=='snow_cloak' and self.active_weather() in {'hail','snow'}):accuracy*=0.8
        return accuracy

    def ability_block_move(self,move,player):
        key=self.ability(not player,attacking=player);target=self.effect_side(not player)
        if 'sound' in move.flags and key=='soundproof':return 'Soundproof blocked the move.'
        if move.type=='ground' and key=='levitate':return 'Levitate made the target immune.'
        if move.category!='status' and key=='wonder_guard' and effectiveness(move.type,self.effect_types(not player))<=1:return 'Wonder Guard blocked the move.'
        if move.type in {'electric','water','grass'} and key in {'motor_drive','storm_drain','sap_sipper'}:
            wanted={'motor_drive':'electric','storm_drain':'water','sap_sipper':'grass'}
            if move.type==wanted[key]:self.ability_stage(not player,{'motor_drive':'speed','storm_drain':'special_attack','sap_sipper':'attack'}[key],1,opposing=False);return 'The target absorbed the move with its ability.'
        if move.effect=='ohko' and key=='sturdy':return 'Sturdy prevented the one-hit knockout.'
        if (move.type=='water' and key in {'water_absorb','dry_skin'}) or (move.type=='electric' and key=='volt_absorb'):
            self.effect_set_hp(not player,self.effect_hp(not player)+max(1,self.effect_max_hp(not player)//4));return 'The target absorbed the move and restored HP.'
        if move.type=='electric' and key=='lightning_rod':self.ability_stage(not player,'special_attack',1,opposing=False);return 'Lightning Rod absorbed the move and raised Special Attack.'
        if move.type=='fire' and key=='flash_fire':target['flash_fire']=True;return 'Flash Fire absorbed the move.'
        return None

    def ability_damage(self,player,move,damage,critical):
        if move.effect.startswith("fixed-") or move.effect in {"level","half","ohko"}:return damage
        own=self.ability(player);target=self.ability(not player,attacking=player);matchup=effectiveness(move.type,self.effect_types(not player));factor=1.0
        if own=='adaptability' and move.type in self.effect_types(player):factor*=4/3
        if own=='technician' and move.power<=60:factor*=1.5
        if own=='iron_fist' and 'punch' in move.flags:factor*=1.2
        if own=='reckless' and (move.drain<0 or move.name in {'Jump Kick','High Jump Kick'}):factor*=1.2
        if own=='tinted_lens' and 0<matchup<1:factor*=2
        if own=='sniper' and critical:factor*=1.5
        if own=='rivalry':
            genders=(self.ability_gender(player),self.ability_gender(not player))
            if all(gender in {'male','female'} for gender in genders):factor*=1.25 if genders[0]==genders[1] else 0.75
        low={'overgrow':'grass','blaze':'fire','torrent':'water','swarm':'bug'}
        if own in low and move.type==low[own] and self.effect_hp(player)*3<=self.effect_max_hp(player):factor*=1.5
        if move.type=='fire' and self.effect_side(player).get('flash_fire'):factor*=1.5
        if target=='thick_fat' and move.type in {'fire','ice'}:factor*=0.5
        if target in {'filter','solid_rock'} and matchup>1:factor*=0.75
        if target=='dry_skin' and move.type=='fire':factor*=1.25
        if own=='sand_force' and self.active_weather()=='sand' and move.type in {'rock','ground','steel'}:factor*=1.3
        return max(1,int(damage*factor)) if damage else 0

    def ability_secondary(self,player,chance):return min(100,chance*(2 if self.ability(player)=='serene_grace' else 1))

    def ability_contact(self,move,player,rng,critical):
        target=self.ability(not player,attacking=player)
        if self.effect_side(not player).get('last_hit_substitute'):return
        if critical and target=='anger_point' and self.effect_hp(not player)>0:self.ability_stage(not player,'attack',12,opposing=False)
        if target=='cursed_body' and rng.randrange(100)<30:
            key=self.effect_side(player).get('last_move')
            if key in self.effect_moves(player):self.effect_side(player).update(disabled=key,disable_turns=4)
        if 'contact' not in move.flags or self.effect_hp(player)<=0:return
        statuses={'static':'paralysis','poison_point':'poison','flame_body':'burn'}
        if target in statuses and rng.randrange(100)<30:self._set_status(statuses[target],player,rng)
        elif target=='effect_spore' and 'grass' not in self.effect_types(player) and rng.randrange(100)<30:self._set_status(('poison','paralysis','sleep')[rng.randrange(3)],player,rng)
        elif target=='cute_charm' and self.ability(player)!='oblivious' and rng.randrange(100)<30:
            left,right=self.ability_gender(player),self.ability_gender(not player)
            if left in {'male','female'} and right in {'male','female'} and left!=right:self.effect_side(player)['attracted_by']=self.effect_identity(not player)

    def ability_indirect_immune(self,player,reason):
        return self.ability(player)=='magic_guard' and reason in {'burn','poison','weather','binding','seed','curse','recoil','crash','liquid_ooze','nightmare'}

    def ability_end_turn(self):
        lines=[]
        for player in (True,False):
            if self.effect_hp(player)<=0:continue
            key=self.ability(player);status=self.player_status if player else self.wild_status;weather=self.active_weather()
            if key=='speed_boost':self.ability_stage(player,'speed',1,opposing=False)
            cure=(key=='hydration' and weather=='rain') or (key=='shed_skin' and status and self.rng().randrange(3)==0)
            if cure:
                if player:self.player_status='';self.player_status_turns=0
                else:self.wild_status='';self.wild_status_turns=0
                lines.append(f"{self.effect_name(player)} recovered with its ability.")
            if (key=='rain_dish' and weather=='rain') or (key=='ice_body' and weather=='hail'):self.effect_set_hp(player,self.effect_hp(player)+max(1,self.effect_max_hp(player)//16))
            if key=='dry_skin' and weather=='rain':self.effect_set_hp(player,self.effect_hp(player)+max(1,self.effect_max_hp(player)//8))
            if (key=='dry_skin' or key=='solar_power') and weather=='sun':self.effect_deal(player,max(1,self.effect_max_hp(player)//8),direct=False,reason='weather')
        return lines

    def ability_item_locked(self,player,*,attacking=None):return self.ability(player,attacking=attacking)=='sticky_hold'

    def ability_berry_threshold(self,player,ordinary):return 0.5 if self.ability(player)=='gluttony' and ordinary<0.5 else ordinary

    def ability_after_battle(self):
        if self.state not in {'won','caught'} or self.effects.get('pickup_done'):return
        self.effects['pickup_done']=True
        import random
        for pokemon in self.party:
            if ability_key(pokemon.ability)=='pickup' and not pokemon.held_item:
                rng=random.Random(f"pickup:{self.seed}:{self.encounter_id}:{pokemon.instance_id}")
                if rng.randrange(10)==0:pokemon.held_item=('potion','revive','poke_ball')[rng.randrange(3)]
