"""Ordered campaigns and badge-based purchases independent of spawn generations."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from pokemon.gyms import REGION_GYMS,GYMS,gym_region,story_badges,campaign_unlocked,story_region
from pokemon.league import league_unlocked
from pokemon.pokemon import Pokemon,MART_ITEMS
from pokemon.models import OwnedPokemon
from pokemon.tests.test_cog import StoredSection,StoredValue

ORDER=tuple(REGION_GYMS)
KEYS=[g.key for gyms in REGION_GYMS.values() for g in gyms]

class StoryTests(unittest.TestCase):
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

    async def test_purchases_enforce_exact_thresholds_without_touching_locked_inventory_or_bank(self):
        for key,required in [('revive',3)]:
            for count in (required-1,required):
                cog,section,user,guild=self.fixture(KEYS[:count]);before=copy.deepcopy(section.value)
                with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.can_spend',AsyncMock(return_value=True)),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()) as withdraw,patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)):
                    success,message=await cog.purchase_mart_item(user,guild,key,2)
                self.assertEqual(success,count>=required,(key,count,message))
                if count<required:withdraw.assert_not_awaited();self.assertEqual(section.value,before)
                else:withdraw.assert_awaited_once_with(user,MART_ITEMS[key][2]*2)

    async def test_basic_supplies_and_other_departments_are_always_available(self):
        for key in ('poke_ball','great_ball','ultra_ball','potion','moon_stone','metal_coat','tm_thunderbolt'):
            cog,section,user,guild=self.fixture()
            with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.can_spend',AsyncMock(return_value=True)),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()) as withdraw,patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)):
                success,_=await cog.purchase_mart_item(user,guild,key,1)
            self.assertTrue(success,key);withdraw.assert_awaited_once_with(user,MART_ITEMS[key][2])

    async def test_shop_hides_locked_supplies_and_shows_next_unlock(self):
        from pokemon.renderer import RenderError
        for count,expected,next_name in [(0,{'poke_ball','great_ball','ultra_ball','potion'},'Revive'),(1,{'poke_ball','great_ball','ultra_ball','potion'},'Revive'),(3,{'poke_ball','potion','great_ball','revive','ultra_ball'},'All basic')]:
            cog,section,user,guild=self.fixture(KEYS[:count]);cog.renderer=SimpleNamespace(mart_card=AsyncMock(side_effect=RenderError('offline')))
            with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)),patch('pokemon.pokemon.bank.is_global',AsyncMock(return_value=False)):
                embed,files,view=await cog.rendered_mart(user,guild,selected_key='ultra_ball')
            self.assertEqual(view.item_keys,expected);self.assertIn(next_name,embed.fields[0].value)
            self.assertFalse(view.buy_button.disabled)

    async def test_existing_future_campaign_selection_cannot_start_a_later_gym(self):
        from pokemon.tests import test_league as league_tests
        cog,section,user,guild,channel,send=league_tests.LeagueFlowTests().fixture()
        section.value['badges']=KEYS[32:34];section.value['gym_region']='unova'
        self.assertTrue(await cog.start_gym_challenge(user,guild,channel,send))
        current=next(iter(cog.battles.values()));self.assertEqual(current.gym_key,'boulder')
        self.assertEqual(section.value['badges'],KEYS[32:34]);self.assertEqual(section.value['gym_region'],'unova')

    async def test_stale_buy_rechecks_progress_and_another_server_uses_the_same_unlocks(self):
        cog,section,user,guild=self.fixture(KEYS[:3]);before=copy.deepcopy(section.value)
        section.value['badges']=[]
        interaction=SimpleNamespace(user=user,guild=guild,response=SimpleNamespace(defer=AsyncMock()),followup=SimpleNamespace(send=AsyncMock()),edit_original_response=AsyncMock())
        with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()) as withdraw:
            await cog.mart_button_purchase(interaction,'revive')
        withdraw.assert_not_awaited();self.assertIn('unlocks at 3',interaction.followup.send.await_args.args[0]);self.assertEqual(section.value['items'],before['items'])
        section.value['badges']=[]
        for other_guild in (guild,SimpleNamespace(id=43)):
            with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.can_spend',AsyncMock(return_value=True)),patch('pokemon.pokemon.bank.withdraw_credits',AsyncMock()),patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)):
                success,_=await cog.purchase_mart_item(user,other_guild,'ultra_ball',1)
            self.assertTrue(success)
