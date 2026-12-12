"""GBA-era move content, interpreted by the modern singles ruleset."""
from dataclasses import replace
from .data import MOVES,SPECIES,effectiveness
from .abilities import ability_key

CALL_BANNED={'assist','metronome','mirror_move','mimic','sketch','sleep_talk','struggle','focus_punch','snatch','magic_coat','counter','mirror_coat','protect','detect','endure','follow_me','helping_hand','grudge','destiny_bond','transform'}


class GbaEffects:
    def gba_move_blocked(self,player,key):
        side=self.effects.get('player' if player else 'wild',{});other=self.effects.get('wild' if player else 'player',{})
        return bool((side.get('taunt') and MOVES[key].category=='status') or (side.get('torment') and side.get('last_move')==key) or (other.get('imprison') and key in self.effect_moves_unlocked(not player)))

    def gba_called(self,key,player):
        side=self.effect_side(player);history={key:side.get(key) for key in ('last_move','last_name','last_type','choice_move')}
        previous=self.effects.get('called_action');self.effects['called_action']='player' if player else 'wild'
        try:return self._effect_attack(MOVES[key],player)
        finally:
            if previous is None:self.effects.pop('called_action',None)
            else:self.effects['called_action']=previous
            for field,value in history.items():
                if value is None:side.pop(field,None)
                else:side[field]=value

    def gba_gate(self,move,player):
        side=self.effect_side(player);key=next((key for key,value in MOVES.items() if value.name==move.name),'')
        if move.name!='Fury Cutter':side.pop('fury_cutter',None)
        if move.name=='Synchronoise' and not set(self.effect_types(player))&set(self.effect_types(not player)):return 'Synchronoise failed because no type is shared.'
        if self.gba_move_blocked(player,key):return f'{self.effect_name(player)} cannot use {move.name} right now.'
        if move.name=='Focus Punch' and side.get('damage_received',{}).get('turn')==self.turn:return f'{self.effect_name(player)} lost its focus!'
        if move.name=='Fake Out' and side.get('active_turns',0)>0:return 'Fake Out failed after the first active turn.'
        if move.name=='Spit Up' and not side.get('stockpile',{}).get('count'):return 'Spit Up failed without stockpiled energy.'
        if move.name=='Sheer Cold' and 'ice' in self.effect_types(not player):return 'The Ice-type target is immune to Sheer Cold.'
        return None

    def gba_special(self,move,player,rng):
        name=move.name;side=self.effect_side(player);other=self.effect_side(not player)
        def done(text):return f'{self.effect_name(player)} used {name}; {text}.'
        aliases={'Mind Reader':'Lock-On','Odor Sleuth':'Foresight','Block':'Mean Look','Aromatherapy':'Heal Bell'}
        if name in aliases:return self._effect_special(replace(move,name=aliases[name]),player,rng,side.get('last_name'))
        if name in {'Helping Hand','Follow Me'}:return done('but it requires an allied active Pokemon')
        if name=='Hail':self.effects['weather']={'kind':'hail','turns':5};return done('hail began falling')
        if name=='Toxic':
            status=self._set_status('toxic',not player,rng)
            return done('badly poisoned the target' if status else 'but it failed')
        if name=='Flatter':
            self.ability_stage(not player,'special_attack',1,opposing=False);self._set_status('confusion',not player,rng);return done('raised the target’s Special Attack and confused it')
        if name=='Nightmare':
            if (self.wild_status if player else self.player_status)!='sleep' or other.get('nightmare'):return done('but it failed')
            other['nightmare']=True;return done('gave the sleeping target a nightmare')
        if name=='Belly Drum':
            stages=self.player_stages if player else self.wild_stages;cost=max(1,self.effect_max_hp(player)//2)
            if self.effect_hp(player)<=cost or stages.get('attack',0)>=6:return done('but it failed')
            self.effect_deal(player,cost,direct=False);stages['attack']=6;return done('maximized Attack at the cost of HP')
        if name=='Attract':
            left,right=self.ability_gender(player),self.ability_gender(not player)
            if left not in {'male','female'} or right not in {'male','female'} or left==right or self.ability(not player,attacking=player)=='oblivious' or other.get('attracted_by'):return done('but it failed')
            other['attracted_by']=self.effect_identity(player);self.effects.setdefault('item_messages',[]).extend(self.item_check(not player));return done('infatuated the target')
        if name in {'Sleep Talk','Assist','Nature Power'}:
            if name=='Sleep Talk':
                if (self.player_status if player else self.wild_status)!='sleep':return done('but the user is awake')
                keys=[key for key in self.effect_moves_unlocked(player) if 'nosleeptalk' not in MOVES[key].flags and 'charge' not in MOVES[key].flags and key!='struggle']
            elif name=='Assist':
                keys=[key for owned in self.party if owned.instance_id!=self.player.instance_id for key in owned.moves if 'noassist' not in MOVES[key].flags and key!='struggle'] if player else [key for index,owned in enumerate(self.opponent_party) if index!=self.opponent_index for key in MOVES if key in owned.get('native',{}).get('moves',[]) and 'noassist' not in MOVES[key].flags and key!='struggle']
            else:keys=['tri_attack']
            if not keys:return done('but it failed')
            key=keys[rng.randrange(len(keys))];return done(f'called {MOVES[key].name}')+' '+self.gba_called(key,player)
        if name in {'Taunt','Torment','Imprison','Grudge','Snatch','Magic Coat','Ingrain','Charge'}:
            key={'Taunt':'taunt','Torment':'torment','Imprison':'imprison','Grudge':'grudge','Snatch':'snatch','Magic Coat':'magic_coat','Ingrain':'ingrain','Charge':'charge_power'}[name]
            if name=='Taunt' and self.ability(not player,attacking=player)=='oblivious':return done('Oblivious prevented the taunt')
            target=other if name in {'Taunt','Torment'} else side
            if target.get(key) and name!='Charge':return done('but it is already active')
            target[key]=(4 if getattr(self,'wild_acted' if player else 'player_acted',False) else 3) if name=='Taunt' else True
            if name=='Charge':self.ability_stage(player,'special_defense',1,opposing=False)
            self.effects.setdefault('item_messages',[]).extend(self.item_check(not player if target is other else player));return done('the effect took hold')
        if name=='Wish':
            wishes=self.effects.setdefault('wishes',[])
            if any(hit['target']==player for hit in wishes):return done('but a wish is already pending')
            wishes.append({'target':player,'due':self.turn+2,'amount':max(1,self.effect_max_hp(player)//2)});return done('made a wish')
        if name=='Yawn':
            if other.get('yawn') or (self.wild_status if player else self.player_status) or self.ability_status_immune(not player,'sleep'):return done('but it failed')
            other['yawn']=2;return done('made the target drowsy')
        if name=='Refresh':
            status=self.player_status if player else self.wild_status
            if status not in {'burn','poison','toxic','paralysis'}:return done('but it failed')
            if player:self.player_status='';self.player_status_turns=0
            else:self.wild_status='';self.wild_status_turns=0
            return done('cured its primary condition')
        if name=='Camouflage':side['types']=['normal'];return done('became Normal type in the battle arena')
        if name in {'Mud Sport','Water Sport'}:self.effects['mud_sport' if name=='Mud Sport' else 'water_sport']=5;return done('weakened Electric attacks' if name=='Mud Sport' else 'weakened Fire attacks')
        if name in {'Stockpile','Swallow'}:
            stock=side.setdefault('stockpile',{'count':0,'defense':0,'special_defense':0})
            if name=='Stockpile':
                if stock['count']>=3:return done('but it cannot stockpile any more')
                stock['count']+=1;stages=self.player_stages if player else self.wild_stages
                for stat in ('defense','special_defense'):
                    before=stages.get(stat,0);self.ability_stage(player,stat,1,opposing=False);stock[stat]+=stages.get(stat,0)-before
                return done(f"stockpiled {stock['count']} layers")
            if not stock['count'] or self.effect_hp(player)==self.effect_max_hp(player):return done('but it failed')
            amount=self.effect_max_hp(player)//(4 if stock['count']==1 else 2 if stock['count']==2 else 1);self.effect_set_hp(player,self.effect_hp(player)+max(1,amount));self.gba_release_stockpile(player);return done('swallowed its energy and restored HP')
        if name=='Memento':
            for stat in ('attack','special_attack'):self.ability_stage(not player,stat,-2)
            self.effect_set_hp(player,0);return done('lowered the target’s offenses and fainted')
        if name in {'Role Play','Skill Swap'}:
            own=self.kanto_ability(player);target=self.kanto_ability(not player)
            if not target or ability_key(target) in {'neutralizing_gas'} or (name=='Skill Swap' and not own):return done('but it failed')
            side['ability_override']=target
            if side.get('transform'):side['transform']['ability']=target
            if name=='Skill Swap':
                other['ability_override']=own
                if other.get('transform'):other['transform']['ability']=own
            self.ability_enter(player)
            if name=='Skill Swap':self.ability_enter(not player)
            return done('copied the target’s ability' if name=='Role Play' else 'swapped abilities')
        if name in {'Trick','Recycle'}:
            if name=='Recycle':
                item=side.get('consumed_item')
                if self.held(player) or not item:return done('but it failed')
                self.gba_set_item(player,item);side.pop('consumed_item',None);return done('recovered its consumed item')
            if self.ability_item_locked(not player,attacking=player):return done('Sticky Hold protected the item')
            own,target=self.held(player),self.held(not player)
            if own==target:return done('but it failed')
            self.gba_set_item(player,target);self.gba_set_item(not player,own);side.pop('choice_move',None);other.pop('choice_move',None);return done('exchanged held items')
        if name=='Endeavor':
            amount=max(0,self.effect_hp(not player)-self.effect_hp(player))
            if effectiveness(move.type,self.effect_types(not player))==0:amount=0
            return done(f'dealt {self.effect_deal(not player,amount,move=move)} damage' if amount else 'but it failed')
        return None

    def gba_set_item(self,player,item):
        self.effect_side(player).pop('knocked_off',None)
        if player:self.player.held_item=item
        elif self.opponent_party:self.opponent_party[self.opponent_index]['held_item']=item
        else:self.wild_native()['held_item']=item

    def gba_release_stockpile(self,player):
        stock=self.effect_side(player).pop('stockpile',{});stages=self.player_stages if player else self.wild_stages
        for stat in ('defense','special_defense'):stages[stat]=max(-6,stages.get(stat,0)-stock.get(stat,0))

    def gba_resolve(self,move,player):
        name=move.name;side=self.effect_side(player);other=self.effect_side(not player)
        friendship=self.player.friendship if player else int(self.wild_native().get('friendship',70))
        if name=='Feint':other.pop('protect',None)
        if name=='Minimize':side['minimized']=True
        if 'minimize' in move.flags and other.get('minimized'):move=replace(move,power=move.power*2,always_hit=True)
        if name=='Poison Fang':move=replace(move,status='toxic')
        if name=='Growth' and self.active_weather()=='sun':move=replace(move,stat_changes=tuple((stat,delta*2) for stat,delta in move.stat_changes))
        if name in {'Thunder','Hurricane'}:
            if self.active_weather()=='rain':move=replace(move,always_hit=True)
            elif self.active_weather()=='sun':move=replace(move,accuracy=50)
        if name=='Blizzard' and self.active_weather()=='hail':move=replace(move,always_hit=True)
        if name in {'Superpower','Overheat'}:move=replace(move,stat_changes=())
        if name in {'Return','Frustration'}:move=replace(move,power=max(1,(friendship if name=='Return' else 255-friendship)*2//5))
        elif name=='Magnitude':
            roll=self.rng().randrange(100);power=10 if roll<5 else 30 if roll<15 else 50 if roll<35 else 70 if roll<65 else 90 if roll<85 else 110 if roll<95 else 150;move=replace(move,power=power)
        elif name=='Spit Up':move=replace(move,power=100*side.get('stockpile',{}).get('count',0))
        elif name=='Fury Cutter':move=replace(move,power=min(160,40*2**min(2,int(side.get('fury_cutter',0)))))
        elif name=='Facade' and (self.player_status if player else self.wild_status) in {'burn','poison','toxic','paralysis'}:move=replace(move,power=move.power*2)
        elif name=='Revenge' and side.get('damage_received',{}).get('turn')==self.turn:move=replace(move,power=move.power*2)
        elif name=='Smelling Salts' and (self.wild_status if player else self.player_status)=='paralysis':move=replace(move,power=move.power*2)
        elif name=='Knock Off' and self.held(not player):move=replace(move,power=move.power*3//2)
        if side.get('charge_power') and move.type=='electric' and move.category!='status':move=replace(move,power=move.power*2);side.pop('charge_power',None)
        if self.effects.get('mud_sport') and move.type=='electric' or self.effects.get('water_sport') and move.type=='fire':move=replace(move,power=max(1,move.power//3))
        if name=='Brick Break':other.pop('reflect',None);other.pop('light_screen',None)
        return move

    def gba_after_hit(self,move,player,total):
        side=self.effect_side(player);other=self.effect_side(not player);body=not other.get('last_hit_substitute')
        if move.name=='Spit Up':self.gba_release_stockpile(player)
        if move.name=='Fury Cutter':
            if total:side['fury_cutter']=int(side.get('fury_cutter',0))+1
            else:side.pop('fury_cutter',None)
        elif move.name!='Fury Cutter':side.pop('fury_cutter',None)
        if not total:return
        if move.name in {'Superpower','Overheat'}:
            changes=(('attack',-1),('defense',-1)) if move.name=='Superpower' else (('special_attack',-2),)
            for stat,delta in changes:self.ability_stage(player,stat,delta,opposing=False)
            self.effects.setdefault('item_messages',[]).extend(self.item_check(player))
        if move.name in {'Blast Burn','Hydro Cannon','Frenzy Plant'}:side['recharge']=True
        if move.name in {'Thief','Covet'} and body and not self.held(player) and self.held(not player) and not self.ability_item_locked(not player,attacking=player):
            item=self.held(not player);self.gba_set_item(not player,'');self.gba_set_item(player,item)
        if move.name=='Knock Off' and body and self.held(not player) and not self.ability_item_locked(not player,attacking=player):self.effects.setdefault('knocked_items',[]).append(self.effect_identity(not player))
        if move.name=='Smelling Salts' and body:
            if player:self.wild_status=''
            else:self.player_status=''
        if move.name=='Secret Power' and body and self.rng().randrange(100)<self.ability_secondary(player,30):self._set_status('paralysis',not player,self.rng())
        if move.name=='Uproar':
            side.setdefault('rampage',{'key':'uproar','turns':3})['turns']-=1
            if side['rampage']['turns']<=0:side.pop('rampage',None)
            for target in (True,False):
                if (self.player_status if target else self.wild_status)=='sleep' and self.ability(target)!='soundproof':
                    if target:self.player_status='';self.player_status_turns=0
                    else:self.wild_status='';self.wild_status_turns=0

    def gba_end_turn(self):
        lines=[]
        for player in (True,False):
            side=self.effect_side(player);side['active_turns']=int(side.get('active_turns',0))+1
            if side.get('taunt'):
                side['taunt']-=1
                if side['taunt']<=0:side.pop('taunt',None)
            if side.get('yawn'):
                side['yawn']-=1
                if side['yawn']<=0:side.pop('yawn',None);self._set_status('sleep',player,self.rng())
            if self.effect_hp(player)>0:
                if side.get('ingrain'):self.effect_set_hp(player,self.effect_hp(player)+max(1,self.effect_max_hp(player)//16))
                if side.get('nightmare'):
                    if (self.player_status if player else self.wild_status)=='sleep':self.effect_deal(player,max(1,self.effect_max_hp(player)//4),direct=False,reason='nightmare')
                    else:side.pop('nightmare',None)
                if self.active_weather()=='hail' and 'ice' not in self.effect_types(player):self.effect_deal(player,max(1,self.effect_max_hp(player)//16),direct=False,reason='weather')
        for wish in list(self.effects.get('wishes',[])):
            if self.turn>=wish['due']:
                self.effects['wishes'].remove(wish)
                if self.effect_hp(wish['target'])>0:self.effect_set_hp(wish['target'],self.effect_hp(wish['target'])+wish['amount']);lines.append(f"The wish restored {self.effect_name(wish['target'])}'s HP.")
        for key in ('mud_sport','water_sport'):
            if self.effects.get(key):
                self.effects[key]-=1
                if not self.effects[key]:self.effects.pop(key,None)
        return lines

    def gba_redirect(self,move,player):
        if self.effects.get('gba_redirect'):return None
        other=self.effect_side(not player)
        reflected=other.get('magic_coat') and 'reflectable' in move.flags
        stolen=other.get('snatch') and 'snatch' in move.flags
        if not (reflected or stolen):return None
        if stolen:other.pop('snatch',None)
        key=next((key for key,value in MOVES.items() if value.name==move.name),None)
        if key is None:return None
        self.effects['gba_redirect']=True
        try:return ('Magic Coat reflected the move! ' if reflected else 'Snatch stole the move! ')+self.gba_called(key,not player)
        finally:self.effects.pop('gba_redirect',None)
