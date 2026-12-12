"""Serializable singles-battle effects used by the standard ruleset.

All counters, copied moves, and field decisions live in Battle.effects. Rendering
and Discord retries never run these transitions.
"""
from dataclasses import replace

from .data import MOVES, SPECIES, effectiveness, moves_for_level
from .kanto_effects import KantoEffects
from .abilities import AbilityEffects
from .battle_items import HeldItemEffects
from .gba_effects import GbaEffects


class BattleEffects(KantoEffects,AbilityEffects,HeldItemEffects,GbaEffects):
    def effect_side(self,player):
        return self.effects.setdefault("player" if player else "wild",{})

    def effect_hp(self,player):return self.player_hp if player else self.wild_hp
    def effect_max_hp(self,player):return self.max_hp(self.player) if player else self.wild_max_hp
    def effect_name(self,player):
        original=self.player.species_id if player else self.wild_species_id;active=self.effect_species_id(player)
        return SPECIES[original].name+(f" ({SPECIES[active].name})" if active!=original else "")
    def effect_identity(self,player):return self.player.instance_id if player else f"opponent:{self.opponent_index}"
    def effect_types(self,player):return tuple(self.effect_side(player).get("types") or SPECIES[self.player.species_id if player else self.wild_species_id].types)
    def effect_set_hp(self,player,value):
        value=max(0,min(self.effect_max_hp(player),int(value)))
        if player:self.player_hp=value;self.party_hp[self.player.instance_id]=value
        else:self.wild_hp=value

    def effect_moves(self,player):
        state=self.effects.get("player" if player else "wild",{})
        keys=tuple(state.get("transform",{}).get("moves") or (self.player.moves if player else state.get("moves") or self.wild_native()["moves"]))
        forced=self.kanto_forced(player) or ("bide" if state.get("bide") else state.get("rollout_key","rollout") if state.get("rollout") else None)
        if forced:return keys if forced in keys else (forced,)
        locked=state.get("choice_move") if self.held(player)=="choice_band" else None
        if locked in keys and (self.effect_pp(player).get(locked,MOVES[locked].pp)<=0 or state.get("disabled")==locked):return ("struggle",)
        if state.get("encore") and state.get("encore")==state.get("disabled"):return ("struggle",)
        pp=self.effect_pp(player)
        return keys if any(pp.get(key,MOVES[key].pp)>0 and state.get("disabled")!=key and not self.gba_move_blocked(player,key) for key in keys) else ("struggle",)

    def effect_pp(self,player):
        copied=self.effects.get("player" if player else "wild",{}).get("transform")
        if copied:return copied["pp"]
        return self.player.move_pp if player else self.wild_pp

    def effect_free_continuation(self,player,key):
        state=self.effects.get("player" if player else "wild",{})
        return bool((key=="bide" and state.get("bide")) or (key in {"rollout","ice_ball"} and state.get("rollout")) or self.kanto_forced(player)==key)

    def effect_forced_move(self,player):
        state=self.effects.get("player" if player else "wild",{})
        forced=self.kanto_forced(player)
        if forced:return forced
        if state.get("bide"):return "bide"
        if state.get("rollout"):return state.get("rollout_key","rollout")
        locked=self.item_locked_move(player)
        if locked:return locked if self.effect_pp(player).get(locked,MOVES[locked].pp)>0 and state.get("disabled")!=locked else "struggle"
        key=state.get("encore")
        if key and key==state.get("disabled"):return "struggle"
        if key and key in self.effect_moves(player) and self.effect_pp(player).get(key,MOVES[key].pp)>0:return key
        return None

    def effect_begin_turn(self):
        self.ability_enter(True);self.ability_enter(False)
        for player in (True,False):self.effects.setdefault("item_messages",[]).extend(self.item_check(player))
        self.effects.pop("selected",None);self.effects.pop("prepaid",None)
        for player in (True,False):
            state=self.effect_side(player)
            for key in ("protect","endure","damage_received","magic_coat","snatch") :state.pop(key,None)

    def effect_deal(self,target,amount,*,move=None,direct=True,reason=""):
        state=self.effect_side(target);before=self.effect_hp(target)
        amount=max(0,int(amount))
        if not amount or (not direct and reason and self.ability_indirect_immune(target,reason)):return 0
        if direct and move and state.get("substitute",0)>0 and "sound" not in move.flags and "bypasssub" not in move.flags:
            absorbed=min(amount,int(state["substitute"]));state["substitute"]-=absorbed;state["last_hit_substitute"]=True
            if state["substitute"]<=0:state.pop("substitute",None)
            return absorbed
        state["last_hit_substitute"]=False
        if direct and before==self.effect_max_hp(target) and amount>=before and self.ability(target,attacking=not target)=="sturdy":amount=max(0,before-1)
        if direct:amount=self.item_survive(target,amount)
        if direct and state.get("endure") and before>0:amount=min(amount,max(0,before-1))
        self.effect_set_hp(target,before-amount);actual=before-self.effect_hp(target)
        if direct and actual:
            if self.effect_hp(target)==0 and self.ability(not target)=="moxie":self.ability_stage(not target,"attack",1,opposing=False)
            if self.effect_hp(target)==0 and state.get("grudge"):
                key=self.effect_side(not target).get("last_move")
                if key in MOVES:self.effect_pp(not target)[key]=0
            previous=state.get("damage_received",{})
            category=move.category if move else "physical"
            accumulated=previous.get("amount",0) if previous.get("turn")==self.turn and previous.get("category")==category else 0
            state["damage_received"]={"amount":actual+accumulated,"category":category,"turn":self.turn}
            if move:
                state["last_received_type"]=move.type
                state["last_received_move"]=next((key for key,value in MOVES.items() if value.name==move.name),"")
            reactive=self.ability(target,attacking=not target)
            if move and (reactive=="cursed_body" or (reactive=="anger_point" and self.effects.get("hit_critical")) or ("contact" in move.flags and reactive in {"static","poison_point","flame_body","effect_spore","cute_charm"})):
                self.ability_contact(move,not target,self.rng(),bool(self.effects.get("hit_critical")))
            if state.get("rage"):
                stages=self.player_stages if target else self.wild_stages;stages["attack"]=min(6,int(stages.get("attack",0))+1)
            if state.get("bide"):state["bide"]["damage"]+=actual
            if self.effect_hp(target)==0 and state.get("destiny_bond"):
                self.effect_set_hp(not target,0)
        if actual:self.effects.setdefault("item_messages",[]).extend(self.item_check(target))
        return actual

    def effect_clear(self,player,*,baton=False):
        state=self.effect_side(player)
        if player:
            saved=self.effects.get("mimic",{}).pop(self.player.instance_id,None)
            if saved:
                copied=saved.get("copied")
                self.player.moves=tuple("mimic" if key==copied else key for key in self.player.moves)
                self.player.move_pp.pop(copied,None);self.player.move_pp["mimic"]=saved["pp"].get("mimic",MOVES["mimic"].pp)
        carry={key:state[key] for key in (("perish","curse","safeguard","reflect","light_screen","mist","substitute","seeded","focus_energy","ingrain","stockpile","lansat") if baton else ("safeguard","reflect","light_screen","mist")) if key in state}
        self.effects["player" if player else "wild"]=carry
        # Mean Look and Spider Web end when the trapping Pokemon leaves.
        self.effect_side(not player).pop("trapped",None);self.effect_side(not player).pop("binding",None);self.effect_side(not player).pop("attracted_by",None)
        if not baton:
            (self.player_stages if player else self.wild_stages).clear()

    def effect_entry(self,player):
        self.effect_side(player)["active_turns"]=-1
        layers=int(self.effects.get("spikes_player" if player else "spikes_wild",0))
        if layers and "flying" not in self.effect_types(player) and self.ability(player) not in {"levitate","magic_guard"}:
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
        special=self.gba_special(move,player,rng)
        if special is not None:return special
        special=self.kanto_special(move,player,rng)
        if special is not None:return special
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
        if name=="Teleport":
            if state.get("ingrain") or ((state.get("trapped") or state.get("binding") or self.ability_trapped(player)) and "ghost" not in self.effect_types(player)):return done("but the user is trapped and cannot escape")
            if self.battle_kind!="wild":return self.effect_baton_pass(player,baton=False,name="Teleport")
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
            for target_player in (player,not player):
                side=self.effect_side(target_player)
                if self.ability(target_player,attacking=player)!="soundproof" and "perish" not in side:side["perish"]=4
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
                paid=int(self.effects.get("prepaid",{}).get(side,0)) if pending else 0
                remaining=max(0,int(pp.get(key,MOVES[key].pp))+paid-4)
                pp[key]=max(0,remaining-paid)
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
            if player and state.get("transform"):
                moves[moves.index(own_key)]=key;state["transform"]["moves"]=moves;state["transform"]["pp"].pop(own_key,None);state["transform"]["pp"][key]=5
            elif player:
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
            attack=self.stage_stat(self.effect_stat(player,"special_attack"),stages.get("special_attack",0))
            self.effects["future_sight"].append({"target":not player,"due":self.turn+3,"attack":attack,"level":self.player.level if player else self.wild_level,"types":list(self.effect_types(player))})
            return done("foresaw an attack")
        if name in {"Morning Sun","Synthesis","Moonlight"}:
            weather=self.active_weather()
            maximum=self.effect_max_hp(player);amount=maximum*2//3 if weather=="sun" else maximum//4 if weather else maximum//2
            before=self.effect_hp(player);self.effect_set_hp(player,before+max(1,amount))
            return done(f"restored {self.effect_hp(player)-before} HP")
        return None

    def _effect_attack(self,move,player):
        state=self.effect_side(player);target=self.effect_side(not player);rng=self.rng()
        side="player" if player else "wild";selected=self.effects.get("selected",{}).get(side)
        forced=state.get("encore")
        if not self.effects.get("called_action") and selected and forced in MOVES and forced!=selected and forced in self.effect_moves(player) and self.effect_pp(player).get(forced,MOVES[forced].pp)>0:
            pp=self.effect_pp(player)
            if self.effects.get("prepaid",{}).get(side):pp[selected]=min(MOVES[selected].pp,int(pp.get(selected,0))+int(self.effects["prepaid"][side]))
            self.effects["prepaid"][side]=self.ability_consume_pp(player,forced);move=MOVES[forced];self.effects["selected"][side]=forced
        if state.pop("force_struggle",False):move=MOVES["struggle"]
        setattr(self,"player_acted" if player else "wild_acted",True)
        state.pop("destiny_bond",None);state.pop("grudge",None)
        if move.name in {"Sacred Fire","Flame Wheel"} and (self.player_status if player else self.wild_status)=="freeze":
            if player:self.player_status=""
            else:self.wild_status=""
        allowed,message=(True,"") if self.effects.get("called_action")==side else self._can_act(player,rng,move)
        if not allowed:
            state.pop("rollout",None);state.pop("bide",None);state.pop("charge",None);state.pop("rampage",None);state.pop("recharge",None);return message
        gate=self.gba_gate(move,player)
        if gate is not None:return gate
        previous=state.get("last_name");state["last_name"]=move.name
        key=next((key for key,value in MOVES.items() if value.name==move.name),None)
        if key:
            state["last_move"]=key
            if self.held(player)=="choice_band" and key!="struggle":state.setdefault("choice_move",key)
        move=self.gba_resolve(self._resolved_move(move,player),player);state["last_type"]=move.type
        if move.name not in {"Protect","Detect","Endure"}:state.pop("protection_streak",None)
        if move.name in {"Explosion","Self Destruct","Self-Destruct"} and any(self.ability(side)=="damp" for side in (True,False)):
            return "Damp prevented the explosion."
        gate=self.kanto_gate(move,player,rng)
        if gate is not None:return gate
        self_target=move.target in {"self","allySide","allies","allyTeam","all"} or move.healing or move.name in {"Protect","Detect","Endure","Rain Dance","Sunny Day","Sandstorm","Safeguard","Spikes","Perish Song","Heal Bell","Psych Up","Conversion 2","Baton Pass","Future Sight","Teleport","Reflect","Light Screen","Mist","Focus Energy","Substitute","Conversion","Metronome"} or (move.name=="Bide" and (not state.get("bide") or state["bide"]["turns"]>1)) or (move.name=="Curse" and "ghost" not in self.effect_types(player)) or (move.category=="status" and move.stat_changes and all(change>0 for stat,change in move.stat_changes))
        redirect=self.gba_redirect(move,player)
        if redirect is not None:return redirect
        if target.get("protect") and not self_target:
            state.pop("rollout",None);return f"{self.effect_name(not player)} protected itself from {move.name}."+self.kanto_failure(move,player)
        phase=target.get("charge",{}).get("kind")
        if phase=="underground" and move.name not in {"Earthquake","Magnitude","Fissure"} and state.get("lock_on")!=self.effect_identity(not player) and self.ability(player)!="no_guard" and self.ability(not player,attacking=player)!="no_guard":
            return f"{self.effect_name(player)} used {move.name}, but the target is underground."+self.kanto_failure(move,player)
        if phase=="underground" and move.name in {"Earthquake","Magnitude"}:move=replace(move,power=move.power*2)
        if phase=="airborne" and move.name not in {"Gust","Twister","Thunder","Sky Uppercut","Whirlwind"} and state.get("lock_on")!=self.effect_identity(not player) and self.ability(player)!="no_guard" and self.ability(not player,attacking=player)!="no_guard":return f"{self.effect_name(player)} used {move.name}, but the target is airborne."+self.kanto_failure(move,player)
        if phase=="underwater" and move.name not in {"Surf","Whirlpool"} and state.get("lock_on")!=self.effect_identity(not player) and self.ability(player)!="no_guard" and self.ability(not player,attacking=player)!="no_guard":return f"{self.effect_name(player)} used {move.name}, but the target is underwater."+self.kanto_failure(move,player)
        if phase=="airborne" and move.name in {"Gust","Twister"} or phase=="underwater" and move.name in {"Surf","Whirlpool"}:move=replace(move,power=move.power*2)
        aimed=not self_target and state.pop("lock_on",None)==self.effect_identity(not player)
        attack_stage=(self.player_stages if player else self.wild_stages).get("accuracy",0)
        evade_stage=0 if target.get("foresight") or self.ability(player) in {"keen_eye","illuminate"} else (self.wild_stages if player else self.player_stages).get("evasion",0)
        stage=max(-6,min(6,attack_stage-evade_stage));accuracy=move.accuracy*(3+stage)/3 if stage>=0 else move.accuracy*3/(3-stage)
        if move.effect=="ohko":
            difference=(self.player.level if player else self.wild_level)-(self.wild_level if player else self.player.level)
            if difference<0:return f"{self.effect_name(player)} used {move.name}, but the target is too high-level."
            accuracy=(20 if move.name=="Sheer Cold" and "ice" not in self.effect_types(player) else 30)+difference
        accuracy=self.item_accuracy(player,self.ability_accuracy(player,move,accuracy))
        if not self_target and not aimed and not move.always_hit and move.name not in {"Feint Attack","Swift","Foresight","Lock-On","Bide"} and rng.randrange(100)>=accuracy:
            state.pop("rollout",None);return f"{self.effect_name(player)} used {move.name}, but it missed."+self.kanto_failure(move,player)
        if not self_target:
            if "powder" in move.flags and "grass" in self.effect_types(not player):return f"The Grass-type target is immune to {move.name}."
            blocked=self.ability_block_move(move,player)
            if blocked:return blocked+self.kanto_failure(move,player)
        if not self_target and move.category=="status" and target.get("substitute",0)>0 and move.name!="Curse" and "sound" not in move.flags and "bypasssub" not in move.flags:
            return f"The substitute blocked {move.name}."
        if not self_target and key:target["last_received_move"]=key
        if aimed:move=replace(move,always_hit=True)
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
        if move.name in {"Rollout","Ice Ball"}:
            state["rollout_key"]="ice_ball" if move.name=="Ice Ball" else "rollout"
            chain=int(state.get("rollout",0));move=replace(move,power=30*(2**chain)*(2 if state.get("defense_curl") else 1));state["rollout"]=chain+1
            if state["rollout"]>=5:state.pop("rollout",None)
        return self._effect_damage_attack(move,player,rng)

    def _effect_damage_attack(self,move,player,rng):
        user=self.effect_name(player);target_id=self.wild_species_id if player else self.player.species_id
        attack_name,defense_name=self.rules().damage_stats(move)
        own_stages=self.player_stages if player else self.wild_stages;target_stages=self.wild_stages if player else self.player_stages
        critical_move=replace(move,crit_rate=move.crit_rate+self.item_critical(player)+(2 if self.effect_side(player).get("focus_energy") else 0)+(1 if self.ability(player)=="super_luck" else 0))
        critical=rng.randrange(self.rules().critical_denominator(critical_move,self.combat_speed(player)))==0
        if self.ability(not player,attacking=player) in {"battle_armor","shell_armor"}:critical=False
        attack_stage=self.rules().effective_stage(0 if self.ability(not player,attacking=player)=="unaware" else own_stages.get(attack_name,0),critical=critical,offensive=True)
        defense_stage=self.rules().effective_stage(0 if self.ability(player)=="unaware" else target_stages.get(defense_name,0),critical=critical,offensive=False)
        attack=self.stage_stat(self.ability_stat(player,attack_name,self.effect_stat(player,attack_name)),attack_stage)
        if move.category=="physical" and (self.player_status if player else self.wild_status)=="burn" and self.ability(player)!="guts" and move.name!="Facade":attack=self.rules().burned_attack(attack)
        defense=self.stage_stat(self.ability_stat(not player,defense_name,self.effect_stat(not player,defense_name)),defense_stage)
        weather=self.active_weather()
        if weather=="sand" and move.category=="special" and "rock" in self.effect_types(not player):defense=defense*3//2
        types=self.effect_types(not player)
        if move.name=="Struggle":types=()
        if (self.effect_side(not player).get("foresight") or self.ability(player)=="scrappy") and move.type in {"normal","fighting"}:types=tuple(kind for kind in types if kind!="ghost")
        hits=[move]
        if move.max_hits>1:
            if move.min_hits==2 and move.max_hits==5:
                roll=rng.randrange(100);count=5 if self.ability(player)=="skill_link" else 2 if roll<35 else 3 if roll<70 else 4 if roll<85 else 5
            else:count=move.min_hits if move.min_hits==move.max_hits else move.min_hits+rng.randrange(move.max_hits-move.min_hits+1)
            hits=[replace(move,min_hits=1,max_hits=1) for _ in range(count)]
        if move.name=="Triple Kick":hits=[replace(move,power=power,min_hits=1,max_hits=1) for power in (10,20,30)]
        elif move.name=="Beat Up":
            allies=[owned for owned in self.party if self.party_hp.get(owned.instance_id,0)>0 and not self.party_status.get(owned.instance_id)] if player else [raw for raw in self.opponent_party if raw.get("hp",0)>0 and not raw.get("status")]
            powers=[SPECIES[owned.species_id if player else int(owned["species_id"])].attack//10+5 for owned in allies] or [SPECIES[self.wild_species_id].attack//10+5]
            hits=[replace(move,power=power,min_hits=1,max_hits=1) for power in powers[:6]]
        if move.name=="Solar Beam" and weather in {"rain","sand","hail","snow"}:
            hits=[replace(hit,power=max(1,hit.power//2)) for hit in hits]
        fixed=move.effect.startswith("fixed-") or move.effect in {"level","half","ohko"}
        total=0;applied="";changes=[];any_critical=False
        for index,hit in enumerate(hits):
            if self.effect_hp(not player)<=0 or self.effect_hp(player)<=0:break
            if index and move.name=="Triple Kick" and not move.always_hit and self.ability(player)!="skill_link":
                accuracy_stage=(self.player_stages if player else self.wild_stages).get("accuracy",0)-(0 if self.effect_side(not player).get("foresight") or self.ability(player) in {"keen_eye","illuminate"} else (self.wild_stages if player else self.player_stages).get("evasion",0))
                accuracy_stage=max(-6,min(6,accuracy_stage));hit_accuracy=move.accuracy*(3+accuracy_stage)/3 if accuracy_stage>=0 else move.accuracy*3/(3-accuracy_stage)
                if rng.randrange(100)>=self.item_accuracy(player,self.ability_accuracy(player,move,hit_accuracy)):break
            if index:
                critical=rng.randrange(self.rules().critical_denominator(critical_move,self.combat_speed(player)))==0 and self.ability(not player,attacking=player) not in {"battle_armor","shell_armor"}
                attack_stage=self.rules().effective_stage(0 if self.ability(not player,attacking=player)=="unaware" else own_stages.get(attack_name,0),critical=critical,offensive=True)
                defense_stage=self.rules().effective_stage(0 if self.ability(player)=="unaware" else target_stages.get(defense_name,0),critical=critical,offensive=False)
                attack=self.stage_stat(self.ability_stat(player,attack_name,self.effect_stat(player,attack_name)),attack_stage)
                if move.category=="physical" and (self.player_status if player else self.wild_status)=="burn" and self.ability(player)!="guts" and move.name!="Facade":attack=self.rules().burned_attack(attack)
                defense=self.stage_stat(self.ability_stat(not player,defense_name,self.effect_stat(not player,defense_name)),defense_stage)
                if weather=="sand" and move.category=="special" and "rock" in self.effect_types(not player):defense=defense*3//2
            any_critical=any_critical or critical
            amount=self._damage(attack,target_id,self.player.level if player else self.wild_level,hit,rng,critical,self.effect_hp(not player),() if move.name=="Struggle" else self.effect_types(player),defense,defender_types=types,target_level=self.wild_level if player else self.player.level)
            screen="reflect" if move.category=="physical" else "light_screen"
            if not fixed and not critical and self.effect_side(not player).get(screen):amount=max(1,amount//2) if amount else 0
            if not fixed and weather in {"sun","rain"} and move.type in {"fire","water"}:
                boosted=(weather=="sun")== (move.type=="fire");amount=amount*3//2 if boosted else amount//2
                if amount==0 and effectiveness(move.type,types)>0:amount=1
            if not fixed:amount=self.item_damage(player,move,amount)
            if move.name=="False Swipe":amount=min(amount,max(0,self.effect_hp(not player)-1))
            amount=self.ability_damage(player,move,amount,critical)
            self.effects["hit_critical"]=critical
            total+=self.effect_deal(not player,amount,move=move)
            self.effects.pop("hit_critical",None)
            body_hit=not self.effect_side(not player).get("last_hit_substitute")
            if amount and body_hit and self.ability(not player,attacking=player)!="shield_dust" and move.status and rng.randrange(100)<self.ability_secondary(player,move.status_chance):applied=self._set_status(move.status,not player,rng) or applied
            if amount and body_hit and (self.held(player)=="kings_rock" or self.ability(player)=="stench") and move.status!="flinch" and rng.randrange(100)<self.ability_secondary(player,10):self._set_status("flinch",not player,rng)
            if amount and move.stat_changes and (all(change>0 for stat,change in move.stat_changes) or (body_hit and self.ability(not player,attacking=player)!="shield_dust")) and rng.randrange(100)<self.ability_secondary(player,move.stat_chance):changes.extend(self._apply_stat_changes(move,player))

        if total and self.held(player)=="shell_bell":self.effect_set_hp(player,self.effect_hp(player)+max(1,total//8))
        self.gba_after_hit(move,player,total)
        self.kanto_damage_done(move,player,total,rng)
        if not total:self.kanto_failure(move,player)
        if move.name=="Rollout" and not total:self.effect_side(player).pop("rollout",None)
        if move.name=="Struggle":self.effect_deal(player,max(1,self.effect_max_hp(player)//4),direct=False)
        elif total and move.drain>0:
            if self.ability(not player,attacking=player)=="liquid_ooze":self.effect_deal(player,max(1,total*move.drain//100),direct=False,reason="liquid_ooze")
            else:self.effect_set_hp(player,self.effect_hp(player)+max(1,total*move.drain//100))
        elif total and move.drain<0 and self.ability(player)!="rock_head":self.effect_deal(player,max(1,total*(-move.drain)//100),direct=False,reason="recoil")
        if move.name=="Sacred Fire" and (self.player_status if player else self.wild_status)=="freeze":
            if player:self.player_status=""
            else:self.wild_status=""
        if move.name=="Rapid Spin" and total:
            self.effects.pop("spikes_player" if player else "spikes_wild",None);self.effect_side(player).pop("binding",None)
        critical=any_critical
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
        lines=self.kanto_end_turn()+self.gba_end_turn()+self.ability_end_turn()+self.item_end_turn()+self.effects.pop("item_messages",[])
        for hit in list(self.effects.get("future_sight",[])):
            if self.turn>=hit["due"]:
                self.effects["future_sight"].remove(hit);player=bool(hit["target"])
                target_id=self.player.species_id if player else self.wild_species_id
                defense=self.effect_stat(player,"special_defense")
                amount=self._damage(hit["attack"],target_id,hit["level"],MOVES["future_sight"],self.rng(),target_hp=self.effect_hp(player),attacker_types=hit["types"],defense=defense,defender_types=self.effect_types(player))
                dealt=self.effect_deal(player,amount,move=MOVES["future_sight"]);lines.append(f"Future Sight struck {self.effect_name(player)} for {dealt} damage.")
        weather=self.effects.get("weather",{})
        for player in (True,False):
            side=self.effect_side(player)
            if self.effect_hp(player)>0 and self.active_weather()=="sand" and not set(self.effect_types(player))&{"rock","ground","steel"}:
                self.effect_deal(player,max(1,self.effect_max_hp(player)//16),direct=False,reason="weather");lines.append(f"{self.effect_name(player)} was buffeted by the sandstorm.")
            if self.effect_hp(player)>0 and side.get("curse"):
                self.effect_deal(player,max(1,self.effect_max_hp(player)//4),direct=False,reason="curse");lines.append(f"{self.effect_name(player)} was hurt by the curse.")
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

    def effect_baton_pass(self,player,baton=True,name="Baton Pass"):
        if player:
            eligible=[owned for owned in self.party if owned.instance_id!=self.player.instance_id and self.party_hp.get(owned.instance_id,0)>0]
            if not eligible:return f"{self.effect_name(True)} used {name}, but no teammate can switch in."
            self.effects["pending_switch"]={"baton":baton}
            return f"{self.effect_name(True)} used {name}. Choose a teammate."
        eligible=[index for index,owned in enumerate(self.opponent_party) if index!=self.opponent_index and owned.get("hp",0)>0]
        if not eligible:return f"{self.effect_name(False)} used {name}, but no teammate can switch in."
        self._save_current_opponent();self.opponent_party[self.opponent_index]["confusion_turns"]=0;self._load_opponent(eligible[0],baton=baton)
        return f"{name} sent out {self.effect_name(False)}."

    def effect_choose_wild(self):
        keys=self.effect_moves(False);pp=self.effect_pp(False)
        for key in keys:pp.setdefault(key,MOVES[key].pp)
        forced=self.effect_forced_move(False)
        available=[key for key in keys if pp.get(key,0)>0 and self.effect_side(False).get("disabled")!=key and not self.gba_move_blocked(False,key)]
        key=forced or (available[self.rng().randrange(len(available))] if available else "struggle")
        self.effects.setdefault("prepaid",{})["wild"]=self.ability_consume_pp(False,key)
        return key

    def effect_summary(self):
        lines=[];weather=self.effects.get("weather",{})
        if weather:lines.append(f"{weather['kind'].title()}: {weather['turns']} turns left")
        for player in (True,False):
            side=self.effects.get("player" if player else "wild",{});name=self.effect_name(player)
            if side.get("binding"):lines.append(f"{name}: bound ({side['binding']['turns']})")
            if side.get("substitute"):lines.append(f"{name}: substitute ({side['substitute']} HP)")
            if side.get("seeded"):lines.append(f"{name}: Leech Seed")
            for key,label in (("reflect","Reflect"),("light_screen","Light Screen"),("mist","Mist")):
                if side.get(key):lines.append(f"{name}: {label} ({side[key]})")
            if side.get("trapped"):lines.append(f"{name}: trapped")
            if "perish" in side:lines.append(f"{name}: perish count {side['perish']}")
            if side.get("encore") and self.effect_forced_move(player)==side["encore"]:lines.append(f"{name}: Encore — {MOVES[side['encore']].name}")
            if side.get("safeguard"):lines.append(f"{'Your' if player else 'Opponent'} team: Safeguard ({side['safeguard']})")
            spikes=self.effects.get("spikes_player" if player else "spikes_wild",0)
            if spikes:lines.append(f"{'Your' if player else 'Opponent'} side: {spikes} Spikes layers")
        if self.effects.get("future_sight"):lines.append("A Future Sight attack is pending")
        return "\n".join(lines)
