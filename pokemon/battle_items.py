"""GBA-era held-item content with modern singles effects."""
from .data import SPECIES,MOVES

TYPE_ITEMS={'silk_scarf':'normal','black_belt':'fighting','sharp_beak':'flying','poison_barb':'poison','soft_sand':'ground','hard_stone':'rock','silver_powder':'bug','spell_tag':'ghost','metal_coat':'steel','charcoal':'fire','mystic_water':'water','miracle_seed':'grass','magnet':'electric','twisted_spoon':'psychic','never_melt_ice':'ice','dragon_fang':'dragon','black_glasses':'dark','sea_incense':'water'}
STATUS_BERRIES={'cheri_berry':'paralysis','chesto_berry':'sleep','pecha_berry':'poison','rawst_berry':'burn','aspear_berry':'freeze','persim_berry':'confusion','lum_berry':'all'}
PINCH_BERRIES={'liechi_berry':'attack','ganlon_berry':'defense','salac_berry':'speed','petaya_berry':'special_attack','apicot_berry':'special_defense'}
FLAVOR_BERRIES={'figy_berry':'attack','wiki_berry':'special_attack','mago_berry':'speed','aguav_berry':'special_defense','iapapa_berry':'defense'}
OTHER_ITEMS=('leftovers','shell_bell','choice_band','focus_band','quick_claw','scope_lens','bright_powder','lax_incense','macho_brace','exp_share','lucky_egg','amulet_coin','soothe_bell','everstone','light_ball','thick_club','metal_powder','lucky_punch','stick','white_herb','mental_herb','oran_berry','sitrus_berry','leppa_berry','lansat_berry','starf_berry')
BATTLE_HELD_ITEMS={key:key.replace('_',' ').title() for key in dict.fromkeys([*TYPE_ITEMS,*STATUS_BERRIES,*PINCH_BERRIES,*FLAVOR_BERRIES,*OTHER_ITEMS])}


class HeldItemEffects:
    def held(self,player):return "" if self.ability(player)=="klutz" or self.effect_identity(player) in self.effects.get("knocked_items",[]) else self.ability_held_item(player)

    def consume_held(self,player):
        item=self.held(player)
        if not item:return ''
        self.effect_side(player)['consumed_item']=item
        if player:self.player.held_item=''
        elif self.opponent_party:self.opponent_party[self.opponent_index]['held_item']=''
        else:self.wild_native()['held_item']=''
        return item

    def item_stats(self,player,stat,value):
        item=self.held(player);species=self.effect_species_id(player)
        if stat=='speed' and item=='macho_brace':value=max(1,value//2)
        if stat=='attack' and (item=='choice_band' or (item=='thick_club' and species in {104,105})):value=value*3//2 if item=='choice_band' else value*2
        if species==25 and item=='light_ball' and stat in {'attack','special_attack'}:value*=2
        if species==132 and item=='metal_powder' and stat=='defense' and not self.effect_side(player).get('transform'):value*=2
        return value

    def item_accuracy(self,player,accuracy):return accuracy*0.9 if self.held(not player) in {'bright_powder','lax_incense'} else accuracy

    def item_critical(self,player):
        item=self.held(player);species=self.effect_species_id(player)
        return (1 if item=='scope_lens' else 2 if (item=='lucky_punch' and species==113) or (item=='stick' and species==83) else 0)+(2 if self.effect_side(player).get('lansat') else 0)

    def item_damage(self,player,move,amount):
        item=self.held(player);species=self.effect_species_id(player)
        if TYPE_ITEMS.get(item)==move.type:amount=amount*6//5
        return amount

    def item_survive(self,player,amount):
        if amount>=self.effect_hp(player)>0 and self.held(player)=='focus_band' and self.rng().randrange(10)==0:return max(0,self.effect_hp(player)-1)
        return amount

    def item_locked_move(self,player):
        key=self.effects.get('player' if player else 'wild',{}).get('choice_move')
        return key if self.held(player)=='choice_band' and key in self.effect_moves_unlocked(player) else None

    def effect_moves_unlocked(self,player):
        state=self.effects.get('player' if player else 'wild',{})
        from .data import moves_for_level
        return tuple(state.get('transform',{}).get('moves') or (self.player.moves if player else state.get('moves') or self.wild_native()["moves"]))

    def item_check(self,player):
        item=self.held(player);state=self.effect_side(player)
        if not item or self.effect_hp(player)<=0:return []
        status=self.player_status if player else self.wild_status;confusion=self.player_confusion_turns if player else self.wild_confusion_turns
        used=False;label='';maximum=self.effect_max_hp(player);hp=self.effect_hp(player)
        if item in STATUS_BERRIES:
            cure=STATUS_BERRIES[item]
            if (status and (cure in {status,'all'} or cure=='poison' and status=='toxic')) or (confusion and cure in {'confusion','all'}):
                if cure!='confusion':
                    if player:self.player_status='';self.player_status_turns=0
                    else:self.wild_status='';self.wild_status_turns=0
                if cure in {'confusion','all'}:setattr(self,'player_confusion_turns' if player else 'wild_confusion_turns',0)
                used=True;label='recovered from its condition'
        elif item in {'oran_berry','sitrus_berry'} and hp*2<=maximum:
            self.effect_set_hp(player,hp+(10 if item=='oran_berry' else max(1,maximum//4)));used=True;label='restored HP'
        elif item in FLAVOR_BERRIES and hp<=maximum*self.ability_berry_threshold(player,0.25):
            self.effect_set_hp(player,hp+max(1,maximum//3));used=True;label='restored HP'
            from .training import NATURE_STATS
            from .data import NATURES
            nature=self.player.nature if player else self.wild_native()['nature'];index=NATURES.index(nature) if nature in NATURES else 0
            if index//5!=index%5 and NATURE_STATS[index%5]==FLAVOR_BERRIES[item] and self.ability(player)!='own_tempo':setattr(self,'player_confusion_turns' if player else 'wild_confusion_turns',self.rules().status_duration('confusion',self.rng()))
        elif item in PINCH_BERRIES and hp<=maximum*self.ability_berry_threshold(player,0.25):
            used=self.ability_stage(player,PINCH_BERRIES[item],1,opposing=False);label='raised a stat'
        elif item in {'lansat_berry','starf_berry'} and hp<=maximum*self.ability_berry_threshold(player,0.25):
            if item=='lansat_berry':used=not state.get('lansat');state['lansat']=True;label='focused its critical hits'
            else:
                stages=self.player_stages if player else self.wild_stages;choices=[key for key in ('attack','defense','special_attack','special_defense','speed') if stages.get(key,0)<6]
                if choices:used=self.ability_stage(player,choices[self.rng().randrange(len(choices))],2,opposing=False);label='sharply raised a stat'
        elif item=='leppa_berry':
            pp=self.effect_pp(player);keys=[key for key in self.effect_moves_unlocked(player) if pp.get(key,MOVES[key].pp)==0]
            if keys:key=keys[0];pp[key]=min(MOVES[key].pp,10);used=True;label=f'restored {MOVES[key].name} PP'
        elif item=='white_herb':
            stages=self.player_stages if player else self.wild_stages
            if any(value<0 for value in stages.values()):
                for key,value in list(stages.items()):
                    if value<0:stages[key]=0
                used=True;label='restored lowered stats'
        elif item=='mental_herb' and any(state.get(key) for key in ('attracted_by','encore','disabled','taunt','torment')):
            for key in ('attracted_by','encore','encore_until','disabled','disable_turns','taunt','torment'):state.pop(key,None)
            used=True;label='restored its focus'
        if used:
            self.consume_held(player)
            return [f"{self.effect_name(player)} used {BATTLE_HELD_ITEMS.get(item,item)} and {label}."]
        return []

    def item_end_turn(self):
        lines=[]
        for player in (True,False):
            if self.effect_hp(player)>0 and self.held(player)=='leftovers':
                before=self.effect_hp(player);self.effect_set_hp(player,before+max(1,self.effect_max_hp(player)//16))
                if self.effect_hp(player)>before:lines.append(f'{self.effect_name(player)} restored HP with Leftovers.')
            lines.extend(self.item_check(player))
        return lines
