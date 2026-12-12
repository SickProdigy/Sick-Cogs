"""Modern singles behavior for the original Kanto special moves."""
from dataclasses import replace
from .data import MOVES,SPECIES

CHARGING={"dig":"underground","skull_bash":"charging","sky_attack":"charging","solar_beam":"charging","fly":"airborne","bounce":"airborne","dive":"underwater","razor_wind":"charging"}
BINDING={"Bind","Clamp","Fire Spin","Wrap","Whirlpool","Sand Tomb"}
RAMPAGE={"Thrash","Petal Dance","Outrage"}


class KantoEffects:
    def effect_species_id(self,player):
        original=self.player.species_id if player else self.wild_species_id
        return int(self.effects.get("player" if player else "wild",{}).get("transform",{}).get("species_id",original))

    def effect_stat(self,player,name):
        copied=self.effects.get("player" if player else "wild",{}).get("transform",{}).get("stats",{})
        if name!="hp" and name in copied:return int(copied[name])
        return self.stat(self.player,name) if player else self.wild_stat(name)

    def kanto_forced(self,player):
        side=self.effects.get("player" if player else "wild",{})
        for key in ("charge","rampage"):
            if side.get(key):return side[key]["key"]
        if side.get("recharge"):return side.get("last_move")
        return None

    def kanto_gate(self,move,player,rng):
        side=self.effect_side(player);target=self.effect_side(not player);name=self.effect_name(player)
        key=next((key for key,value in MOVES.items() if value.name==move.name),"")
        if side.pop("recharge",None):return f"{name} must recharge."
        if side.get("disabled")==key:return f"{name}'s {move.name} is disabled."
        if move.name!="Rage":side.pop("rage",None)
        if move.name=="Sketch" and side.get("transform"):return f"{name} cannot Sketch while transformed."
        if move.name=="Dream Eater" and ((self.wild_status if player else self.player_status)!="sleep" or target.get("substitute",0)>0):return f"{name} used Dream Eater, but the target is not available for it."
        if key in CHARGING:
            if side.get("charge",{}).get("key")==key:side.pop("charge",None)
            elif not (key=="solar_beam" and self.active_weather()=="sun"):
                side["charge"]={"key":key,"kind":CHARGING[key]}
                if key=="skull_bash":
                    stages=self.player_stages if player else self.wild_stages;stages["defense"]=min(6,int(stages.get("defense",0))+1)
                return f"{name} used {move.name} and {'dug underground' if key=='dig' else 'began charging'}!"
        return None

    def kanto_failure(self,move,player):
        self.effect_side(player).pop("fury_cutter",None)
        if move.name=="Spit Up":self.gba_release_stockpile(player)
        if move.name in {"Jump Kick","High Jump Kick"}:
            amount=self.effect_deal(player,max(1,self.effect_max_hp(player)//2),direct=False,reason="crash")
            return f" {self.effect_name(player)} crashed for {amount} damage."
        if move.name in {"Explosion","Self Destruct","Self-Destruct"}:self.effect_set_hp(player,0)
        self.effect_side(player).pop("rampage",None)
        return ""

    def kanto_special(self,move,player,rng):
        name=move.name;side=self.effect_side(player);target=self.effect_side(not player)
        stages=self.player_stages if player else self.wild_stages
        def done(text):return f"{self.effect_name(player)} used {name}; {text}."
        if name in {"Roar","Whirlwind"}:
            if self.ability(not player,attacking=player)=="suction_cups" or target.get("ingrain"):return done("the target stayed rooted in place")
            if self.battle_kind=="wild":
                if (self.player.level if player else self.wild_level)<(self.wild_level if player else self.player.level):return done("but the target is too high-level")
                self.state="ran";self.escape_reason=f"move:{name}";self.result=done("ended the wild encounter");return self.result
            if player:
                choices=[index for index,raw in enumerate(self.opponent_party) if index!=self.opponent_index and raw.get("hp",0)>0]
                if not choices:return done("but no replacement is available")
                self._save_current_opponent();self._load_opponent(choices[rng.randrange(len(choices))])
            else:
                choices=[owned for owned in self.party if owned.instance_id!=self.player.instance_id and self.party_hp.get(owned.instance_id,0)>0]
                if not choices:return done("but no replacement is available")
                self.party_hp[self.player.instance_id]=self.player_hp
                self.party_status[self.player.instance_id]="" if self.ability(True)=="natural_cure" else self.player_status
                self.party_status_turns[self.player.instance_id]=0 if self.ability(True)=="natural_cure" else self.player_status_turns
                self.effect_clear(True);self.player_confusion_turns=0;self.player=choices[rng.randrange(len(choices))]
                if self.player.instance_id not in self.participants:self.participants.append(self.player.instance_id)
                self.player_hp=self.party_hp[self.player.instance_id];self.player_status=self.party_status.get(self.player.instance_id,"");self.player_status_turns=self.party_status_turns.get(self.player.instance_id,0)
                self.effect_entry(True);self.ability_enter(True)
            return done(f"forced out {self.effect_name(not player)}")
        if name in {"Reflect","Light Screen","Mist"}:
            key={"Reflect":"reflect","Light Screen":"light_screen","Mist":"mist"}[name]
            if side.get(key):return done("but the team is already protected")
            side[key]=5;return done("protected the team for five turns")
        if name=="Focus Energy":side["focus_energy"]=True;return done("is getting pumped")
        if name=="Substitute":
            cost=max(1,self.effect_max_hp(player)//4)
            if side.get("substitute") or self.effect_hp(player)<=cost:return done("but it failed")
            self.effect_deal(player,cost,direct=False);side["substitute"]=cost
            return done("created a substitute")
        if name=="Leech Seed":
            if "grass" in self.effect_types(not player) or target.get("seeded"):return done("but it failed")
            target["seeded"]=True;return done("planted a seed on the target")
        if name=="Disable":
            key=target.get("last_move")
            if key not in self.effect_moves(not player) or self.effect_pp(not player).get(key,MOVES.get(key,move).pp)<=0:return done("but it failed")
            target["disabled"]=key;target["disable_turns"]=5 if getattr(self,"wild_acted" if player else "player_acted",False) else 4
            return done(f"disabled {MOVES[key].name}")
        if name=="Counter":
            hit=side.get("damage_received",{})
            if hit.get("turn")!=self.turn or hit.get("category")!="physical":return done("but no physical attack can be countered")
            if self.rules().effectiveness(move.type,self.effect_types(not player))==0:return done("the target is immune")
            dealt=self.effect_deal(not player,int(hit["amount"])*2,move=move);return done(f"countered for {dealt} damage")
        if name=="Conversion":
            keys=self.effect_moves(player)
            if not keys:return done("but it failed")
            kind=MOVES[keys[0]].type
            if kind in self.effect_types(player):return done("but it failed")
            side["types"]=[kind];return done(f"became {kind} type")
        if name=="Transform":
            if side.get("transform") or target.get("transform") or target.get("substitute") or target.get("charge",{}).get("kind") in {"underground","airborne","underwater"}:return done("but it failed")
            keys=self.effect_moves(not player)[:4]
            side["transform"]={"species_id":self.effect_species_id(not player),"stats":{key:self.effect_stat(not player,key) for key in ("attack","defense","speed","special_attack","special_defense")},"moves":list(keys),"pp":{key:5 for key in keys},"ability":self.kanto_ability(not player)}
            side["types"]=list(self.effect_types(not player))
            stages.clear();stages.update(self.wild_stages if player else self.player_stages)
            self.ability_enter(player)
            return done(f"transformed into {SPECIES[side['transform']['species_id']].name}")
        if name in {"Metronome","Mirror Move"}:
            banned={"metronome","mirror_move","mimic","sketch","struggle"}
            if name=="Mirror Move":key=side.get("last_received_move")
            else:
                available=[key for key in sorted(MOVES) if key not in banned and "metronome" in MOVES[key].flags];key=available[rng.randrange(len(available))]
            if key not in MOVES or key in banned:return done("but it failed")
            history={key:side.get(key) for key in ("last_move","last_name","last_type")};self.effects["called_action"]="player" if player else "wild"
            try:line=self._effect_attack(MOVES[key],player)
            finally:
                self.effects.pop("called_action",None)
                for field,value in history.items():
                    if value is None:side.pop(field,None)
                    else:side[field]=value
            return done(f"called {MOVES[key].name}")+" "+line
        return None

    def kanto_ability(self,player):
        side=self.effects.get("player" if player else "wild",{})
        copied=side.get("transform",{})
        if "ability" in copied:return str(copied["ability"])
        if "ability_override" in side:return str(side["ability_override"])
        if player:return self.player.ability
        if self.opponent_party:return str(self.opponent_party[self.opponent_index].get("ability") or "")
        return str(side.get("ability") or self.wild_native().get("ability") or "")

    def kanto_damage_done(self,move,player,total,rng):
        side=self.effect_side(player);target=self.effect_side(not player)
        if move.name in {"Explosion","Self Destruct","Self-Destruct"}:self.effect_set_hp(player,0)
        if total and move.name=="Hyper Beam":side["recharge"]=True
        if total and move.name=="Rage":side["rage"]=True
        if total and move.name in BINDING and not target.get("last_hit_substitute") and self.effect_hp(not player)>0:
            target["binding"]={"turns":4+rng.randrange(2),"source":self.effect_identity(player)}
        if total and move.name in RAMPAGE:
            chain=side.setdefault("rampage",{"key":next(key for key,value in MOVES.items() if value.name==move.name),"turns":2+rng.randrange(2)})
            chain["turns"]-=1
            if chain["turns"]<=0:
                side.pop("rampage",None)
                if self.ability(player)!="own_tempo":setattr(self,"player_confusion_turns" if player else "wild_confusion_turns",self.rules().status_duration("confusion",rng))
        if total and move.name=="Pay Day":self.effects["pay_day"]=int(self.effects.get("pay_day",0))+5*(self.player.level if player else self.wild_level)*(2 if any(owned.held_item=="amulet_coin" and owned.instance_id in self.participants for owned in self.party) else 1)
        if total and move.name=="Tri Attack" and not target.get("last_hit_substitute") and self.ability(not player,attacking=player)!="shield_dust" and rng.randrange(100)<self.ability_secondary(player,20):self._set_status(("burn","freeze","paralysis")[rng.randrange(3)],not player,rng)

    def kanto_end_turn(self):
        lines=[]
        for player in (True,False):
            side=self.effect_side(player)
            if self.effect_hp(player)>0 and side.get("seeded"):
                amount=self.effect_deal(player,max(1,self.effect_max_hp(player)//8),direct=False,reason="seed")
                if self.effect_hp(not player)>0:
                    if self.ability(player)=="liquid_ooze":self.effect_deal(not player,amount,direct=False,reason="liquid_ooze")
                    else:self.effect_set_hp(not player,self.effect_hp(not player)+amount)
                lines.append(f"Leech Seed drained {self.effect_name(player)}.")
            if self.effect_hp(player)>0 and side.get("binding"):
                self.effect_deal(player,max(1,self.effect_max_hp(player)//8),direct=False,reason="binding");side["binding"]["turns"]-=1
                lines.append(f"{self.effect_name(player)} was hurt by binding.")
                if side["binding"]["turns"]<=0:side.pop("binding",None)
            for key in ("reflect","light_screen","mist","disable_turns"):
                if key in side:
                    side[key]-=1
                    if side[key]<=0:
                        side.pop(key,None)
                        if key=="disable_turns":side.pop("disabled",None)
        return lines
