"""Ordered campaigns and badge-based purchases independent of spawn generations."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from pokemon.gyms import REGION_GYMS,GYMS,gym_region,story_badges,campaign_unlocked,story_region
from pokemon.league import league_unlocked
from pokemon.pokemon import Pokemon,MART_ITEMS,bag_entries
from pokemon.navigation import MART_STOCK, mart_catalog
from pokemon.models import OwnedPokemon
from pokemon.tests.test_cog import StoredSection,StoredValue

ORDER=tuple(REGION_GYMS)
KEYS=[g.key for gyms in REGION_GYMS.values() for g in gyms]

class StoryTests(unittest.TestCase):
    def test_catalog_tracks_ordered_story_progress(self):
        keys = [key for group in MART_STOCK.values() for key in group]
        self.assertCountEqual(keys, list(MART_ITEMS))
        self.assertEqual(tuple(MART_STOCK), ORDER)
        for count in range(41):
            conf = {"badges": KEYS[:count], "gym_region": "kanto"}
            stock = mart_catalog(MART_ITEMS, story_region(conf))
            self.assertEqual(set(stock), {key for r in ORDER[:1+count//8] for key in MART_STOCK[r]})
        legacy = {"badges": [*KEYS[:7], *KEYS[8:], "unknown", KEYS[0]], "gym_region": "unova"}
        self.assertEqual(set(mart_catalog(MART_ITEMS, story_region(legacy))), set(MART_STOCK["kanto"]))

    def test_regions_unlock_at_each_eight_badge_boundary(self):
        for n in range(41):
            conf={'badges':KEYS[:n]}
            self.assertEqual(story_badges(conf),KEYS[:n]);self.assertEqual(story_region(conf),ORDER[min(n//8,4)])
            for index,region in enumerate(ORDER):self.assertEqual(campaign_unlocked(conf,region),n>=index*8,(n,region))
        self.assertFalse(campaign_unlocked(conf,'kalos'))

    def test_duplicate_unknown_and_future_badges_never_skip_story(self):
        conf={'badges':['boulder','boulder','not_a_badge',*KEYS[2:]],'gym_region':'unova'};before=copy.deepcopy(conf)
        self.assertEqual(story_badges(conf),['boulder']);self.assertEqual(gym_region(conf),'kanto');self.assertEqual(conf,before)
        conf['badges'].append('cascade');self.assertEqual(len(story_badges(conf)),40);self.assertEqual(gym_region(conf),'unova')
        conf['gym_region']='kanto';self.assertEqual(gym_region(conf),'kanto')

    def test_new_johto_league_requires_kanto_but_existing_runs_can_finish(self):
        conf={'badges':KEYS[8:16]}
        self.assertFalse(league_unlocked(conf,'johto'))
        conf['league']={'johto':{'active':True}};self.assertTrue(league_unlocked(conf,'johto'))
        conf['league']['johto']['active']=False;conf['badges']=KEYS[:16];self.assertTrue(league_unlocked(conf,'johto'))

class StoryFlowTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self,badges=()):
        section=StoredSection({'badges':list(badges),'collection':[],'party':[],'balls':2,'items':{'ultra_ball':3},'starter_chosen':False})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.battles={}
        cog.config=SimpleNamespace(user=lambda user:section,mart_prices=StoredValue({}))
        user=SimpleNamespace(id=7,display_name='Trainer');guild=SimpleNamespace(id=42)
        return cog,section,user,guild

    async def test_all_fifteen_starters_begin_in_kanto_and_replay_is_safe(self):
        from pokemon.views import STARTERS
        for sid in STARTERS:
            cog,section,user,guild=self.fixture();owned=await cog.grant_starter(user,sid)
            self.assertEqual(owned.species_id,sid);self.assertEqual(section.value['gym_region'],'kanto')
            self.assertEqual(section.value['starter_species'],sid);before=copy.deepcopy(section.value)
            self.assertIsNone(await cog.grant_starter(user,sid));self.assertEqual(section.value,before)

    async def test_future_region_command_preserves_profile_and_unlocked_regions_work(self):
        cog,section,user,guild=self.fixture();ctx=SimpleNamespace(author=user,send=AsyncMock())
        before=copy.deepcopy(section.value)
        await Pokemon.gym_region_command.callback(cog,ctx,'unova');self.assertEqual(section.value,before);self.assertIn('Kanto',ctx.send.await_args.args[0])
        section.value['badges']=KEYS[:8]
        await Pokemon.gym_region_command.callback(cog,ctx,'johto');self.assertEqual(section.value['gym_region'],'johto')
        await Pokemon.gym_region_command.callback(cog,ctx,'hoenn');self.assertEqual(section.value['gym_region'],'johto');self.assertIn('Johto',ctx.send.await_args.args[0])

    async def test_revives_are_credit_purchasable_at_zero_badges_for_single_and_bulk_orders(self):
        for count in (0,2,3):
            for quantity in (1,2):
                cog,section,user,guild=self.fixture(KEYS[:count])
                with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.can_spend',AsyncMock(return_value=True)),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()) as withdraw,patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)):
                    success,message=await cog.purchase_mart_item(user,guild,'revive',quantity)
                self.assertTrue(success,message);withdraw.assert_awaited_once_with(user,MART_ITEMS['revive'][2]*quantity)
                self.assertEqual(section.value['items']['revive'],quantity)

    async def test_basic_supplies_and_kanto_items_are_always_available(self):
        for key in ('poke_ball','great_ball','ultra_ball','potion','revive','moon_stone','tm_thunderbolt'):
            cog,section,user,guild=self.fixture()
            with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.can_spend',AsyncMock(return_value=True)),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()) as withdraw,patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)):
                success,_=await cog.purchase_mart_item(user,guild,key,1)
            self.assertTrue(success,key);withdraw.assert_awaited_once_with(user,MART_ITEMS[key][2])

    async def test_regional_purchases_recheck_before_charging_and_preserve_owned_items(self):
        for count, key, region in ((8,"metal_coat","Johto"), (16,"oran_berry","Hoenn"),
                                   (24,"dawn_stone","Sinnoh"), (32,"prism_scale","Unova")):
            cog,section,user,guild=self.fixture(KEYS[:count-1])
            section.value.update(gym_region="kanto", pay_day_credit=20)
            section.value["items"][key]=1
            before=copy.deepcopy(section.value)
            self.assertIn(key, [item[0] for item in bag_entries(before)[0]])
            with patch("pokemon.pokemon.bank") as bank:
                bank.get_currency_name=AsyncMock(return_value="Credits")
                bank.get_balance=AsyncMock(return_value=5000)
                bank.can_spend=AsyncMock(return_value=True)
                bank.withdraw_credits=AsyncMock()
                success,message=await cog.purchase_mart_item(user,guild,key,2)
                self.assertFalse(success)
                self.assertIn(region,message)
                interaction=SimpleNamespace(user=user,guild=guild,response=SimpleNamespace(defer=AsyncMock()),
                                            followup=SimpleNamespace(send=AsyncMock()))
                await cog.mart_button_purchase(interaction,key)
                interaction.followup.send.assert_awaited_once()
                bank.can_spend.assert_not_awaited()
                bank.withdraw_credits.assert_not_awaited()
                self.assertEqual(section.value,before)
                section.value["badges"]=KEYS[:count]
                success,message=await cog.purchase_mart_item(user,guild,key,2)
                self.assertTrue(success,message)
                bank.withdraw_credits.assert_awaited_once_with(user,2*MART_ITEMS[key][2]-20)
                self.assertEqual(section.value["items"][key],3)

    async def test_browse_filters_department_search_art_and_choices_before_pagination(self):
        from pokemon.renderer import RenderError
        cog,section,user,guild=self.fixture(KEYS[:7])
        cog.renderer=SimpleNamespace(mart_card=AsyncMock(side_effect=RenderError("offline")))
        with patch("pokemon.pokemon.bank") as bank:
            bank.get_currency_name=AsyncMock(return_value="Credits")
            bank.get_balance=AsyncMock(return_value=5000)
            bank.is_global=AsyncMock(return_value=False)
            embed,_,view=await cog.rendered_mart(user,guild,999,"evolution",selected_key="sun_stone")
            self.assertEqual(view.page,0)
            self.assertEqual(view.item_keys,{"moon_stone","leaf_stone","fire_stone","thunder_stone","water_stone"})
            self.assertEqual(view.item_keys,{row[0] for row in cog.renderer.mart_card.await_args.args[0]})
            self.assertEqual({o.value for o in view.children[0].options},{"supplies","evolution","machines","tutors"})
            self.assertTrue(view.buy_button.disabled)
            embed,_,view=await cog.rendered_mart(user,guild,department="berries")
            self.assertIn("Hoenn",embed.description)
            self.assertFalse(view.item_keys)
            embed,_,view=await cog.rendered_mart(user,guild,department="machines",query="scald")
            self.assertFalse(view.item_keys)
            section.value["badges"]=KEYS[:32]
            embed,_,view=await cog.rendered_mart(user,guild,department="machines",query="scald")
            self.assertEqual(view.item_keys,{"tm_scald"})

    async def test_shop_has_all_basic_supplies_at_every_badge_count(self):
        from pokemon.renderer import RenderError
        for count in (0,1,3):
            cog,section,user,guild=self.fixture(KEYS[:count]);cog.renderer=SimpleNamespace(mart_card=AsyncMock(side_effect=RenderError('offline')))
            with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)),patch('pokemon.pokemon.bank.is_global',AsyncMock(return_value=False)):
                embed,files,view=await cog.rendered_mart(user,guild,selected_key='revive')
            self.assertEqual(view.item_keys,{'poke_ball','potion','great_ball','revive','ultra_ball'})
            self.assertFalse(view.buy_button.disabled);self.assertEqual(view.selected_key,'revive')
            self.assertFalse(any('unlock' in field.value.casefold() for field in embed.fields))

    async def test_existing_future_campaign_selection_cannot_start_a_later_gym(self):
        from pokemon.tests import test_league as league_tests
        cog,section,user,guild,channel,send=league_tests.LeagueFlowTests().fixture()
        section.value['badges']=KEYS[32:34];section.value['gym_region']='unova'
        self.assertTrue(await cog.start_gym_challenge(user,guild,channel,send))
        current=next(iter(cog.battles.values()));self.assertEqual(current.gym_key,'boulder')
        self.assertEqual(section.value['badges'],KEYS[32:34]);self.assertEqual(section.value['gym_region'],'unova')

    async def test_badge_or_server_changes_do_not_restrict_paid_supply_purchases(self):
        import discord
        from pokemon.views import MartView
        cog,section,user,guild=self.fixture(KEYS[:3]);section.value['badges']=[]
        interaction=SimpleNamespace(user=user,guild=guild,response=SimpleNamespace(defer=AsyncMock()),followup=SimpleNamespace(send=AsyncMock()),edit_original_response=AsyncMock())
        cog.rendered_mart=AsyncMock(return_value=(discord.Embed(title='Supplies'),[],MartView(cog,user.id,[('revive','Revive')],selected_key='revive')))
        with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.can_spend',AsyncMock(return_value=True)),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()) as withdraw,patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)):
            await cog.mart_button_purchase(interaction,'revive')
        withdraw.assert_awaited_once_with(user,MART_ITEMS['revive'][2]);self.assertEqual(section.value['items']['revive'],1)
        self.assertEqual(interaction.edit_original_response.await_args.kwargs['view'].selected_key,'revive')
        for other_guild in (guild,SimpleNamespace(id=43)):
            with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.can_spend',AsyncMock(return_value=True)),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()),patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)):
                success,_=await cog.purchase_mart_item(user,other_guild,'ultra_ball',1)
            self.assertTrue(success)
