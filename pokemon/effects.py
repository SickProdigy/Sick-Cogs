"""Serializable singles-battle effects used by the standard ruleset.

All counters, copied moves, and field decisions live in Battle.effects. Rendering
and Discord retries never run these transitions.
"""
from dataclasses import replace

from .data import MOVES, SPECIES, effectiveness, moves_for_level


class BattleEffects:
    def effect_side(self,player):
        return self.effects.setdefault("player" if player else "wild",{})

    def effect_hp(self,player):return self.player_hp if player else self.wild_hp
    def effect_max_hp(self,player):return self.max_hp(self.player) if player else self.wild_max_hp
    def effect_name(self,player):return SPECIES[self.player.species_id if player else self.wild_species_id].name
    def effect_identity(self,player):return self.player.instance_id if player else f"opponent:{self.opponent_index}"
    def effect_types(self,player):return tuple(self.effect_side(player).get("types") or SPECIES[self.player.species_id if player else self.wild_species_id].types)
    def effect_set_hp(self,player,value):
        value=max(0,min(self.effect_max_hp(player),int(value)))
        if player:self.player_hp=value;self.party_hp[self.player.instance_id]=value
        else:self.wild_hp=value

    def effect_moves(self,player):
        if player:
            keys=tuple(self.player.moves)
            if self.effects.get("player",{}).get("bide") or self.effects.get("player",{}).get("rollout"):return keys
            return keys if any(self.player.move_pp.get(key,MOVES[key].pp)>0 for key in keys) else ("struggle",)
        return tuple(self.effects.get("wild",{}).get("moves") or moves_for_level(self.wild_species_id,self.wild_level))

    def effect_pp(self,player):return self.player.move_pp if player else self.wild_pp

    def effect_forced_move(self,player):
        state=self.effects.get("player" if player else "wild",{})
        if state.get("bide"):return "bide"
        if state.get("rollout"):return "rollout"
        key=state.get("encore")
        if key and key in self.effect_moves(player) and self.effect_pp(player).get(key,MOVES[key].pp)>0:return key
        return None

    def effect_begin_turn(self):
        self.effects.pop("selected",None);self.effects.pop("prepaid",None)
        for player in (True,False):
            state=self.effect_side(player)
            for key in ("protect","endure","damage_received") :state.pop(key,None)

    def effect_deal(self,target,amount,*,move=None,direct=True):
        state=self.effect_side(target);before=self.effect_hp(target)
        amount=max(0,int(amount))
        if not amount:return 0
        if direct and state.get("endure") and before>0:amount=min(amount,max(0,before-1))
        self.effect_set_hp(target,before-amount);actual=before-self.effect_hp(target)
        if direct and actual:
            previous=state.get("damage_received",{})
            category=move.category if move else "physical"
            accumulated=previous.get("amount",0) if previous.get("turn")==self.turn and previous.get("category")==category else 0
            state["damage_received"]={"amount":actual+accumulated,"category":category,"turn":self.turn}
            if move:state["last_received_type"]=move.type
            if state.get("bide"):state["bide"]["damage"]+=actual
            if self.effect_hp(target)==0 and state.get("destiny_bond"):
                self.effect_set_hp(not target,0)
        return actual

    def effect_clear(self,player,*,baton=False):
        state=self.effect_side(player)
        if player:
            saved=self.effects.get("mimic",{}).pop(self.player.instance_id,None)
            if saved:
                copied=saved.get("copied")
                self.player.moves=tuple("mimic" if key==copied else key for key in self.player.moves)
                self.player.move_pp.pop(copied,None);self.player.move_pp["mimic"]=saved["pp"].get("mimic",MOVES["mimic"].pp)
        carry={key:state[key] for key in (("perish","curse","safeguard") if baton else ("safeguard",)) if key in state}
        self.effects["player" if player else "wild"]=carry
        # Mean Look and Spider Web end when the trapping Pokemon leaves.
        self.effect_side(not player).pop("trapped",None)
        if not baton:
            (self.player_stages if player else self.wild_stages).clear()

    def effect_entry(self,player):
        layers=int(self.effects.get("spikes_player" if player else "spikes_wild",0))
        if layers and "flying" not in self.effect_types(player):
            maximum=self.effect_max_hp(player);damage=maximum//8 if layers==1 else maximum//6 if layers==2 else maximum//4
            self.effect_deal(player,max(1,damage),direct=False)
            return f"{self.effect_name(player)} was hurt by Spikes."
        return ""

    def persistent_party_raw(self,pokemon):
        raw=pokemon.raw();saved=self.effects.get("mimic",{}).get(pokemon.instance_id)
        if saved:
            raw["moves"]=["mimic" if key==saved.get("copied") else key for key in raw["moves"]]
            raw["move_pp"].pop(saved.get("copied"),None);raw["move_pp"]["mimic"]=saved["pp"].get("mimic",MOVES["mimic"].pp)
        return raw

    def _effect_special(self,move,player,rng,previous):
        """Return narration for handled moves; None delegates to ordinary damage."""
        name=move.name;state=self.effect_side(player);target=self.effect_side(not player)
        user=self.effect_name(player);other=self.effect_name(not player)
        prefix=f"{user} used {name}; "
        def done(text):return prefix+text+"."
        stages=self.player_stages if player else self.wild_stages
        target_stages=self.wild_stages if player else self.player_stages
        if name in {"Protect","Detect","Endure"}:
            streak=int(state.get("protection_streak",0)) if previous in {"Protect","Detect","Endure"} else 0
            success=streak==0 or rng.randrange(3**min(streak,8))==0
            state["protection_streak"]=streak+1 if success else 0
            if success:state["endure" if name=="Endure" else "protect"]=True
            return done("braced itself" if success and name=="Endure" else "protected itself" if success else "but it failed")
        if name in {"Rain Dance","Sunny Day","Sandstorm"}:
            self.effects["weather"]={"kind":{"Rain Dance":"rain","Sunny Day":"sun","Sandstorm":"sand"}[name],"turns":5}
            return done("the weather changed")
        if name=="Safeguard":state["safeguard"]=5;return done("the team is protected from status conditions")
        if name=="Spikes":
            key="spikes_wild" if player else "spikes_player";self.effects[key]=min(3,int(self.effects.get(key,0))+1)
            return done("scattered Spikes on the opposing side")
        if name=="Teleport" and state.get("trapped") and "ghost" not in self.effect_types(player):return done("but the user is trapped and cannot escape")
        if name in {"Mean Look","Spider Web"}:
            if "ghost" in self.effect_types(not player):return done("but the Ghost-type target cannot be trapped")
            target["trapped"]=True;return done(f"{other} cannot escape")
        if name in {"Foresight","Lock-On"}:
            if name=="Foresight":target["foresight"]=True;target_stages["evasion"]=0
            else:state["lock_on"]=self.effect_identity(not player);state["lock_on_until"]=self.turn+2
            return done("identified the target" if name=="Foresight" else "took aim at the target")
        if name=="Swagger":
            target_stages["attack"]=min(6,int(target_stages.get("attack",0))+2)
            applied=self._set_status("confusion",not player,rng)
            return done(f"{other}'s Attack rose"+(" and it became confused" if applied else ""))
        if name=="Psych Up":stages.clear();stages.update(target_stages);return done("copied the target's stat changes")
        if name=="Pain Split":
            hp=(self.effect_hp(player)+self.effect_hp(not player))//2
            self.effect_set_hp(player,hp);self.effect_set_hp(not player,hp)
            return done("shared the remaining HP")
        if name=="Curse":
            if "ghost" in self.effect_types(player):
                if target.get("curse"):return done("but it failed")
                target["curse"]=True;self.effect_deal(player,max(1,self.effect_max_hp(player)//2),direct=False)
                return done(f"placed a curse on {other}")
            for stat,amount in (("speed",-1),("attack",1),("defense",1)):stages[stat]=max(-6,min(6,int(stages.get(stat,0))+amount))
            return done("lowered its Speed and raised its Attack and Defense")
        if name=="Destiny Bond":
            if previous=="Destiny Bond":return done("but it failed")
            state["destiny_bond"]=True;return done("is trying to take its attacker down with it")
        if name=="Perish Song":
            for side in (state,target):
                if "perish" not in side:side["perish"]=4
            return done("both active Pokemon heard the perish song")
        if name=="Heal Bell":
            if player:
                self.player_status="";self.player_status_turns=0
                for owned in self.party:
                    self.party_status[owned.instance_id]="";self.party_status_turns[owned.instance_id]=0
            else:
                self.wild_status="";self.wild_status_turns=0
                for opponent in self.opponent_party:opponent["status"]="";opponent["status_turns"]=0
            return done("cured the team's status conditions")
        if name in {"Mimic","Sketch","Spite","Encore","Conversion 2"}:
            last=target.get("last_move");key=last if last in MOVES else None
            if not key and name!="Conversion 2":return done("but the target has no previous move")
            pp=self.effect_pp(not player)
            if name=="Spite":
                side="wild" if player else "player"
                pending=self.effects.get("selected",{}).get(side)==key and not getattr(self,"wild_acted" if player else "player_acted",False) and self.effects.get("prepaid",{}).get(side)
                remaining=max(0,int(pp.get(key,MOVES[key].pp))+(1 if pending else 0)-4)
                pp[key]=max(0,remaining-(1 if pending else 0))
                if pending and not remaining:target["force_struggle"]=True
                return done(f"reduced {MOVES[key].name}'s PP")
            if name=="Encore":
                if key in {"mimic","sketch","encore","transform","mirror_move","struggle"} or pp.get(key,MOVES[key].pp)<=0:return done("but it failed")
                target["encore"]=key;target["encore_turns"]=4 if getattr(self,"wild_acted" if player else "player_acted",False) else 3;return done(f"{other} must repeat {MOVES[key].name}")
            if name=="Conversion 2":
                last_type=state.get("last_received_type")
                if not last_type:return done("but no damaging move has hit the user")
                types=[kind for kind in ("normal","fire","water","electric","grass","ice","fighting","poison","ground","flying","psychic","bug","rock","ghost","dragon","dark","steel","fairy") if effectiveness(last_type,(kind,))<1 and (kind,)!=self.effect_types(player)]
                if not types:return done("but it failed")
                state["types"]=[types[rng.randrange(len(types))]];return done(f"became {state['types'][0]} type")
            moves=list(self.effect_moves(player));own_key="mimic" if name=="Mimic" else "sketch"
            if key in moves or key in {"mimic","sketch","struggle"} or own_key not in moves:return done("but it failed")
            if player:
                if name=="Mimic":self.effects.setdefault("mimic",{}).setdefault(self.player.instance_id,{"moves":list(moves),"pp":dict(self.player.move_pp),"copied":key})
                moves[moves.index(own_key)]=key;self.player.moves=tuple(moves);self.player.move_pp.pop(own_key,None);self.player.move_pp[key]=5 if name=="Mimic" else MOVES[key].pp
            else:
                moves[moves.index(own_key)]=key;state["moves"]=moves;self.wild_pp[key]=5 if name=="Mimic" else MOVES[key].pp
                if name=="Sketch":state["sketched"]=True
            return done(f"{'temporarily copied' if name=='Mimic' else 'permanently learned'} {MOVES[key].name}")
        if name=="Bide":
            charge=state.get("bide")
            if charge is None:state["bide"]={"turns":2,"damage":0};return done("is storing energy")
            charge["turns"]-=1
            if charge["turns"]>0:return done("is storing energy")
            state.pop("bide",None)
            damage=self.effect_deal(not player,charge["damage"]*2,move=move)
            return done(f"unleashed its energy for {damage} damage" if damage else "but it failed")
        if name in {"Mirror Coat","Psywave"}:
            if effectiveness(move.type,self.effect_types(not player))==0:return done("the target is immune")
            if name=="Mirror Coat":
                hit=state.get("damage_received",{})
                if hit.get("turn")!=self.turn or hit.get("category")!="special":return done("but it failed")
                amount=hit["amount"]*2
            else:amount=max(1,(self.player.level if player else self.wild_level)*(50+rng.randrange(101))//100)
            return done(f"dealt {self.effect_deal(not player,amount,move=move)} damage")
        if name=="Baton Pass":return self.effect_baton_pass(player)
        if name=="Future Sight":
            if any(hit["target"]==(not player) for hit in self.effects.setdefault("future_sight",[])):return done("but a future attack is already pending")
            attack=self.stage_stat(self.stat(self.player,"special_attack") if player else self.wild_stat("special_attack"),stages.get("special_attack",0))
            self.effects["future_sight"].append({"target":not player,"due":self.turn+3,"attack":attack,"level":self.player.level if player else self.wild_level,"types":list(self.effect_types(player))})
            return done("foresaw an attack")
        if name in {"Morning Sun","Synthesis","Moonlight"}:
            weather=self.effects.get("weather",{}).get("kind")
            maximum=self.effect_max_hp(player);amount=maximum*2//3 if weather=="sun" else maximum//4 if weather else maximum//2
            before=self.effect_hp(player);self.effect_set_hp(player,before+max(1,amount))
            return done(f"restored {self.effect_hp(player)-before} HP")
        return None

    def _effect_attack(self,move,player):
        state=self.effect_side(player);target=self.effect_side(not player);rng=self.rng()
        side="player" if player else "wild";selected=self.effects.get("selected",{}).get(side)
        forced=state.get("encore")
        if selected and forced in MOVES and forced!=selected and forced in self.effect_moves(player) and self.effect_pp(player).get(forced,MOVES[forced].pp)>0:
            pp=self.effect_pp(player)
            if self.effects.get("prepaid",{}).get(side):pp[selected]=min(MOVES[selected].pp,int(pp.get(selected,0))+1)
            pp[forced]=int(pp.get(forced,MOVES[forced].pp))-1;move=MOVES[forced];self.effects["selected"][side]=forced
        if state.pop("force_struggle",False):move=MOVES["struggle"]
        setattr(self,"player_acted" if player else "wild_acted",True)
        state.pop("destiny_bond",None)
        if move.name in {"Sacred Fire","Flame Wheel"} and (self.player_status if player else self.wild_status)=="freeze":
            if player:self.player_status=""
            else:self.wild_status=""
        allowed,message=self._can_act(player,rng,move)
        if not allowed:
            state.pop("rollout",None);state.pop("bide",None);return message
        previous=state.get("last_name");state["last_name"]=move.name
        key=next((key for key,value in MOVES.items() if value.name==move.name),None)
        if key:state["last_move"]=key
        move=self._resolved_move(move,player);state["last_type"]=move.type
        if move.name not in {"Protect","Detect","Endure"}:state.pop("protection_streak",None)
        self_target=move.healing or move.name in {"Protect","Detect","Endure","Rain Dance","Sunny Day","Sandstorm","Safeguard","Spikes","Perish Song","Heal Bell","Psych Up","Conversion 2","Baton Pass","Future Sight","Teleport"} or (move.name=="Bide" and (not state.get("bide") or state["bide"]["turns"]>1)) or (move.name=="Curse" and "ghost" not in self.effect_types(player)) or (move.category=="status" and move.stat_changes and all(change>0 for stat,change in move.stat_changes))
        if target.get("protect") and not self_target:
            state.pop("rollout",None);return f"{self.effect_name(not player)} protected itself from {move.name}."
        aimed=not self_target and state.pop("lock_on",None)==self.effect_identity(not player)
        attack_stage=(self.player_stages if player else self.wild_stages).get("accuracy",0)
        evade_stage=0 if target.get("foresight") else (self.wild_stages if player else self.player_stages).get("evasion",0)
        stage=max(-6,min(6,attack_stage-evade_stage));accuracy=move.accuracy*(3+stage)/3 if stage>=0 else move.accuracy*3/(3-stage)
        if not self_target and not aimed and not move.always_hit and move.name not in {"Feint Attack","Swift","Foresight","Lock-On","Bide"} and rng.randrange(100)>=accuracy:
            state.pop("rollout",None);return f"{self.effect_name(player)} used {move.name}, but it missed."
        special=self._effect_special(move,player,rng,previous)
        if special is not None:return special
        if move.name=="Snore" and (self.player_status if player else self.wild_status)!="sleep":return f"{self.effect_name(player)} used Snore, but it is awake."
        if move.name=="Defense Curl":state["defense_curl"]=True
        if move.category=="status":return self._status_action(move,player,rng)
        if move.name=="Present":
            roll=rng.randrange(10)
            if roll>=8:
                before=self.effect_hp(not player);self.effect_set_hp(not player,before+max(1,self.effect_max_hp(not player)//4))
                return f"{self.effect_name(player)} used Present and healed {self.effect_name(not player)} for {self.effect_hp(not player)-before} HP."
            move=replace(move,power=40 if roll<4 else 80 if roll<7 else 120)
        if move.name=="Rollout":
            chain=int(state.get("rollout",0));move=replace(move,power=30*(2**chain)*(2 if state.get("defense_curl") else 1));state["rollout"]=chain+1
            if state["rollout"]>=5:state.pop("rollout",None)
        return self._effect_damage_attack(move,player,rng)

    def _effect_damage_attack(self,move,player,rng):
        user=self.effect_name(player);target_id=self.wild_species_id if player else self.player.species_id
        attack_name,defense_name=self.rules().damage_stats(move)
        own_stages=self.player_stages if player else self.wild_stages;target_stages=self.wild_stages if player else self.player_stages
        critical=rng.randrange(self.rules().critical_denominator(move,self.combat_speed(player)))==0
        attack_stage=self.rules().effective_stage(own_stages.get(attack_name,0),critical=critical,offensive=True)
        defense_stage=self.rules().effective_stage(target_stages.get(defense_name,0),critical=critical,offensive=False)
        attack=self.stage_stat(self.stat(self.player,attack_name) if player else self.wild_stat(attack_name),attack_stage)
        if move.category=="physical" and (self.player_status if player else self.wild_status)=="burn":attack=self.rules().burned_attack(attack)
        defense=self.stage_stat(self.wild_stat(defense_name) if player else self.stat(self.player,defense_name),defense_stage)
        weather=self.effects.get("weather",{}).get("kind")
        if weather=="sand" and move.category=="special" and "rock" in self.effect_types(not player):defense=defense*3//2
        types=self.effect_types(not player)
        if move.name=="Struggle":types=()
        if self.effect_side(not player).get("foresight") and move.type in {"normal","fighting"}:types=tuple(kind for kind in types if kind!="ghost")
        hits=[move]
        if move.name=="Triple Kick":hits=[replace(move,power=power,min_hits=1,max_hits=1) for power in (10,20,30)]
        elif move.name=="Beat Up":
            allies=[owned for owned in self.party if self.party_hp.get(owned.instance_id,0)>0 and not self.party_status.get(owned.instance_id)] if player else [raw for raw in self.opponent_party if raw.get("hp",0)>0 and not raw.get("status")]
            powers=[SPECIES[owned.species_id if player else int(owned["species_id"])].attack//10+5 for owned in allies] or [SPECIES[self.wild_species_id].attack//10+5]
            hits=[replace(move,power=power,min_hits=1,max_hits=1) for power in powers[:6]]
        total=0
        for index,hit in enumerate(hits):
            if self.effect_hp(not player)<=0 or self.effect_hp(player)<=0:break
            if index and move.name=="Triple Kick" and rng.randrange(100)>=move.accuracy:break
            amount=self._damage(attack,target_id,self.player.level if player else self.wild_level,hit,rng,critical,self.effect_hp(not player),() if move.name=="Struggle" else self.effect_types(player),defense,defender_types=types)
            if weather in {"sun","rain"} and move.type in {"fire","water"}:
                boosted=(weather=="sun")== (move.type=="fire");amount=amount*3//2 if boosted else amount//2
                if amount==0 and effectiveness(move.type,types)>0:amount=1
            if player and self.player.held_item=="metal_coat" and move.type=="steel":amount=amount*6//5
            if move.name=="False Swipe":amount=min(amount,max(0,self.effect_hp(not player)-1))
            total+=self.effect_deal(not player,amount,move=move)
        if move.name=="Rollout" and not total:self.effect_side(player).pop("rollout",None)
        if move.name=="Struggle":self.effect_deal(player,max(1,self.effect_max_hp(player)//4),direct=False)
        elif move.drain>0:self.effect_set_hp(player,self.effect_hp(player)+max(1,total*move.drain//100))
        elif move.drain<0:self.effect_deal(player,max(1,total*(-move.drain)//100),direct=False)
        if move.name=="Sacred Fire" and (self.player_status if player else self.wild_status)=="freeze":
            if player:self.player_status=""
            else:self.wild_status=""
        if move.name=="Rapid Spin" and total:
            self.effects.pop("spikes_player" if player else "spikes_wild",None)
        applied="";changes=[]
        if total and move.status and rng.randrange(100)<move.status_chance:applied=self._set_status(move.status,not player,rng)
        if total and player and self.player.held_item=="kings_rock" and move.status!="flinch" and rng.randrange(100)<10:self._set_status("flinch",False,rng)
        if total and move.stat_changes and rng.randrange(100)<move.stat_chance:changes=self._apply_stat_changes(move,player)
        if move.name=="Struggle":return f"{user} used Struggle and dealt {total} damage, hurting itself in recoil."
        if types!=SPECIES[target_id].types:
            matchup=effectiveness(move.type,types)
            lines=[f"{user} used {move.name} and dealt {total} damage."]
            if critical and total:lines.append("A critical hit!")
            if matchup==0:lines.append(f"It doesn't affect {SPECIES[target_id].name}...")
            elif matchup>1:lines.append("It's super effective!")
            elif matchup<1:lines.append("It's not very effective...")
            if applied:lines.append(self.status_line(SPECIES[target_id].name,applied))
            lines.extend(f"{change}." for change in changes)
            return " ".join(lines)
        return self.attack_line(user,target_id,move,total,critical,applied,changes,ruleset=self.ruleset)

    def effect_end_turn(self):
        lines=[]
        for hit in list(self.effects.get("future_sight",[])):
            if self.turn>=hit["due"]:
                self.effects["future_sight"].remove(hit);player=bool(hit["target"])
                target_id=self.player.species_id if player else self.wild_species_id
                defense=self.stat(self.player,"special_defense") if player else self.wild_stat("special_defense")
                amount=self._damage(hit["attack"],target_id,hit["level"],MOVES["future_sight"],self.rng(),target_hp=self.effect_hp(player),attacker_types=hit["types"],defense=defense,defender_types=self.effect_types(player))
                dealt=self.effect_deal(player,amount,move=MOVES["future_sight"]);lines.append(f"Future Sight struck {self.effect_name(player)} for {dealt} damage.")
        weather=self.effects.get("weather",{})
        for player in (True,False):
            side=self.effect_side(player)
            if self.effect_hp(player)>0 and weather.get("kind")=="sand" and not set(self.effect_types(player))&{"rock","ground","steel"}:
                self.effect_deal(player,max(1,self.effect_max_hp(player)//16),direct=False);lines.append(f"{self.effect_name(player)} was buffeted by the sandstorm.")
            if self.effect_hp(player)>0 and side.get("curse"):
                self.effect_deal(player,max(1,self.effect_max_hp(player)//4),direct=False);lines.append(f"{self.effect_name(player)} was hurt by the curse.")
            if "perish" in side:
                side["perish"]-=1;lines.append(f"{self.effect_name(player)}'s perish count fell to {side['perish']}.")
                if side["perish"]<=0:self.effect_set_hp(player,0);side.pop("perish",None)
            if self.turn>=side.get("lock_on_until",10**12):side.pop("lock_on",None);side.pop("lock_on_until",None)
            for key in ("encore_turns","safeguard"):
                if key in side:
                    side[key]-=1
                    if side[key]<=0:
                        side.pop(key,None)
                        if key=="encore_turns":side.pop("encore",None)
        if weather:
            weather["turns"]-=1
            if weather["turns"]<=0:self.effects.pop("weather",None);lines.append("The weather returned to normal.")
        return lines

    def effect_baton_pass(self,player):
        if player:
            eligible=[owned for owned in self.party if owned.instance_id!=self.player.instance_id and self.party_hp.get(owned.instance_id,0)>0]
            if not eligible:return f"{self.effect_name(True)} used Baton Pass, but no teammate can switch in."
            self.effects["pending_switch"]={"baton":True}
            return f"{self.effect_name(True)} used Baton Pass. Choose a teammate."
        eligible=[index for index,owned in enumerate(self.opponent_party) if index!=self.opponent_index and owned.get("hp",0)>0]
        if not eligible:return f"{self.effect_name(False)} used Baton Pass, but no teammate can switch in."
        self._save_current_opponent();self.opponent_party[self.opponent_index]["confusion_turns"]=0;self._load_opponent(eligible[0],baton=True)
        return f"Baton Pass sent out {self.effect_name(False)}."

    def effect_choose_wild(self):
        keys=self.effect_moves(False)
        for key in keys:self.wild_pp.setdefault(key,MOVES[key].pp)
        forced=self.effect_forced_move(False)
        available=[key for key in keys if self.wild_pp.get(key,0)>0]
        key=forced or (available[self.rng().randrange(len(available))] if available else "struggle")
        if key!="struggle" and not ((key=="bide" and self.effect_side(False).get("bide")) or (key=="rollout" and self.effect_side(False).get("rollout"))):
            self.wild_pp[key]=max(0,self.wild_pp.get(key,MOVES[key].pp)-1)
        return key

    def effect_summary(self):
        lines=[];weather=self.effects.get("weather",{})
        if weather:lines.append(f"{weather['kind'].title()}: {weather['turns']} turns left")
        for player in (True,False):
            side=self.effects.get("player" if player else "wild",{});name=self.effect_name(player)
            if side.get("trapped"):lines.append(f"{name}: trapped")
            if "perish" in side:lines.append(f"{name}: perish count {side['perish']}")
            if side.get("encore") and self.effect_forced_move(player)==side["encore"]:lines.append(f"{name}: Encore — {MOVES[side['encore']].name}")
            if side.get("safeguard"):lines.append(f"{'Your' if player else 'Opponent'} team: Safeguard ({side['safeguard']})")
            spikes=self.effects.get("spikes_player" if player else "spikes_wild",0)
            if spikes:lines.append(f"{'Your' if player else 'Opponent'} side: {spikes} Spikes layers")
        if self.effects.get("future_sight"):lines.append("A Future Sight attack is pending")
        return "\n".join(lines)
