import random
import uuid
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime, timezone
from typing import Optional

from .catching import BALLS,attempt_catch
from .catalog_versions import CATALOG_VERSIONS
from .data import EVOLUTIONS, MOVE_EVOLUTIONS, MOVES, NATURES, SPECIES, experience_to_next, moves_for_level, moves_for_catalog, generation_for
from .rulesets import resolve_ruleset
from .effects import BattleEffects
from .evolution import TIMED_HELD,friendship_gain,level_evolution
from .training import stat_value,grant_effort


class BattleError(ValueError):
    pass


@dataclass
class OwnedPokemon:
    instance_id: str
    species_id: int
    level: int = 5
    experience: int = 0
    shiny: bool = False
    nickname: Optional[str] = None
    caught_guild_id: Optional[int] = None
    nature: str = "Hardy"
    ability: str = ""
    moves: tuple = ()
    move_pp: dict = field(default_factory=dict)
    ivs: dict = field(default_factory=dict)
    evs: dict = field(default_factory=dict)
    gender: str = "unknown"
    origin: str = "wild"
    caught_at: Optional[str] = None
    current_hp: Optional[int] = None
    status: str = ""
    status_turns: int = 0
    pending_moves: list = field(default_factory=list)
    catalog_version: str = "bundled-gen1-rby-v1"
    friendship: int = 70
    held_item: str = ""
    pending_sources: dict = field(default_factory=dict)
    in_daycare: bool = False
    in_league: bool = False

    def __post_init__(self):
        self.friendship=max(0,min(255,int(self.friendship)))
        if not self.moves:
            self.moves = moves_for_level(self.species_id, self.level)
        if not self.move_pp:
            self.move_pp = {key: MOVES[key].pp for key in self.moves}
        for key in ("hp", "attack", "defense", "special_attack", "special_defense", "speed"):
            self.evs.setdefault(key, 0)
            self.ivs.setdefault(key, 0)

    @classmethod
    def create(
        cls,
        instance_id: str,
        species_id: int,
        level: int = 5,
        *,
        seed: Optional[int] = None,
        shiny: bool = False,
        guild_id: Optional[int] = None,
        catalog_version: str = None,
    ):
        from .data import generation_for
        if catalog_version is None:catalog_version=CATALOG_VERSIONS.for_generation(generation_for(species_id),bundled=species_id<=649).key
        rng = random.Random(seed)
        species=SPECIES[species_id]
        if species.gender_rate<0:
            gender="genderless"
        else:
            gender="female" if rng.randrange(8)<species.gender_rate else "male"
        return cls(
            instance_id,
            species_id,
            level,
            0,
            shiny,
            None,
            guild_id,
            rng.choice(NATURES),
            rng.choice(species.abilities) if species.abilities else "",
            moves_for_catalog(species_id, level,catalog_version),
            {key: MOVES[key].pp for key in moves_for_catalog(species_id, level,catalog_version)},
            {
                key: rng.randrange(32)
                for key in ("hp", "attack", "defense", "special_attack", "special_defense", "speed")
            },
            {key:0 for key in ("hp","attack","defense","special_attack","special_defense","speed")},
            gender,
            "wild" if guild_id is not None else "starter",
            datetime.now(timezone.utc).isoformat(),
            catalog_version=catalog_version,
        )

    def raw(self):
        result = asdict(self)
        result["moves"] = list(self.moves)
        return result

    @classmethod
    def from_raw(cls, raw):
        allowed = {item.name for item in fields(cls)}
        data = {key: value for key, value in dict(raw).items() if key in allowed}
        data["moves"] = tuple(data.get("moves") or moves_for_catalog(int(data["species_id"]), int(data.get("level",5)),data.get("catalog_version","bundled-gen1-rby-v1")))
        data.setdefault("move_pp", {key: MOVES[key].pp for key in data["moves"]})
        data.setdefault("ivs", {})
        data.setdefault("evs",{})
        data.setdefault("gender","unknown")
        data.setdefault("origin","wild" if data.get("caught_guild_id") is not None else "starter")
        data.setdefault("current_hp",None)
        data.setdefault("status","")
        data.setdefault("status_turns",0)
        data.setdefault("pending_moves",[])
        data.setdefault("catalog_version","bundled-gen1-rby-v1")
        CATALOG_VERSIONS.get(data["catalog_version"])
        return cls(**data)

    def evolve_on_level(self, target):
        source = self.species_id
        if source in TIMED_HELD and TIMED_HELD[source][0] == target:
            self.held_item = ""
        old_abilities = SPECIES[source].abilities
        new_abilities = SPECIES[target].abilities
        if new_abilities and self.ability not in new_abilities:
            slot = old_abilities.index(self.ability) if self.ability in old_abilities else 0
            self.ability = new_abilities[slot] if slot < len(new_abilities) else new_abilities[0]
        self.species_id = target
        if generation_for(target) > generation_for(source):
            self.catalog_version = CATALOG_VERSIONS.for_generation(generation_for(target), bundled=target<=649).key
        return source

    def gain_experience(self, amount: int, *, now=None, party_species=(), landmark=None):
        if int(amount)>0:self.friendship=min(255,self.friendship+(2 if self.held_item=="soothe_bell" else 1))
        self.experience += max(0, int(amount))
        levels = 0
        evolved_from = None
        learned = []
        while self.level < 100 and self.experience >= experience_to_next(self.species_id,self.level):
            self.experience -= experience_to_next(self.species_id,self.level)
            self.level += 1
            levels += 1
            self.friendship=min(255,self.friendship+friendship_gain(self.friendship)*(3 if self.held_item=="soothe_bell" else 2)//2)
            target=level_evolution(self,now,party_species=party_species,landmark=landmark)
            if target in SPECIES:
                evolved_from=self.evolve_on_level(target)
            for learned_level,move in SPECIES[self.species_id].learnset:
                if learned_level!=self.level or move in self.moves or move in self.pending_moves:continue
                if len(self.moves)<4:
                    self.moves=tuple((*self.moves,move));self.move_pp[move]=MOVES[move].pp;learned.append(move)
                else:self.pending_moves.append(move)
            if not target and self.species_id in MOVE_EVOLUTIONS:
                target = level_evolution(self, now)
                if target:
                    evolved_from = self.evolve_on_level(target)
        return levels, evolved_from, learned


def pokemon_max_hp(pokemon):return stat_value(pokemon,"hp")

@dataclass
class Battle(BattleEffects):
    encounter_id: int
    user_id: int
    guild_id: int
    channel_id: int
    message_id: int
    player: OwnedPokemon
    wild_species_id: int
    wild_level: int
    player_hp: int
    wild_hp: int
    turn: int = 1
    state: str = "active"
    escape_reason: str = ""
    result: Optional[str] = None
    seed: int = 0
    rolls: int = 0
    experience_award: int = 0
    wild_pp: dict = field(default_factory=dict)
    player_status: str = ""
    wild_status: str = ""
    last_action: str = ""
    party: list = field(default_factory=list)
    party_hp: dict = field(default_factory=dict)
    party_status: dict = field(default_factory=dict)
    party_status_turns: dict = field(default_factory=dict)
    action_history: list = field(default_factory=list)
    action_count: int = 0
    battle_kind: str = "wild"
    gym_key: str = ""
    wild_gender: str = "unknown"
    wild_shiny: bool = False
    player_stages: dict = field(default_factory=dict)
    wild_stages: dict = field(default_factory=dict)
    levels_gained: int = 0
    evolved_from: Optional[int] = None
    learned_moves: list = field(default_factory=list)
    pending_moves: list = field(default_factory=list)
    ruleset: str = "standard"
    mechanics_generation: int = 9
    content_generation: int = 1
    catalog_version: str = "bundled-gen1-rby-v1"
    participants: list = field(default_factory=list)
    experience_awards: dict = field(default_factory=dict)
    progression_events: list = field(default_factory=list)
    player_status_turns: int = 0
    trainer_name: str = "Trainer"
    wild_status_turns: int = 0
    player_confusion_turns: int = 0
    wild_confusion_turns: int = 0
    last_ball: str = ""
    catch_shakes: int = 0
    caught_count: int = 0
    opponent_party: list = field(default_factory=list)
    opponent_index: int = 0
    opponents_defeated: list = field(default_factory=list)
    victory_player_id: str = ""
    effects: dict = field(default_factory=dict)
    battle_style: str = "gba"
    collection_usage: str = ""  # Snapshot for catch cards and message retries.

    def __post_init__(self):
        if not self.party:
            self.party = [self.player]
        self.party_hp.setdefault(self.player.instance_id, self.player_hp)
        self.party_status.setdefault(self.player.instance_id, self.player_status)
        self.party_status_turns.setdefault(self.player.instance_id,self.player_status_turns or self.player.status_turns)
        if self.player.current_hp is not None:self.player_hp=max(0,min(self.max_hp(self.player),int(self.player.current_hp)))
        if self.player.status:self.player_status=self.player.status
        self.party_status[self.player.instance_id]=self.player_status
        self.party_status_turns[self.player.instance_id]=self.player_status_turns or self.player.status_turns
        if self.player_status=="sleep" and self.player_status_turns<=0:self.player_status_turns=1
        if self.wild_status=="sleep" and self.wild_status_turns<=0:self.wild_status_turns=1
        if self.player.instance_id not in self.participants:self.participants.append(self.player.instance_id)

    def rules(self):
        return resolve_ruleset(self.ruleset)

    def initialize_party(self, party):
        self.party = [pokemon for pokemon in party if not pokemon.in_daycare]
        if not self.party:raise BattleError("Withdraw a Pokemon from Day Care before battling.")
        self.party_hp = {
            pokemon.instance_id:max(0,min(self.max_hp(pokemon),int(pokemon.current_hp)))
            if pokemon.current_hp is not None else self.max_hp(pokemon)
            for pokemon in self.party
        }
        self.party_status = {pokemon.instance_id:pokemon.status for pokemon in self.party}
        self.party_status_turns = {pokemon.instance_id:pokemon.status_turns for pokemon in self.party}
        conscious=next((pokemon for pokemon in self.party if self.party_hp[pokemon.instance_id]>0),self.party[0])
        self.player = conscious
        self.participants=[conscious.instance_id]
        self.player_hp = self.party_hp[conscious.instance_id]
        self.player_status=self.party_status.get(conscious.instance_id,"")
        self.player_status_turns=self.party_status_turns.get(conscious.instance_id,0)

    @property
    def needs_switch(self):
        return bool(self.effects.get("pending_switch")) or self.player_hp <= 0 and any(
            self.party_hp.get(pokemon.instance_id, 0) > 0
            for pokemon in self.party
            if pokemon.instance_id != self.player.instance_id
        )

    def switch_to(self,index):
        if self.state!="active":raise BattleError("This encounter is over.")
        pending=self.effects.get("pending_switch");forced=self.needs_switch
        if not 0<=index<len(self.party):raise BattleError("That party slot is unavailable.")
        candidate=self.party[index]
        if candidate.instance_id==self.player.instance_id:raise BattleError("That Pokemon is already active.")
        if self.party_hp.get(candidate.instance_id,0)<=0:raise BattleError("That Pokemon has fainted.")
        if not forced and (self.effect_side(True).get("ingrain") or ((self.effect_side(True).get("trapped") or self.effect_side(True).get("binding") or self.ability_trapped(True)) and "ghost" not in self.effect_types(True))):raise BattleError("Your Pokemon is trapped and cannot switch.")
        response=None;pursuit=False
        if not forced and self.wild_hp>0:
            self.effect_begin_turn();response=self.effect_choose_wild()
            if response=="pursuit":
                pursuit=True;self.last_action=self._wild_attack(replace(MOVES[response],power=MOVES[response].power*2))
        pursuit_line=self.last_action if pursuit else ""
        self.party_hp[self.player.instance_id]=self.player_hp
        self.party_status[self.player.instance_id]=self.player_status
        self.party_status_turns[self.player.instance_id]=self.player_status_turns
        if self.ability(True)=="natural_cure":self.party_status[self.player.instance_id]="";self.party_status_turns[self.player.instance_id]=0
        self.effect_clear(True,baton=bool(pending and pending.get("baton")))
        if not pending:self.player_confusion_turns=0
        self.player=candidate
        if candidate.instance_id not in self.participants:self.participants.append(candidate.instance_id)
        self.player_hp=self.party_hp[candidate.instance_id];self.player_status=self.party_status.get(candidate.instance_id,"");self.player_status_turns=self.party_status_turns.get(candidate.instance_id,0)
        self.ability_enter(True)
        lines=[line for line in (pursuit_line,f"Go, {SPECIES[candidate.species_id].name}!",self.effect_entry(True)) if line]
        if pending:
            self.effects.pop("pending_switch",None);response=pending.get("response_key")
        if self.player_hp==0 and any(owned.instance_id!=self.player.instance_id and self.party_hp.get(owned.instance_id,0)>0 for owned in self.party) and (pending or response):
            self.effects["pending_switch"]={"baton":False,"response_key":None if pursuit else response}
            self.last_action=" ".join(lines)+" Choose another teammate.";self.result=self.last_action;self._record("switch:hazard-faint");return
        if response and not pursuit and self.player_hp>0 and self.wild_hp>0:lines.append(self._wild_attack(MOVES[response]))
        if response or pending or pursuit:
            self.turn+=1;lines.extend(self._end_turn_status())
        self.last_action=" ".join(lines);self.result=None;self._finish_if_needed()
        if self.result:self.result=f"{self.last_action} {self.result}"
        self._record("switch")

    def switch_next(self):
        if self.state != "active":
            raise BattleError("This encounter is over.")
        self.party_hp[self.player.instance_id] = self.player_hp
        self.party_status[self.player.instance_id] = self.player_status
        self.party_status_turns[self.player.instance_id] = self.player_status_turns
        if not self.party:
            raise BattleError("No party Pokemon are available.")
        start = next(
            (index for index,item in enumerate(self.party) if item.instance_id==self.player.instance_id),
            0,
        )
        for offset in range(1, len(self.party) + 1):
            candidate = self.party[(start + offset) % len(self.party)]
            if self.party_hp.get(candidate.instance_id, 0) > 0:
                self.switch_to((start + offset) % len(self.party))
                return
        raise BattleError("No conscious party Pokemon remain.")

    def victory_player(self):
        identity=self.victory_player_id or self.player.instance_id
        return next((pokemon for pokemon in self.party if pokemon.instance_id==identity),self.player)

    def rng(self):
        self.rolls += 1
        return random.Random(self.seed + self.rolls * 7919)

    @staticmethod
    def stage_stat(value, stage):
        stage=max(-6,min(6,int(stage)))
        return max(1,value*(2+stage)//2) if stage>=0 else max(1,value*2//(2-stage))

    @staticmethod
    def scaled_stat(species, level, name, iv=0):
        base=getattr(species,name)
        if not base and name=="special_attack":base=species.attack
        if not base and name=="special_defense":base=species.defense
        if name=="hp":return ((2*base+int(iv))*level)//100+level+10
        return ((2*base+int(iv))*level)//100+5

    @staticmethod
    def stat(pokemon: OwnedPokemon, name: str):
        return stat_value(pokemon,name)

    def wild_stat(self,name):
        return stat_value(OwnedPokemon.from_raw(self.wild_native()),name)

    def max_hp(self, pokemon):
        return pokemon_max_hp(pokemon)

    @property
    def wild_max_hp(self):
        return pokemon_max_hp(OwnedPokemon.from_raw(self.wild_native()))

    def wild_native(self):
        side=self.effect_side(False);key=f"{self.wild_species_id}:{self.wild_level}:{self.opponent_index}"
        if side.get("native_key")!=key:
            existing=self.opponent_party[self.opponent_index].get("native") if self.opponent_party and self.opponent_index<len(self.opponent_party) else None
            if existing:native=dict(existing)
            else:
                owned=OwnedPokemon.create(f"opponent-{self.opponent_index}",self.wild_species_id,self.wild_level,seed=self.seed+991+self.opponent_index*104729,catalog_version=self.catalog_version)
                owned.caught_at=None;native=owned.raw()
            side["native_key"]=key;side["native"]=native
        return side["native"]

    def initialize_opponents(self,team,loadouts=None):
        self.opponent_party=[]
        for index,(species_id,level) in enumerate(team):
            native=OwnedPokemon.create(f"opponent-{index}",int(species_id),int(level),seed=self.seed+991+index*104729,catalog_version=self.catalog_version);native.caught_at=None
            if loadouts:
                given=loadouts[index]
                if int(given['species_id'])!=int(species_id) or int(given['level'])!=int(level):raise BattleError("Bundled trainer loadout does not match its roster.")
                native.moves=tuple(given['moves']);native.move_pp={key:MOVES[key].pp for key in native.moves};native.held_item=given.get('held_item','')
                if given.get('iv') is not None:native.ivs={key:max(0,min(31,int(given['iv']))) for key in native.ivs}
            maximum=pokemon_max_hp(native)
            self.opponent_party.append({"species_id":int(species_id),"level":int(level),"hp":maximum,"max_hp":maximum,"status":"","status_turns":0,"pp":dict(native.move_pp) if loadouts else {},"confusion_turns":0,"native":native.raw(),"ability":native.ability,"held_item":native.held_item})
        self.opponent_index=0;self.opponents_defeated=[]
        if self.opponent_party:self._load_opponent(0)

    def _save_current_opponent(self):
        if not self.opponent_party or not 0<=self.opponent_index<len(self.opponent_party):return
        current=self.opponent_party[self.opponent_index]
        current.update({"hp":self.wild_hp,"status":self.wild_status,"status_turns":self.wild_status_turns,"pp":dict(self.wild_pp),"confusion_turns":self.wild_confusion_turns})

    def _load_opponent(self,index,baton=False):
        confusion=self.wild_confusion_turns
        self.effect_clear(False,baton=baton)
        self.effects.setdefault("seen_opponents",[])
        if index not in self.effects["seen_opponents"]:self.effects["seen_opponents"].append(index)
        current=self.opponent_party[index];self.opponent_index=index
        self.wild_species_id=int(current["species_id"]);self.wild_level=int(current["level"]);self.wild_hp=max(0,int(current.get("hp",current.get("max_hp",1))))
        self.wild_status=str(current.get("status",""));self.wild_status_turns=max(0,int(current.get("status_turns",0)));self.wild_pp=dict(current.get("pp",{}));self.wild_confusion_turns=max(0,int(current.get("confusion_turns",0)))
        if baton:self.wild_confusion_turns=confusion
        if not baton:self.wild_stages.clear()
        self.wild_gender=self.wild_native()["gender"];self.wild_shiny=False
        self.effect_entry(False)
        self.ability_enter(False)

    @property
    def opponent_total(self):return len(self.opponent_party) or 1

    def use_move(self, index):
        if self.state != "active":
            raise BattleError("This encounter is over.")
        if self.needs_switch:
            raise BattleError("Switch to another party Pokemon first.")
        self.result=None
        self.effect_begin_turn()
        move_keys = self.effect_moves(True)
        if not 0 <= index < len(move_keys):
            raise BattleError("That move is unavailable.")
        player_key = self.effect_forced_move(True) or move_keys[index]
        pp=self.effect_pp(True)
        if self.effect_side(True).get("disabled")==player_key:raise BattleError("That move is disabled.")
        if player_key!="struggle" and not self.effect_free_continuation(True,player_key):
            if pp.get(player_key,MOVES[player_key].pp)<=0:raise BattleError("That move has no PP remaining.")
        paid=self.ability_consume_pp(True,player_key)
        wild_key=self.effect_choose_wild()
        self.effects["selected"]={"player":player_key,"wild":wild_key}
        self.effects.setdefault("prepaid",{})["player"]=paid
        player_move = MOVES[player_key]
        wild_move = MOVES[wild_key]
        if player_key=="pursuit" and wild_key=="baton_pass":player_move=replace(player_move,power=player_move.power*2)
        player_speed = self.combat_speed(True)
        wild_speed = self.combat_speed(False)
        player_order=(player_move.priority,int(self.held(True)=="quick_claw" and self.rng().randrange(5)==0),player_speed)
        wild_order=(wild_move.priority,int(self.held(False)=="quick_claw" and self.rng().randrange(5)==0),wild_speed)
        player_first=(self.rng().randrange(2)==0) if player_order==wild_order else player_order>wild_order
        self.player_acted=self.wild_acted=False
        self.player_flinched=self.wild_flinched=False
        actions = (
            (self._player_attack, player_move),
            (self._wild_attack, wild_move),
        ) if player_first else (
            (self._wild_attack, wild_move),
            (self._player_attack, player_move),
        )
        lines = list(self.effects.pop("entry_messages",[]))
        selected_identities={True:self.effect_identity(True),False:self.effect_identity(False)}
        for action, move in actions:
            acting_player=action==self._player_attack
            if self.effect_identity(acting_player)!=selected_identities[acting_player]:continue
            if self.state != "active" or self.player_hp <= 0 or self.wild_hp <= 0:
                break
            lines.append(action(move))
            if self.effects.get("pending_switch"):break
        if self.effects.get("pending_switch"):
            self.effects["pending_switch"]["response_key"]=wild_key if not self.wild_acted else None
            self.last_action=" ".join(lines);self._record(f"move:{player_key}");return
        self.turn += 1
        lines.extend(self._end_turn_status())
        self.last_action = " ".join(lines)
        self._finish_if_needed()
        self._record(f"move:{player_key}")

    def combat_speed(self,player):
        speed=self.stage_stat(self.ability_stat(player,"speed",self.effect_stat(player,"speed")),(self.player_stages if player else self.wild_stages).get("speed",0))
        status=self.player_status if player else self.wild_status
        return self.rules().paralysis_speed(speed) if status=="paralysis" and self.ability(player)!="quick_feet" else speed

    def _apply_stat_changes(self, move, player):
        user_stages=self.player_stages if player else self.wild_stages
        target_stages=self.wild_stages if player else self.player_stages
        changed=[]
        for stat,change in move.stat_changes:
            stages=user_stages if change>0 else target_stages
            if change<0 and self.effect_side(not player).get("mist"):continue
            if stat=="evasion" and change>0 and self.effect_side(player).get("foresight"):continue
            if not self.ability_stage(player if change>0 else not player,stat,change,opposing=change<0):continue
            changed.append(f"{stat.replace('_',' ')} {'rose' if change>0 else 'fell'}")
        for target in (True,False):self.effects.setdefault("item_messages",[]).extend(self.item_check(target))
        return changed

    def _set_status(self,status,target_player,rng):
        species=SPECIES[self.player.species_id] if target_player else SPECIES[self.wild_species_id]
        if self.effect_hp(target_player)<=0 or self.ability_status_immune(target_player,status):return ""
        if self.effect_side(target_player).get("safeguard") and status not in {"flinch"} and not self.effects.get("synchronizing"):return ""
        target_name=species.name
        if status=="flinch":
            acted="player_acted" if target_player else "wild_acted"
            if getattr(self,acted,False) or getattr(self,"player_flinched" if target_player else "wild_flinched",False):return ""
            setattr(self,"player_flinched" if target_player else "wild_flinched",True)
            if self.ability(target_player)=="steadfast":self.ability_stage(target_player,"speed",1,opposing=False)
            return status
        if status=="confusion":
            attr="player_confusion_turns" if target_player else "wild_confusion_turns"
            if getattr(self,attr)>0:return ""
            setattr(self,attr,self.rules().status_duration(status,rng));self.effects.setdefault("item_messages",[]).extend(self.item_check(target_player));return status
        current=self.player_status if target_player else self.wild_status
        if current or self.rules().status_immune(status,self.effect_types(target_player)):return ""
        if status=="toxic":self.effect_side(target_player)["toxic_counter"]=0
        if target_player:self.player_status=status
        else:self.wild_status=status
        if status=="sleep" and any(self.effect_side(side).get("rampage",{}).get("key")=="uproar" for side in (True,False)) and self.ability(target_player)!="soundproof":
            if target_player:self.player_status=""
            else:self.wild_status=""
            return ""
        if status=="sleep":
            turns=self.rules().status_duration(status,rng)
            if self.ability(target_player)=="early_bird":turns=max(1,(turns+1)//2)
            if target_player:self.player_status_turns=turns
            else:self.wild_status_turns=turns
        if status in {"burn","poison","toxic","paralysis"} and self.ability(target_player)=="synchronize" and not self.effects.get("synchronizing"):
            self.effects["synchronizing"]=True
            try:self._set_status(status,not target_player,rng)
            finally:self.effects.pop("synchronizing",None)
        self.effects.setdefault("item_messages",[]).extend(self.item_check(target_player))
        return status

    def _status_action(self, move, player, rng):
        user_name=SPECIES[self.player.species_id].name if player else SPECIES[self.wild_species_id].name
        target_name=SPECIES[self.wild_species_id].name if player else SPECIES[self.player.species_id].name
        changes=self._apply_stat_changes(move,player)
        if move.healing:
            maximum=self.max_hp(self.player) if player else self.wild_max_hp
            amount=max(1,maximum*move.healing//100)
            if player:self.player_hp=min(maximum,self.player_hp+amount)
            else:self.wild_hp=min(maximum,self.wild_hp+amount)
            changes.append(f"restored {amount} HP")
        if move.name=="Haze":
            self.player_stages.clear();self.wild_stages.clear();changes.append("all stat changes were eliminated")
        if move.name=="Rest":
            if self.effect_hp(player)>=self.effect_max_hp(player) or self.ability_status_immune(player,"sleep"):return f"{user_name} used Rest, but it failed."
            duration=1 if self.ability(player)=="early_bird" else 2
            self.effect_set_hp(player,self.effect_max_hp(player))
            if player:self.player_status="sleep";self.player_status_turns=duration
            else:self.wild_status="sleep";self.wild_status_turns=duration
            changes.append("fell asleep and restored its HP")
        if move.status in {"burn","poison","paralysis","sleep","freeze","confusion","flinch"}:
            applied=self._set_status(move.status,not player,rng)
            if applied:changes.append(f"{target_name} is {applied}")
        if move.name in {"Teleport","Roar","Whirlwind"} and self.battle_kind=="wild":
            self.state="ran";self.escape_reason=f"move:{move.name}";self.result=f"{user_name} used {move.name}. {SPECIES[self.wild_species_id].name} escaped!"
            changes.append(f"{SPECIES[self.wild_species_id].name} escaped")
        detail="; ".join(changes) if changes else "but nothing happened"
        return f"{user_name} used {move.name}; {detail}."

    def _confusion_damage(self,player,rng):
        pokemon=self.player if player else None;species=SPECIES[pokemon.species_id] if player else SPECIES[self.wild_species_id]
        level=pokemon.level if player else self.wild_level
        attack=self.stat(pokemon,"attack") if player else self.wild_stat("attack")
        defense=self.stat(pokemon,"defense") if player else self.wild_stat("defense")
        if (self.player_status if player else self.wild_status)=="burn":attack=self.rules().burned_attack(attack)
        base=max(1,(((2*level//5+2)*40*attack//max(1,defense))//50)+2)
        return max(1,base*(85+rng.randrange(16))//100)

    def _can_act(self, player, rng, move=None):
        self.effects.setdefault("item_messages",[]).extend(self.item_check(player))
        if self.ability(player)=="truant":
            side=self.effect_side(player);loaf=side.get("truant_loaf",False);side["truant_loaf"]=not loaf
            if loaf:return False,f"{self.effect_name(player)} is loafing around."
        flinch="player_flinched" if player else "wild_flinched"
        if getattr(self,flinch,False):
            setattr(self,flinch,False)
            name=SPECIES[self.player.species_id].name if player else f"Wild {SPECIES[self.wild_species_id].name}"
            return False,f"{name} flinched and could not move."
        status=self.player_status if player else self.wild_status
        name=SPECIES[self.player.species_id].name if player else f"Wild {SPECIES[self.wild_species_id].name}"
        if self.effect_side(player).get("attracted_by") and rng.randrange(2)==0:return False,f"{name} is immobilized by love."
        if status=="paralysis" and rng.randrange(100)<25:return False,f"{name} is paralyzed."
        if status=="sleep":
            attr="player_status_turns" if player else "wild_status_turns";remaining=max(0,getattr(self,attr)-1);setattr(self,attr,remaining)
            if remaining:
                if move and move.name in {"Snore","Sleep Talk"}:return True,""
                return False,f"{name} is asleep."
            if player:self.player_status=""
            else:self.wild_status=""
        if status=="freeze":
            if rng.randrange(100)>=20:return False,f"{name} is frozen solid."
            if player:self.player_status=""
            else:self.wild_status=""
        attr="player_confusion_turns" if player else "wild_confusion_turns";remaining=getattr(self,attr)
        if remaining:
            remaining-=1;setattr(self,attr,remaining)
            if remaining and rng.randrange(3)==0:
                damage=self._confusion_damage(player,rng)
                if player:self.player_hp=max(0,self.player_hp-damage)
                else:self.wild_hp=max(0,self.wild_hp-damage)
                return False,f"{name} hurt itself in confusion for {damage} damage."
        return True,""

    @staticmethod
    def effectiveness_line(move,target_id,ruleset="standard"):
        if move.power<=0:return ""
        value=resolve_ruleset(ruleset).effectiveness(move.type,SPECIES[target_id].types)
        if value==0:return f"It doesn't affect {SPECIES[target_id].name}..."
        if value>1:return "It's super effective!"
        if value<1:return "It's not very effective..."
        return ""

    @staticmethod
    def status_line(name,status):
        return {
            "burn":f"{name} was burned!",
            "poison":f"{name} was poisoned!",
            "paralysis":f"{name} is paralyzed! It may be unable to move!",
            "sleep":f"{name} fell asleep!",
            "freeze":f"{name} was frozen solid!",
            "confusion":f"{name} became confused!",
        }.get(status,"")

    @classmethod
    def attack_line(cls,attacker,target_id,move,damage,critical=False,status="",extra=(),ruleset="standard"):
        parts=[f"{attacker} used {move.name} and dealt {damage} damage."]
        if critical and damage>0:parts.append("A critical hit!")
        matchup=cls.effectiveness_line(move,target_id,ruleset)
        if matchup:parts.append(matchup)
        if status:parts.append(cls.status_line(SPECIES[target_id].name,status))
        parts.extend(f"{item}." for item in extra if item)
        return " ".join(parts)

    def _resolved_move(self,move,player):
        if move.name=="Hidden Power":
            keys=("hp","attack","defense","speed","special_attack","special_defense")
            ivs=self.player.ivs if player else self.wild_native()["ivs"]
            index=sum((int(ivs.get(key,0))%2)*(1<<bit) for bit,key in enumerate(keys))*15//63
            return replace(move,type=("fighting","flying","poison","ground","rock","bug","ghost","steel","fire","water","grass","electric","psychic","ice","dragon","dark")[index])
        if move.name in {"Flail","Reversal"}:
            hp=self.player_hp if player else self.wild_hp;maximum=self.max_hp(self.player) if player else self.wild_max_hp
            ratio=hp*48//max(1,maximum)
            power=200 if ratio<=1 else 150 if ratio<=4 else 100 if ratio<=9 else 80 if ratio<=16 else 40 if ratio<=32 else 20
            return replace(move,power=power)
        return move

    def _player_attack(self,move):return self._effect_attack(move,True)

    def _wild_attack(self,move):return self._effect_attack(move,False)

    def _end_turn_status(self):
        for player in (True,False):
            if (self.player_status if player else self.wild_status)=="toxic" and self.effect_hp(player)>0:
                side=self.effect_side(player);side["toxic_counter"]=min(15,int(side.get("toxic_counter",0))+1)
                self.effect_deal(player,max(1,self.effect_max_hp(player)*side["toxic_counter"]//16),direct=False,reason="poison")
        if self.player_status in {"poison","burn"} and self.player_hp>0:
            divisor=self.rules().residual_divisor(self.player_status);self.effect_deal(True,max(1,self.max_hp(self.player)//divisor),direct=False,reason=self.player_status)
        if self.wild_status in {"poison","burn"} and self.wild_hp>0:
            divisor=self.rules().residual_divisor(self.wild_status);self.effect_deal(False,max(1,self.wild_max_hp//divisor),direct=False,reason=self.wild_status)
        return self.effect_end_turn()

    def award_party_xp(self, pokemon, amount, party_species):
        mimic = self.effects.get("mimic", {}).get(pokemon.instance_id)
        if not mimic:
            return pokemon.gain_experience(amount, party_species=party_species, landmark=self.effects.get("landmark"))

        # Resolve learning and evolution against the permanent moves, even mid-Gym.
        copied = mimic["copied"]
        copied_pp = pokemon.move_pp.pop(copied, MOVES[copied].pp)
        pokemon.moves = tuple("mimic" if key == copied else key for key in pokemon.moves)
        pokemon.move_pp["mimic"] = mimic["pp"].get("mimic", MOVES["mimic"].pp)
        result = pokemon.gain_experience(amount, party_species=party_species, landmark=self.effects.get("landmark"))
        if copied in pokemon.moves:
            # The move was genuinely learned. Retain both permanent slots and PP.
            del self.effects["mimic"][pokemon.instance_id]
        else:
            pokemon.moves = tuple(copied if key == "mimic" else key for key in pokemon.moves)
            pokemon.move_pp.pop("mimic")
            pokemon.move_pp[copied] = copied_pp
        return result

    def _award_experience(self,amount,accumulate=False):
        amount=max(0,int(amount))
        if accumulate:self.experience_award+=amount
        else:self.experience_award=amount;self.experience_awards={};self.progression_events=[]
        eligible=[item for item in self.party if item.instance_id in self.participants and self.party_hp.get(item.instance_id,0)>0]
        if not eligible or not amount:return ""
        eligible=list({item.instance_id:item for item in [*eligible,*[owned for owned in self.party if owned.held_item=="exp_share" and self.party_hp.get(owned.instance_id,0)>0]]}.values())
        share=max(1,amount//len(eligible));details=[]
        party_species = {member.species_id for member in self.party}
        for pokemon in eligible:
            previous_name=SPECIES[pokemon.species_id].name;previous_pending=set(pokemon.pending_moves)
            grant_effort(pokemon,self.wild_species_id)
            earned=share*3//2 if pokemon.held_item=="lucky_egg" else share
            levels, evolved, learned = self.award_party_xp(pokemon, earned, party_species)
            if evolved == 290 and len(self.party) < 6:
                shell = self.persistent_party_raw(pokemon)
                shell.update(instance_id=f"shed-{self.encounter_id}-{pokemon.instance_id}", species_id=292,
                             gender="genderless", ability=SPECIES[292].abilities[0], nickname=None, held_item="",
                             current_hp=1, status="", status_turns=0, origin="evolution", in_league=False,
                             pending_moves=[], pending_sources={})
                self.effects.setdefault("shedinja", []).append(shell)
            current_name=SPECIES[pokemon.species_id].name
            self.experience_awards[pokemon.instance_id]=self.experience_awards.get(pokemon.instance_id,0)+earned
            event={"instance_id":pokemon.instance_id,"levels":levels,"evolved_from":evolved,"learned_moves":list(learned),"pending_moves":[move for move in pokemon.pending_moves if move not in previous_pending]}
            self.progression_events.append(event)
            detail=f" {current_name} gained {earned} XP."
            if levels:detail+=f" {previous_name} grew to Lv. {pokemon.level}!"
            if evolved:detail+=f" What? {previous_name} evolved into {current_name}!"
            if learned:detail+=f" {current_name} learned "+", ".join(MOVES[key].name for key in learned)+"!"
            if event["pending_moves"]:detail+=f" {current_name} is trying to learn "+", ".join(MOVES[key].name for key in event["pending_moves"])+"!"
            details.append(detail)
            if pokemon.instance_id==self.player.instance_id:
                self.levels_gained=levels;self.evolved_from=evolved;self.learned_moves=list(learned);self.pending_moves=event["pending_moves"]
        return "".join(details)

    def _finish_if_needed(self):
        if self.player_hp==0 and self.wild_hp==0 and not any(item.instance_id!=self.player.instance_id and self.party_hp.get(item.instance_id,0)>0 for item in self.party):
            self.party_hp[self.player.instance_id]=0;self.state="lost";self.result="Both active Pokemon fainted. Your party has no conscious Pokemon.";return
        if self.wild_hp == 0:
            defeated_id=self.wild_species_id;defeated_name=SPECIES[defeated_id].name
            detail=self._award_experience(self.rules().experience_reward(SPECIES[defeated_id],self.wild_level,trainer=self.battle_kind=="gym"),accumulate=self.battle_kind=="gym")
            if self.battle_kind=="gym" and self.opponent_party:
                self._save_current_opponent();self.opponents_defeated.append(defeated_id)
                remaining=[index for index,item in enumerate(self.opponent_party) if item.get("hp",0)>0]
                if remaining:
                    self._load_opponent(remaining[0]);self.state="active"
                    self.result=f"{defeated_name} fainted."+detail+f" Gym Leader sent out {SPECIES[self.wild_species_id].name}!"
                    if self.wild_hp==0:self._finish_if_needed()
                    return
            self.state = "won"
            self.victory_player_id=self.player.instance_id
            self.result=f"{defeated_name} fainted."+detail
        elif self.player_hp == 0:
            self.party_hp[self.player.instance_id]=0
            if self.needs_switch:
                self.result = f"{SPECIES[self.player.species_id].name} fainted. Switch Pokemon."
            else:
                self.state = "lost"
                self.result = "Gym challenge lost! Your party has no conscious Pokemon. Go to a Pokemon Center to heal." if self.battle_kind=="gym" else f"{SPECIES[self.wild_species_id].name} escaped! Your party has no conscious Pokemon. Go to a Pokemon Center to heal."

    def _damage(self, attack, target_id, level, move, rng, critical=False, target_hp=None, attacker_types=(), defense=None,defender_types=None,target_level=None):
        if (move.effect.startswith("fixed-") or move.effect in {"level","half","ohko"}) and self.rules().effectiveness(move.type,SPECIES[target_id].types if defender_types is None else defender_types)==0:return 0
        if move.effect=="ohko" and target_level is not None and level<target_level:return 0
        if move.effect.startswith("fixed-"):return int(move.effect.split("-",1)[1])
        if move.effect=="level":return level
        if move.effect=="half":return max(1,int(target_hp or 1)//2)
        if move.effect=="ohko":return int(target_hp or 0)
        if move.effect=="counter" or move.power<=0:return 0
        target=SPECIES[target_id]
        category=self.rules().move_category(move)
        if defense is None:defense=(target.special_defense or target.defense) if category=="special" else target.defense
        base=max(1,(((2*level//5+2)*move.power*attack//max(1,defense))//50)+2)
        modifier=self.rules().damage_modifier(move.type,attacker_types,target.types if defender_types is None else defender_types,critical,rng)
        if modifier==0:return 0
        per_hit=max(1,int(base*modifier))
        hits=move.min_hits if move.max_hits<=move.min_hits else move.min_hits+rng.randrange(move.max_hits-move.min_hits+1)
        return per_hit*hits

    def _wild_response(self):
        self.effect_begin_turn()
        key=self.effect_choose_wild()
        self.effects["selected"]={"wild":key}
        self.last_action=" ".join([*self.effects.pop("entry_messages",[]),self._wild_attack(MOVES[key])])
        if self.effects.get("pending_switch"):return
        self.turn+=1
        lines=self._end_turn_status()
        if lines:self.last_action+=" "+" ".join(lines)
        self._finish_if_needed()

    def throw_ball(self,ball_key="poke_ball"):
        if self.state!="active":raise BattleError("This encounter is over.")
        if self.needs_switch:raise BattleError("Switch to another party Pokemon first.")
        if ball_key not in BALLS:raise BattleError("That Poke Ball is unavailable.")
        ball=BALLS[ball_key];result=attempt_catch(SPECIES[self.wild_species_id],self.wild_max_hp,self.wild_hp,self.wild_status,ball_key,self.rules(),self.rng())
        self.last_ball=ball_key;self.catch_shakes=result.shakes
        if result.caught:
            self.state="caught";detail=self._award_experience(self.rules().experience_reward(SPECIES[self.wild_species_id],self.wild_level,caught=True))
            self.result=f"You threw a {ball.name}. Caught {SPECIES[self.wild_species_id].name}!"+detail
            self._record(f"ball:{ball_key}:caught");return True
        self._wild_response();ball_line=f"You threw a {ball.name}, but {SPECIES[self.wild_species_id].name} broke free!"
        self.last_action=f"{ball_line} {self.last_action}"
        if self.result:self.result=f"{self.last_action} {self.result}"
        self._record(f"ball:{ball_key}:failed:{result.shakes}");return False

    def run(self):
        if self.state != "active":
            raise BattleError("This encounter is over.")
        if (self.effect_side(True).get("trapped") or self.effect_side(True).get("binding") or self.effect_side(True).get("ingrain") or self.ability_trapped(True)) and "ghost" not in self.effect_types(True) and self.battle_kind=="wild" and self.ability(True)!="run_away":raise BattleError("Your Pokemon is trapped and cannot escape.")
        self.state = "ran"
        self.escape_reason = ""
        trainer=" ".join(str(self.trainer_name or "Trainer").split())[:24] or "Trainer"
        self.result = "You forfeited the League challenge." if self.effects.get("league_route") else "You forfeited the Gym challenge." if self.battle_kind=="gym" else f"{trainer} got away safely!"
        self._record("run")

    def caught(self, instance_id=None):
        if self.state != "caught":
            raise BattleError("The Pokemon was not caught.")
        identity = instance_id or uuid.uuid4().hex
        pokemon=OwnedPokemon.create(
            identity,self.wild_species_id,self.wild_level,seed=self.seed+991,
            shiny=self.wild_shiny,guild_id=self.guild_id,catalog_version=self.catalog_version,
        )
        if self.wild_gender!="unknown":pokemon.gender=self.wild_gender
        if self.effect_side(False).get("sketched"):
            pokemon.moves=tuple(self.effect_side(False)["moves"]);pokemon.move_pp={key:MOVES[key].pp for key in pokemon.moves}
        return pokemon

    def _record(self, action):
        self.action_count += 1
        self.action_history.append({
            "sequence": self.action_count,
            "turn": self.turn,
            "action": str(action)[:80],
            "rolls": self.rolls,
            "player_hp": self.player_hp,
            "wild_hp": self.wild_hp,
            "state": self.state,
            "opponent_index": self.opponent_index,
        })
        self.action_history = self.action_history[-100:]

    def raw(self):
        result = asdict(self)
        result["player"] = self.player.raw()
        return result

    @classmethod
    def from_raw(cls, raw):
        data = dict(raw)
        data["player"] = OwnedPokemon.from_raw(data["player"])
        data.setdefault("experience_award", 0)
        data.setdefault("escape_reason", "")
        data.setdefault("wild_pp", {})
        data.setdefault("effects",{})
        data.setdefault("player_status", "")
        data.setdefault("wild_status", "")
        data.setdefault("last_action", "")
        data["party"]=[OwnedPokemon.from_raw(item) for item in data.get("party",[])]
        for index,item in enumerate(data["party"]):
            if item.instance_id==data["player"].instance_id:
                data["party"][index]=data["player"]
                break
        data.setdefault("party_hp", {})
        data.setdefault("party_status", {})
        data.setdefault("party_status_turns", {})
        data.setdefault("action_history", [])
        data.setdefault("action_count", len(data["action_history"]))
        data["action_history"]=list(data["action_history"])[-100:]
        data.setdefault("player_stages", {})
        data.setdefault("wild_stages", {})
        data.setdefault("levels_gained",0)
        data.setdefault("evolved_from",None)
        data.setdefault("learned_moves",[])
        data.setdefault("pending_moves",[])
        data.setdefault("ruleset","standard")
        data.setdefault("mechanics_generation",resolve_ruleset(data["ruleset"]).mechanics_generation)
        data.setdefault("content_generation",1)
        data.setdefault("catalog_version",CATALOG_VERSIONS.for_generation(data["content_generation"],bundled=data["content_generation"]<=2).key)
        CATALOG_VERSIONS.get(data["catalog_version"])
        data.setdefault("participants",[data["player"].instance_id])
        data.setdefault("experience_awards",{})
        data.setdefault("progression_events",[])
        data.setdefault("player_status_turns",0)
        data.setdefault("trainer_name","Trainer")
        data.setdefault("wild_shiny",False)
        data.setdefault("wild_status_turns",0)
        data.setdefault("player_confusion_turns",0)
        data.setdefault("wild_confusion_turns",0)
        data.setdefault("last_ball","")
        data.setdefault("catch_shakes",0)
        data.setdefault("caught_count",0)
        data.setdefault("opponent_party",[])
        data.setdefault("opponent_index",0)
        data.setdefault("opponents_defeated",[])
        data.setdefault("victory_player_id",data["player"].instance_id if data.get("state")=="won" else "")
        battle=cls(**data)
        # Saved turn state is authoritative; owned health is only the initial condition.
        battle.player_hp=max(0,int(data["player_hp"]))
        battle.player_status=str(data.get("player_status",""));battle.player_status_turns=int(data.get("player_status_turns",0))
        battle.party_hp[battle.player.instance_id]=battle.player_hp
        battle.party_status[battle.player.instance_id]=battle.player_status;battle.party_status_turns[battle.player.instance_id]=battle.player_status_turns
        if not battle.party:battle.party=[battle.player]
        return battle
