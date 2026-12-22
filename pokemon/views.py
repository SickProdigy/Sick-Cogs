import discord

from .data import MOVES, SPECIES
from .evolution import HELD_ITEMS, STONE_EVOLUTIONS
from .gyms import REGION_GYMS, campaign_unlocked, gym_region, unlocked_areas
from .navigation import MENU_PAGES,MART_DEPARTMENTS,menu_page


STARTERS = (1,4,7,152,155,158,252,255,258,387,390,393,495,498,501)


class StarterView(discord.ui.View):
    def __init__(self,cog,user_id,encounter_id=None,setup_hint=None):
        super().__init__(timeout=180)
        self.cog=cog;self.user_id=user_id;self.encounter_id=encounter_id;self.setup_hint=setup_hint;self.selected=0
        self._sync_choose_label()

    @property
    def species_id(self):return STARTERS[self.selected]

    def _sync_choose_label(self):self.choose.label=f"Choose {SPECIES[self.species_id].name}"

    def cycle(self,offset):
        self.selected=(self.selected+offset)%len(STARTERS);self._sync_choose_label()
        return self.species_id

    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This starter choice belongs to another trainer.",ephemeral=True)
        return False

    async def refresh(self,interaction):
        embed,files=await self.cog.rendered_starter_choice(interaction.user,self.selected,self.setup_hint)
        await interaction.response.edit_message(embed=embed,attachments=files,view=self)

    @discord.ui.button(label="◀",style=discord.ButtonStyle.secondary,custom_id="pokemon:starter:previous")
    async def previous(self,interaction,button):
        self.cycle(-1);await self.refresh(interaction)

    @discord.ui.button(label="Choose",emoji="✅",style=discord.ButtonStyle.success,custom_id="pokemon:starter:choose")
    async def choose(self,interaction,button):
        await self.cog.choose_starter(interaction,self.species_id,self.encounter_id)

    @discord.ui.button(label="▶",style=discord.ButtonStyle.secondary,custom_id="pokemon:starter:next")
    async def next(self,interaction,button):
        self.cycle(1);await self.refresh(interaction)


class MainMenuButton(discord.ui.Button):
    def __init__(self,cog,user_id,section,label,emoji,row=0,style=discord.ButtonStyle.secondary,page=0):
        super().__init__(label=label,emoji=emoji,style=style,row=row,custom_id=f"pokemon:menu:{section}")
        self.cog=cog;self.user_id=user_id;self.section=section;self.page=page

    async def callback(self,interaction):
        await self.cog.open_menu_section(interaction,self.section,page=self.page)


class MainMenuPageButton(discord.ui.Button):
    def __init__(self,cog,page,label,disabled):
        super().__init__(label=label,style=discord.ButtonStyle.secondary,row=2,disabled=disabled)
        self.cog=cog;self.page=page
    async def callback(self,interaction):await self.cog.show_main_menu_page(interaction,self.page)

class MainMenuView(discord.ui.View):
    ITEMS=tuple((section,label,emoji,index//3) for _,items in MENU_PAGES for index,(section,label,emoji) in enumerate(items))
    def __init__(self,cog,user_id,page=0):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.page=menu_page(page)
        for index,(section,label,emoji) in enumerate(MENU_PAGES[self.page][1]):self.add_item(MainMenuButton(cog,user_id,section,label,emoji,index//3,page=self.page))
        self.add_item(MainMenuPageButton(cog,self.page-1,'Previous',self.page==0))
        self.add_item(MainMenuButton(cog,user_id,'style','Switch Style','🎨',2,discord.ButtonStyle.primary,page=self.page))
        self.add_item(MainMenuPageButton(cog,self.page+1,'Next',self.page==len(MENU_PAGES)-1))
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message('This Pokemon menu belongs to another trainer.',ephemeral=True);return False

class CommandDirectoryPage(discord.ui.Button):
    def __init__(self,cog,page,label,disabled):
        super().__init__(label=label,disabled=disabled,style=discord.ButtonStyle.secondary);self.cog=cog;self.page=page
    async def callback(self,interaction):
        embed,view=self.cog.command_directory(interaction.user.id,self.page)
        await interaction.response.edit_message(embed=embed,view=view)

class CommandDirectoryView(discord.ui.View):
    def __init__(self,cog,user_id,page,pages):
        super().__init__(timeout=180);self.user_id=user_id
        self.add_item(CommandDirectoryPage(cog,page-1,'Previous',page==0));self.add_item(CommandDirectoryPage(cog,page+1,'Next',page==pages-1))
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message('This command guide belongs to another trainer.',ephemeral=True);return False


class JourneySelect(discord.ui.Select):
    def __init__(self, kind, options, placeholder):
        super().__init__(options=options, placeholder=placeholder)
        self.kind = kind

    async def callback(self, interaction):
        await self.view.change(interaction, self.kind, self.values[0])


class TravelButton(discord.ui.Button):
    def __init__(self, region):
        super().__init__(label=f"Enter {region.title()}", style=discord.ButtonStyle.success)
        self.region = region

    async def callback(self, interaction):
        await self.view.change(interaction, "region", self.region)


class GymChallengeView(discord.ui.View):
    def __init__(self, cog, user_id, leader, conf=None):
        super().__init__(timeout=180)
        self.cog = cog
        self.user_id = user_id
        if leader:
            self.challenge.label = f"Challenge {leader}"[:80]
        else:
            self.remove_item(self.challenge)
        if conf is None:
            return
        self.region = gym_region(conf)
        regions = [key for key in REGION_GYMS if campaign_unlocked(conf, key)]
        index = regions.index(self.region)
        if index + 1 < len(regions):
            self.add_item(TravelButton(regions[index + 1]))
        if len(regions) > 1:
            options = [discord.SelectOption(label=key.title(), value=key, default=key == self.region) for key in regions]
            self.add_item(JourneySelect("region", options, "Travel to an unlocked region"))
        saved = conf.get("wild_areas", {}).get(self.region)
        areas = unlocked_areas(conf)
        options = [discord.SelectOption(label="Follow newest unlocked area", value="auto", default=saved not in {a.name for a in areas})]
        options.extend(discord.SelectOption(label=f"{a.name} · Lv. {a.low}–{a.high}", value=a.name, default=saved == a.name) for a in areas)
        self.add_item(JourneySelect("area", options, "Choose a wild encounter area"))

    async def change(self, interaction, kind, value):
        await self.cog.change_journey(interaction, self.region, kind, value)

    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This Gym challenge belongs to another trainer.",ephemeral=True);return False

    @discord.ui.button(label="Challenge Gym Leader",emoji="⚔️",style=discord.ButtonStyle.danger)
    async def challenge(self,interaction,button):await self.cog.gym_challenge_interaction(interaction)


class ReleasePokemonView(discord.ui.View):
    def __init__(self,cog,user_id,identity,name,source_message=None,page=None,sort="name_asc"):
        super().__init__(timeout=120);self.cog=cog;self.user_id=user_id;self.identity=identity;self.name=name;self.source_message=source_message;self.page=page;self.sort=sort
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This release confirmation belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Release Pokemon",emoji="🕊️",style=discord.ButtonStyle.danger)
    async def confirm(self,interaction,button):
        if self.page is None:await self.cog.release_collection_pokemon(interaction,self.identity,self.name,self.source_message)
        else:await self.cog.release_collection_pokemon(interaction,self.identity,self.name,self.source_message,page=self.page,sort=self.sort)
    @discord.ui.button(label="Keep Pokemon",style=discord.ButtonStyle.secondary)
    async def cancel(self,interaction,button):
        if self.page is None:await interaction.response.edit_message(content=f"**{self.name}** was kept.",view=None)
        else:await self.cog.refresh_collection_panel(interaction,self.page,self.sort,f"**{self.name}** was kept.")


class TradeCollectionView(discord.ui.View):
    def __init__(self,cog,user_id,trainer,page,pages):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.trainer=trainer;self.page=page;self.pages=pages
        self.previous.disabled=page<=1;self.next.disabled=page>=pages

    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This trade browser belongs to another trainer.",ephemeral=True);return False

    async def show(self,interaction,page):
        embed,files,page,pages,items=await self.cog.rendered_collection(self.trainer,page,manage=False)
        await interaction.response.edit_message(embed=embed,attachments=files,view=TradeCollectionView(self.cog,self.user_id,self.trainer,page,pages))

    @discord.ui.button(label="Previous",emoji="◀️",style=discord.ButtonStyle.secondary)
    async def previous(self,interaction,button):await self.show(interaction,self.page-1)

    @discord.ui.button(label="Next",emoji="▶️",style=discord.ButtonStyle.secondary)
    async def next(self,interaction,button):await self.show(interaction,self.page+1)


class TradeView(discord.ui.View):
    def __init__(self,cog,trade_id,offerer_id,recipient_id):
        super().__init__(timeout=None);self.cog=cog;self.trade_id=trade_id;self.offerer_id=offerer_id;self.recipient_id=recipient_id
        self.accept.custom_id=f"pokemon:trade:{trade_id}:accept";self.decline.custom_id=f"pokemon:trade:{trade_id}:decline"

    async def interaction_check(self,interaction):
        if interaction.user.id in {self.offerer_id,self.recipient_id}:return True
        await interaction.response.send_message("This trade belongs to two other trainers.",ephemeral=True);return False

    @discord.ui.button(label="Accept Trade",emoji="✅",style=discord.ButtonStyle.success,custom_id="pokemon:trade:accept")
    async def accept(self,interaction,button):
        if interaction.user.id!=self.recipient_id:
            await interaction.response.send_message("Only the receiving trainer can accept this trade.",ephemeral=True);return
        await self.cog.accept_trade(interaction,self.trade_id)

    @discord.ui.button(label="Decline / Cancel",emoji="✖️",style=discord.ButtonStyle.danger,custom_id="pokemon:trade:decline")
    async def decline(self,interaction,button):await self.cog.cancel_trade(interaction,self.trade_id)


class TradePokemonSelect(discord.ui.Select):
    def __init__(self,view,items):
        options=[]
        for number,item in items:
            name=item.get("nickname") or SPECIES[item["species_id"]].name
            shiny="Shiny " if item.get("shiny") else ""
            options.append(discord.SelectOption(label=f"{number}. {shiny}{name} · Lv.{item['level']}"[:100],value=item["instance_id"]))
        super().__init__(placeholder="Choose the Pokemon you will offer…",options=options,row=0)
        self.browser=view
    async def callback(self,interaction):await self.browser.cog.select_lobby_pokemon(interaction,self.browser.trade_id,self.values[0])


class TradeSelectionView(discord.ui.View):
    def __init__(self,cog,trade_id,user_id,page,pages,items):
        super().__init__(timeout=180);self.cog=cog;self.trade_id=trade_id;self.user_id=user_id;self.page=page;self.pages=pages
        if items:self.add_item(TradePokemonSelect(self,items))
        self.previous.disabled=page<=1;self.next.disabled=page>=pages
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This trade selection belongs to another trainer.",ephemeral=True);return False
    async def show(self,interaction,page):await self.cog.show_lobby_collection(interaction,self.trade_id,page,edit=True)
    @discord.ui.button(label="Previous",emoji="◀️",style=discord.ButtonStyle.secondary,row=1)
    async def previous(self,interaction,button):await self.show(interaction,self.page-1)
    @discord.ui.button(label="Next",emoji="▶️",style=discord.ButtonStyle.secondary,row=1)
    async def next(self,interaction,button):await self.show(interaction,self.page+1)


class TradeLobbyView(discord.ui.View):
    def __init__(self,cog,trade_id,record):
        super().__init__(timeout=None);self.cog=cog;self.trade_id=trade_id
        joined=bool(record.get("recipient_id"));both_locked=bool(record.get("offerer_locked") and record.get("recipient_locked"))
        self.join.disabled=joined;self.choose.disabled=not joined or both_locked
        self.offerer_lock.disabled=not joined or not record.get("offered_id");self.recipient_lock.disabled=not joined or not record.get("requested_id")
        self.offerer_lock.label=("Unlock" if record.get("offerer_locked") else "Lock")+" Trainer 1"
        self.recipient_lock.label=("Unlock" if record.get("recipient_locked") else "Lock")+" Trainer 2"
        self.final_accept.disabled=not both_locked
        for item,action in ((self.join,"join"),(self.choose,"choose"),(self.offerer_lock,"offerer-lock"),(self.recipient_lock,"recipient-lock"),(self.final_accept,"final"),(self.cancel,"cancel")):
            item.custom_id=f"pokemon:trade-lobby:{trade_id}:{action}"
    @discord.ui.button(label="Join Trade",emoji="🤝",style=discord.ButtonStyle.primary,row=0)
    async def join(self,interaction,button):await self.cog.join_trade_lobby(interaction,self.trade_id)
    @discord.ui.button(label="Choose Pokemon",emoji="📦",style=discord.ButtonStyle.secondary,row=0)
    async def choose(self,interaction,button):await self.cog.show_lobby_collection(interaction,self.trade_id,1)
    @discord.ui.button(label="Lock Trainer 1",emoji="🔒",style=discord.ButtonStyle.secondary,row=1)
    async def offerer_lock(self,interaction,button):await self.cog.toggle_trade_lock(interaction,self.trade_id,"offerer")
    @discord.ui.button(label="Lock Trainer 2",emoji="🔒",style=discord.ButtonStyle.secondary,row=1)
    async def recipient_lock(self,interaction,button):await self.cog.toggle_trade_lock(interaction,self.trade_id,"recipient")
    @discord.ui.button(label="Final Accept",emoji="✅",style=discord.ButtonStyle.success,row=2)
    async def final_accept(self,interaction,button):await self.cog.final_accept_lobby(interaction,self.trade_id)
    @discord.ui.button(label="Cancel Trade",emoji="✖️",style=discord.ButtonStyle.danger,row=2)
    async def cancel(self,interaction,button):await self.cog.cancel_trade(interaction,self.trade_id)


class MartItemButton(discord.ui.Button):
    def __init__(self,cog,user_id,key,label,row):
        super().__init__(label=label,style=discord.ButtonStyle.primary,row=row)
        self.cog=cog;self.user_id=user_id;self.key=key
    async def callback(self,interaction):
        await self.cog.mart_button_purchase(interaction,self.key,page=getattr(self,"page",0))

class MartDepartmentSelect(discord.ui.Select):
    def __init__(self,cog,department):
        super().__init__(placeholder='Choose a department',options=[discord.SelectOption(label=label,value=key,default=key==department) for key,label in MART_DEPARTMENTS.items()],row=0)
        self.cog=cog
    async def callback(self,interaction):await self.cog.show_mart(interaction,department=self.values[0])

class MartBuySelect(discord.ui.Select):
    def __init__(self,cog,items,selected_key=None):
        options=[discord.SelectOption(label=label[:100],value=key,default=key==selected_key) for key,label in items]
        super().__init__(placeholder='Choose an item...',options=options or [discord.SelectOption(label='No matching items',value='none')],disabled=not options,row=1)
        self.cog=cog
    async def callback(self,interaction):
        key=self.values[0]
        if key not in self.view.item_keys:return
        self.view.selected_key=key
        for option in self.options:option.default=option.value==key
        self.view.buy_button.disabled=False
        await interaction.response.edit_message(content='Item selected. Press **Buy** to purchase one.',view=self.view)

class MartBuyButton(discord.ui.Button):
    def __init__(self,cog):
        super().__init__(label='Buy',style=discord.ButtonStyle.success,row=2,disabled=True);self.cog=cog
    async def callback(self,interaction):
        key=self.view.selected_key
        if key is None:
            await interaction.response.send_message('Choose an item first.',ephemeral=True);return
        await self.cog.mart_button_purchase(interaction,key,page=self.view.page,department=self.view.department,query=self.view.query)

class MartPageButton(discord.ui.Button):
    def __init__(self,cog,page,department,query,label,disabled):
        super().__init__(label=label,style=discord.ButtonStyle.secondary,row=2,disabled=disabled)
        self.cog=cog;self.page=page;self.department=department;self.query=query
    async def callback(self,interaction):await self.cog.show_mart(interaction,department=self.department,page=self.page,query=self.query)

class MartView(discord.ui.View):
    def __init__(self,cog,user_id,items,page=0,pages=1,department='supplies',query='',selected_key=None):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id
        self.page=page;self.department=department;self.query=query;self.item_keys={key for key,_ in items}
        self.selected_key=selected_key if selected_key in self.item_keys else None
        self.add_item(MartDepartmentSelect(cog,department));self.add_item(MartBuySelect(cog,items,self.selected_key))
        if pages>1:self.add_item(MartPageButton(cog,page-1,department,query,'Previous',page==0))
        self.buy_button=MartBuyButton(cog);self.buy_button.disabled=self.selected_key is None;self.add_item(self.buy_button)
        if pages>1:self.add_item(MartPageButton(cog,page+1,department,query,'Next',page>=pages-1))
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message('This Poke Mart belongs to another trainer.',ephemeral=True);return False

class FieldMedicineButton(discord.ui.Button):
    def __init__(self,cog,user_id,item_key,label,emoji,count):
        super().__init__(label=f"{label} x{count}",emoji=emoji,style=discord.ButtonStyle.success,disabled=count<1)
        self.cog=cog;self.user_id=user_id;self.item_key=item_key
    async def callback(self,interaction):await self.cog.open_field_medicine(interaction,self.item_key)

class FieldStoneButton(discord.ui.Button):
    EMOJIS={"fire_stone":"🔥","water_stone":"💧","thunder_stone":"⚡","leaf_stone":"🍃","moon_stone":"🌙","sun_stone":"☀️","dawn_stone":"🌅","dusk_stone":"🌆","shiny_stone":"✨"}
    def __init__(self,cog,user_id,item_key,label,count):
        super().__init__(label=f"{label} x{count}",emoji=self.EMOJIS[item_key],style=discord.ButtonStyle.primary,disabled=count<1,row=1 if item_key in ("fire_stone","water_stone","thunder_stone","leaf_stone","moon_stone") else 2)
        self.cog=cog;self.user_id=user_id;self.item_key=item_key
    async def callback(self,interaction):await self.cog.open_field_stone(interaction,self.item_key)

class HeldItemButton(discord.ui.Button):
    def __init__(self,cog,key,label,count):
        super().__init__(label=label if count is None else f"{label} x{count}",style=discord.ButtonStyle.secondary,row=4 if key is None else 3,disabled=count==0)
        self.cog=cog;self.item_key=key
    async def callback(self,interaction):await self.cog.open_held_item(interaction,self.item_key)

class HeldItemSelect(discord.ui.Select):
    def __init__(self,cog,key,targets):
        options=[discord.SelectOption(label=f"{slot}. {name}",value=identity,description=f"Currently holds {HELD_ITEMS.get(held,held or 'nothing')}") for slot,identity,name,held in targets]
        super().__init__(placeholder="Choose a party Pokemon...",options=options or [discord.SelectOption(label="No eligible party Pokemon",value="none")],disabled=not options)
        self.cog=cog;self.item_key=key
    async def callback(self,interaction):await self.cog.choose_held_item(interaction,self.item_key,self.values[0])

class HeldItemView(discord.ui.View):
    def __init__(self,cog,user_id,key,targets):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.add_item(HeldItemSelect(cog,key,targets))
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This Bag belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Back to Bag",style=discord.ButtonStyle.secondary,row=1)
    async def back(self,interaction,button):await self.cog.show_field_bag(interaction)

class InventoryPageButton(discord.ui.Button):
    def __init__(self,cog,page,mode,disabled):
        super().__init__(label="Previous" if page<0 else "Browse",style=discord.ButtonStyle.secondary,row=4,disabled=disabled)
        self.cog=cog;self.page=page;self.mode=mode
    async def callback(self,interaction):
        if self.mode=="bag":await self.cog.show_field_bag(interaction,page=self.page)
        else:
            embed,files,view=await self.cog.rendered_mart(interaction.user,interaction.guild,page=self.page)
            await interaction.response.edit_message(content=None,embed=embed,attachments=files,view=view)

class InventoryHeldSelect(discord.ui.Select):
    def __init__(self,cog,keys,items):
        options=[discord.SelectOption(label=f"{HELD_ITEMS[key]} x{int(items.get(key,0))}",value=key) for key in keys]
        super().__init__(placeholder="Give a held item...",options=options,row=3)
        self.cog=cog
    async def callback(self,interaction):await self.cog.open_held_item(interaction,self.values[0])

class FieldBagView(discord.ui.View):
    def __init__(self,cog,user_id,conf,page=0):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;items=conf.get("items",{})
        from .pokemon import bag_entries
        entries,page,pages=bag_entries(conf,page);keys=[key for key,_,_ in entries]
        for key,label,emoji in (("potion","Potion","🧪"),("revive","Revive","✨")):
            if key in keys:self.add_item(FieldMedicineButton(cog,user_id,key,label,emoji,int(items.get(key,0))))
        for key in STONE_EVOLUTIONS:
            if key in keys:self.add_item(FieldStoneButton(cog,user_id,key,key.replace("_"," ").title(),int(items.get(key,0))))
        held=[key for key in keys if key in HELD_ITEMS]
        if len(held)>5:self.add_item(InventoryHeldSelect(cog,held,items))
        else:
            for key in held:self.add_item(HeldItemButton(cog,key,HELD_ITEMS[key],int(items.get(key,0))))
        if pages>1:
            previous=InventoryPageButton(cog,page-1,"bag",page==0);previous.label="Previous";self.add_item(previous)
            following=InventoryPageButton(cog,page+1,"bag",page>=pages-1);following.label="Next";self.add_item(following)
        take=HeldItemButton(cog,None,"Take held item",None)
        take.disabled=not any(raw.get("held_item") and raw.get("instance_id") in conf.get("party",[]) for raw in conf.get("collection",[]))
        self.add_item(take)
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This Poke Bag belongs to another trainer.",ephemeral=True);return False

class FieldMedicineSelect(discord.ui.Select):
    def __init__(self,cog,user_id,item_key,targets):
        options=[discord.SelectOption(label=f"{slot}. {name} · Lv.{level}",value=identity,description=f"HP {current}/{maximum}") for slot,identity,name,level,current,maximum in targets]
        available=bool(options)
        if not options:options=[discord.SelectOption(label="No eligible party Pokemon",value="none")]
        super().__init__(placeholder=f"Choose a Pokemon for {item_key.title()}...",options=options,disabled=not available,row=0)
        self.cog=cog;self.user_id=user_id;self.item_key=item_key
    async def callback(self,interaction):await self.cog.use_field_medicine_interaction(interaction,self.item_key,self.values[0])

class FieldMedicineView(discord.ui.View):
    def __init__(self,cog,user_id,item_key,targets):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.add_item(FieldMedicineSelect(cog,user_id,item_key,targets))
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This Poke Bag belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Back to Bag",style=discord.ButtonStyle.secondary,row=1)
    async def back(self,interaction,button):await self.cog.show_field_bag(interaction)

class FieldStoneSelect(discord.ui.Select):
    def __init__(self,cog,user_id,item_key,targets):
        options=[discord.SelectOption(label=f"{slot}. {name} · Lv.{level}",value=identity,description=f"Evolves into {target}") for slot,identity,name,level,target in targets]
        available=bool(options)
        if not options:options=[discord.SelectOption(label="No eligible party Pokemon",value="none")]
        super().__init__(placeholder=f"Choose a Pokemon for {item_key.replace('_',' ').title()}...",options=options,disabled=not available,row=0)
        self.cog=cog;self.user_id=user_id;self.item_key=item_key
    async def callback(self,interaction):await self.cog.use_field_stone_interaction(interaction,self.item_key,self.values[0])

class FieldStoneView(discord.ui.View):
    def __init__(self,cog,user_id,item_key,targets):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.add_item(FieldStoneSelect(cog,user_id,item_key,targets))
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This Poke Bag belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Back to Bag",style=discord.ButtonStyle.secondary,row=1)
    async def back(self,interaction,button):await self.cog.show_field_bag(interaction)

class FieldEvolutionResultView(discord.ui.View):
    def __init__(self,cog,user_id):super().__init__(timeout=180);self.cog=cog;self.user_id=user_id
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This evolution belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Back to Bag",emoji="🎒",style=discord.ButtonStyle.secondary)
    async def back(self,interaction,button):await self.cog.show_field_bag(interaction)

class CollectionPokemonSelect(discord.ui.Select):
    def __init__(self,cog,user_id,items):
        options=[]
        for number,item in items:
            species=SPECIES[item["species_id"]];name=item.get("nickname") or species.name
            party=f" · P{item['party_slot']}" if item.get("party_slot") else ""
            options.append(discord.SelectOption(label=f"{number}. {name} · Lv.{item['level']}{party}",value=item["instance_id"]))
        super().__init__(placeholder="Select a Pokemon to manage…",options=options,row=0)
        self.cog=cog;self.user_id=user_id
    async def callback(self,interaction):
        await self.cog.collection_party_choice(interaction,self.values[0],page=self.view.page,sort=self.view.sort)

class CollectionSortSelect(discord.ui.Select):
    OPTIONS=(("A–Z","name_asc"),("Z–A","name_desc"),("Highest level","level_desc"),("Lowest level","level_asc"))
    def __init__(self,view,sort):
        options=[discord.SelectOption(label=label,value=value,default=value==sort) for label,value in self.OPTIONS]
        super().__init__(placeholder="Sort collection…",options=options,row=1)
        self.browser=view
    async def callback(self,interaction):
        await self.browser.refresh(interaction,1,self.values[0])

class CollectionBrowserView(discord.ui.View):
    def __init__(self,cog,user_id,page,pages,items,sort="name_asc"):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.page=page;self.pages=pages;self.sort=sort
        if items:self.add_item(CollectionPokemonSelect(cog,user_id,items))
        self.add_item(CollectionSortSelect(self,sort))
        self.previous.disabled=page<=1;self.next.disabled=page>=pages
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This collection belongs to another trainer.",ephemeral=True);return False
    async def refresh(self,interaction,page,sort=None):
        sort=sort or self.sort
        embed,files,page,pages,items=await self.cog.rendered_collection(interaction.user,page,sort=sort)
        await interaction.response.edit_message(content=None,embed=embed,attachments=files,view=CollectionBrowserView(self.cog,self.user_id,page,pages,items,sort))
    @discord.ui.button(label="Previous",style=discord.ButtonStyle.secondary,row=2)
    async def previous(self,interaction,button):await self.refresh(interaction,self.page-1)
    @discord.ui.button(label="Next",style=discord.ButtonStyle.secondary,row=2)
    async def next(self,interaction,button):await self.refresh(interaction,self.page+1)
    @discord.ui.button(label="Done",style=discord.ButtonStyle.secondary,row=2)
    async def done(self,interaction,button):
        await interaction.response.edit_message(content="Collection closed.",embed=None,attachments=[],view=None)
        self.stop()

class CollectionReturnView(discord.ui.View):
    def __init__(self,cog,user_id,page,sort):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.page=page;self.sort=sort
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This collection belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Back to collection",style=discord.ButtonStyle.secondary)
    async def back(self,interaction,button):
        await self.cog.refresh_collection_panel(interaction,self.page,self.sort)

class PartyPlacementButton(discord.ui.Button):
    def __init__(self,cog,user_id,identity,target,label,row,source_message=None,page=1,sort="name_asc",inline=False):
        super().__init__(label=label,style=discord.ButtonStyle.success if target is None else discord.ButtonStyle.primary,row=row)
        self.cog=cog;self.user_id=user_id;self.identity=identity;self.target=target;self.source_message=source_message;self.page=page;self.sort=sort;self.inline=inline
    async def callback(self,interaction):
        await self.cog.place_collection_pokemon(interaction,self.identity,self.target,self.source_message,page=self.page,sort=self.sort,inline=self.inline)

class PartyPlacementView(discord.ui.View):
    def __init__(self,cog,user_id,identity,party,owned,source_message=None,page=1,sort="name_asc",inline=False):
        super().__init__(timeout=120);self.user_id=user_id;self.page=page;self.sort=sort;self.inline=inline
        moving=identity in party
        if not moving and len(party)<6:self.add_item(PartyPlacementButton(cog,user_id,identity,None,"Add to open slot",0,source_message,page,sort,inline))
        for index,target in enumerate(party):
            raw=owned.get(target);name=(raw.get("nickname") or SPECIES[raw["species_id"]].name) if raw else "Empty";level=f" · Lv.{raw['level']}" if raw else ""
            if target==identity:continue
            action="Move to" if moving else "Replace"
            label=f"{action} {index+1}: {name}{level}"
            self.add_item(PartyPlacementButton(cog,user_id,identity,target,label[:80],1+index//3,source_message,page,sort,inline))
        release=discord.ui.Button(label="Remove from party to release" if moving else "Release Pokemon",emoji="🕊️",style=discord.ButtonStyle.danger,row=4,disabled=moving)
        release.callback=self.release
        self.add_item(release)
        self.cog=cog;self.identity=identity;self.source_message=source_message
        if inline:
            back=discord.ui.Button(label="Back to collection",style=discord.ButtonStyle.secondary,row=3)
            back.callback=self.back;self.add_item(back)
    async def back(self,interaction):
        await self.cog.refresh_collection_panel(interaction,self.page,self.sort)
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This party choice belongs to another trainer.",ephemeral=True);return False
    async def release(self,interaction):
        await self.cog.begin_collection_release(interaction,self.identity,self.source_message,page=self.page if self.inline else None,sort=self.sort)


class MoveForgetSelect(discord.ui.Select):
    def __init__(self,cog,user_id,pokemon,new_move):
        options=[discord.SelectOption(label=f"Forget {MOVES[key].name}",value=key,description=f"Replace it with {MOVES[new_move].name}") for key in pokemon.moves]
        super().__init__(placeholder=f"Choose a move to forget for {MOVES[new_move].name}…",options=options,custom_id=f"pokemon:learn:{new_move}:replace")
        self.cog=cog;self.user_id=user_id;self.identity=pokemon.instance_id;self.new_move=new_move
    async def callback(self,interaction):await self.cog.resolve_move_choice(interaction,self.identity,self.new_move,self.values[0])

class MoveLearnView(discord.ui.View):
    def __init__(self,cog,user_id,pokemon,new_move):
        super().__init__(timeout=300);self.cog=cog;self.user_id=user_id;self.identity=pokemon.instance_id;self.new_move=new_move
        self.add_item(MoveForgetSelect(cog,user_id,pokemon,new_move))
        self.give_up.custom_id=f"pokemon:learn:{new_move}:cancel"
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This move choice belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Give up learning it",style=discord.ButtonStyle.secondary,row=1)
    async def give_up(self,interaction,button):await self.cog.resolve_move_choice(interaction,self.identity,self.new_move,None)

class EncounterView(discord.ui.View):
    def __init__(self, cog, encounter_id):
        super().__init__(timeout=None)
        self.cog = cog
        self.encounter_id = encounter_id
        self.claim.custom_id = f"pokemon:{encounter_id}:claim"

    @discord.ui.button(label="Encounter", emoji="⚔️", style=discord.ButtonStyle.success, custom_id="claim")
    async def claim(self, interaction, button):
        await self.cog.claim(interaction, self.encounter_id)


class LeagueChallengeView(discord.ui.View):
    def __init__(self,cog,user_id,route,leader,enabled=True):
        super().__init__(timeout=180);self.cog=cog;self.user_id=user_id;self.route=route
        self.challenge.label=f"Challenge {leader}";self.challenge.disabled=not enabled
    async def interaction_check(self,interaction):
        if interaction.user.id==self.user_id:return True
        await interaction.response.send_message("This League challenge belongs to another trainer.",ephemeral=True);return False
    @discord.ui.button(label="Challenge",style=discord.ButtonStyle.primary)
    async def challenge(self,interaction,button):await self.cog.league_challenge_interaction(interaction,self.route)

class BattleMenu(discord.ui.View):
    def __init__(self, cog, encounter_id):
        super().__init__(timeout=None)
        self.cog = cog
        self.encounter_id = encounter_id

    async def interaction_check(self, interaction):
        battle = self.cog.battles.get(self.encounter_id)
        if battle and battle.user_id == interaction.user.id:
            return True
        await interaction.response.send_message("This is not your encounter.", ephemeral=True)
        return False


class BattleView(BattleMenu):
    def __init__(self, cog, encounter_id):
        super().__init__(cog, encounter_id)
        battle=self.cog.battles.get(encounter_id)
        if battle and battle.needs_switch:
            self.fight.disabled=True;self.bag.disabled=True
        for item in self.children:
            item.custom_id = f"pokemon:{encounter_id}:root:{item.custom_id}"

    @discord.ui.button(label="Fight", emoji="⚔️", style=discord.ButtonStyle.danger, custom_id="fight")
    async def fight(self, interaction, button):
        await interaction.response.edit_message(view=FightView(self.cog, self.encounter_id))

    @discord.ui.button(label="Pokemon", emoji="🔄", style=discord.ButtonStyle.primary, custom_id="party")
    async def party(self, interaction, button):
        await interaction.response.edit_message(view=PartyView(self.cog, self.encounter_id))

    @discord.ui.button(label="Bag", emoji="🎒", style=discord.ButtonStyle.success, custom_id="bag")
    async def bag(self, interaction, button):
        await self.cog.open_battle_bag(interaction,self.encounter_id)

    @discord.ui.button(label="Run", style=discord.ButtonStyle.secondary, custom_id="run")
    async def run(self, interaction, button):
        await self.cog.battle_action(interaction, self.encounter_id, lambda battle: battle.run())


class MoveButton(discord.ui.Button):
    def __init__(self, cog, encounter_id, index, move_key, disabled):
        move = MOVES[move_key]
        battle = cog.battles[encounter_id]
        pp = battle.effect_pp(True).get(move_key, move.pp)
        super().__init__(
            label=f"{move.name} · {pp} PP",
            style=discord.ButtonStyle.danger,
            custom_id=f"pokemon:{encounter_id}:move:{index}",
            row=index // 2,
            disabled=disabled,
        )
        self.cog = cog
        self.encounter_id = encounter_id
        self.index = index

    async def callback(self, interaction):
        await self.cog.battle_action(
            interaction, self.encounter_id, lambda battle: battle.use_move(self.index)
        )


class FightView(BattleMenu):
    def __init__(self, cog, encounter_id):
        super().__init__(cog, encounter_id)
        battle = cog.battles.get(encounter_id)
        if battle:
            for index, move_key in enumerate(battle.effect_moves(True)[:4]):
                pp = battle.effect_pp(True).get(move_key, MOVES[move_key].pp)
                forced=battle.effect_forced_move(True)
                self.add_item(MoveButton(cog, encounter_id, index, move_key, (pp<=0 and move_key!=forced) or (forced is not None and move_key!=forced) or battle.effects.get("player",{}).get("disabled")==move_key or battle.gba_move_blocked(True,move_key)))
        self.add_item(BackButton(cog, encounter_id, row=2))


class PartyButton(discord.ui.Button):
    def __init__(self, cog, encounter_id, index, pokemon, hp, current):
        label = f"{index + 1}. {SPECIES[pokemon.species_id].name} · Lv. {pokemon.level} · {hp} HP"
        style = discord.ButtonStyle.primary
        if hp <= 0:
            label += " · Fainted"
            style = discord.ButtonStyle.danger
        elif current:
            label += " · Active"
            style = discord.ButtonStyle.secondary
        super().__init__(
            label=label,
            style=style,
            custom_id=f"pokemon:{encounter_id}:party:{index}",
            row=index // 2,
            disabled=current or hp <= 0,
        )
        self.cog = cog
        self.encounter_id = encounter_id
        self.index = index

    async def callback(self, interaction):
        await self.cog.battle_action(
            interaction, self.encounter_id, lambda battle: battle.switch_to(self.index)
        )


class PartyView(BattleMenu):
    def __init__(self, cog, encounter_id):
        super().__init__(cog, encounter_id)
        battle = cog.battles.get(encounter_id)
        if battle:
            for index, pokemon in enumerate(battle.party[:6]):
                current = pokemon.instance_id == battle.player.instance_id
                hp = battle.player_hp if current else battle.party_hp.get(pokemon.instance_id, 0)
                self.add_item(
                    PartyButton(
                        cog,
                        encounter_id,
                        index,
                        pokemon,
                        hp,
                        current,
                    )
                )
        self.add_item(BackButton(cog, encounter_id, row=3))


class MedicineSelect(discord.ui.Select):
    def __init__(self,cog,encounter_id,item_key,battle):
        options=[]
        for index,pokemon in enumerate(battle.party[:6]):
            hp=int(battle.party_hp.get(pokemon.instance_id,0));maximum=battle.max_hp(pokemon)
            eligible=(item_key=="potion" and 0<hp<maximum) or (item_key=="revive" and hp<=0)
            if eligible:options.append(discord.SelectOption(label=f"{index+1}. {SPECIES[pokemon.species_id].name}",value=str(index),description=f"HP {hp}/{maximum}"))
        available=bool(options)
        if not options:options=[discord.SelectOption(label="No eligible Pokemon",value="none")]
        super().__init__(placeholder=f"Choose a Pokemon for {item_key.title()}...",options=options,custom_id=f"pokemon:{encounter_id}:medicine:{item_key}",disabled=not available)
        self.cog=cog;self.encounter_id=encounter_id;self.item_key=item_key
    async def callback(self,interaction):
        await self.cog.use_battle_item(interaction,self.encounter_id,self.item_key,int(self.values[0]))

class MedicineView(BattleMenu):
    def __init__(self,cog,encounter_id,item_key):
        super().__init__(cog,encounter_id);battle=cog.battles.get(encounter_id)
        if battle:self.add_item(MedicineSelect(cog,encounter_id,item_key,battle))
        self.add_item(BackButton(cog,encounter_id,row=1))

class BagView(BattleMenu):
    def __init__(self,cog,encounter_id,inventory=None):
        super().__init__(cog,encounter_id)
        if inventory is not None:
            counts={"poke_ball":int(inventory.get("balls",0)),"great_ball":int(inventory.get("great_ball",0)),"ultra_ball":int(inventory.get("ultra_ball",0)),"potion":int(inventory.get("potion",0)),"revive":int(inventory.get("revive",0))}
            for button,key in ((self.ball,"poke_ball"),(self.great_ball,"great_ball"),(self.ultra_ball,"ultra_ball"),(self.potion,"potion"),(self.revive,"revive")):
                button.label=f"{button.label} x{counts[key]}";button.disabled=counts[key]<1
        self.ball.custom_id=f"pokemon:{encounter_id}:bag:ball";self.great_ball.custom_id=f"pokemon:{encounter_id}:bag:great";self.ultra_ball.custom_id=f"pokemon:{encounter_id}:bag:ultra";self.potion.custom_id=f"pokemon:{encounter_id}:bag:potion";self.revive.custom_id=f"pokemon:{encounter_id}:bag:revive";self.back.custom_id=f"pokemon:{encounter_id}:bag:back"
        battle=cog.battles.get(encounter_id)
        if battle and battle.battle_kind=="gym":
            for button in (self.ball,self.great_ball,self.ultra_ball):self.remove_item(button)

    @discord.ui.button(label="Poke Ball",emoji="🔴",style=discord.ButtonStyle.success,custom_id="ball",row=0)
    async def ball(self,interaction,button):await self.cog.throw_ball(interaction,self.encounter_id,"poke_ball")
    @discord.ui.button(label="Great Ball",emoji="🔵",style=discord.ButtonStyle.primary,custom_id="great",row=0)
    async def great_ball(self,interaction,button):await self.cog.throw_ball(interaction,self.encounter_id,"great_ball")
    @discord.ui.button(label="Ultra Ball",emoji="🟡",style=discord.ButtonStyle.primary,custom_id="ultra",row=0)
    async def ultra_ball(self,interaction,button):await self.cog.throw_ball(interaction,self.encounter_id,"ultra_ball")
    @discord.ui.button(label="Potion",emoji="🧪",style=discord.ButtonStyle.success,custom_id="potion",row=1)
    async def potion(self,interaction,button):await self.cog.open_battle_medicine(interaction,self.encounter_id,"potion")
    @discord.ui.button(label="Revive",emoji="✨",style=discord.ButtonStyle.success,custom_id="revive",row=1)
    async def revive(self,interaction,button):await self.cog.open_battle_medicine(interaction,self.encounter_id,"revive")
    @discord.ui.button(label="Back",style=discord.ButtonStyle.secondary,custom_id="back",row=1)
    async def back(self,interaction,button):await interaction.response.edit_message(view=BattleView(self.cog,self.encounter_id))

class BackButton(discord.ui.Button):
    def __init__(self, cog, encounter_id, row):
        super().__init__(
            label="Back",
            style=discord.ButtonStyle.secondary,
            custom_id=f"pokemon:{encounter_id}:back:{row}",
            row=row,
        )
        self.cog = cog
        self.encounter_id = encounter_id

    async def callback(self, interaction):
        await interaction.response.edit_message(view=BattleView(self.cog, self.encounter_id))
