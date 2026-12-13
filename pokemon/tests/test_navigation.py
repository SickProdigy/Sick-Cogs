"""Department inventories, purchase context, owner guards and regional menu pages."""
import asyncio
import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
import discord
from PIL import Image
from pokemon.navigation import MENU_PAGES,MART_DEPARTMENTS,mart_page,mart_department
from pokemon.pokemon import Pokemon,MART_ITEMS
from pokemon.views import MainMenuView,MartView,MartSearchModal
from pokemon.renderer import BattleRenderer,REGION_COVERS,RenderError
from pokemon.tests.test_cog import StoredSection

class NavigationDataTests(unittest.TestCase):
    def test_all_stock_is_discoverable_once_and_supplies_are_small(self):
        seen=[]
        for category in MART_DEPARTMENTS:
            _,_,_,pages,_=mart_page(MART_ITEMS,category)
            for page in range(pages):
                entries,department,actual,total,query=mart_page(MART_ITEMS,category,page)
                self.assertEqual((department,actual,total,query),(category,page,pages,''));self.assertLessEqual(len(entries),8)
                seen.extend(key for key,_ in entries)
        self.assertEqual(len(seen),len(set(seen)));self.assertEqual(set(seen),set(MART_ITEMS))
        supplies,_,page,pages,_=mart_page(MART_ITEMS)
        self.assertEqual((len(supplies),page,pages),(5,0,1))
        self.assertEqual(mart_page(MART_ITEMS,'machines',999,'THUNDERBOLT')[0],[('tm_thunderbolt','TM Thunderbolt')])
        self.assertEqual(mart_page(MART_ITEMS,'machines',999,'does not exist')[2:4],(0,1))
        self.assertEqual(mart_page(MART_ITEMS,'not a category')[1],'supplies')

    def test_regional_landscapes_stay_inside_the_art_panel(self):
        renderer=BattleRenderer(Path('/tmp/sgb-menu-boundary-tests'))
        for region in REGION_COVERS:
            with Image.open(renderer._main_menu_sync('Trainer',{'gym_region':region},None,None,'retro')) as image:
                self.assertEqual(image.getpixel((785,365)),image.getpixel((795,365)),region)

    def test_region_cover_pools_do_not_mix_campaigns(self):
        expected={'kanto':'Red Version','johto':'Gold Version','hoenn':'Ruby Version','sinnoh':'Diamond Version','unova':'Black Version'}
        for region,title in expected.items():self.assertIn(title,{entry[0] for entry in REGION_COVERS[region]})

class NavigationFlowTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        section=StoredSection({'menu_style':'retro','gym_region':'sinnoh','collection':[],'party':[]})
        cog=Pokemon.__new__(Pokemon);cog.locks={};cog.config=SimpleNamespace(user=lambda user:section,mart_prices=AsyncMock(return_value={}))
        user=SimpleNamespace(id=7,display_name='Trainer');guild=SimpleNamespace(id=42)
        interaction=SimpleNamespace(user=user,guild=guild,response=SimpleNamespace(defer=AsyncMock(),edit_message=AsyncMock(),send_message=AsyncMock()),edit_original_response=AsyncMock(),followup=SimpleNamespace(send=AsyncMock()))
        return cog,section,interaction

    async def test_menu_pages_share_image_labels_and_keep_style_page(self):
        cog,section,i=self.fixture();cog.rendered_main_menu=AsyncMock(return_value=(discord.Embed(title='Menu'),[]))
        for page,(_,items) in enumerate(MENU_PAGES):
            view=MainMenuView(cog,i.user.id,page)
            self.assertEqual([child.label for child in view.children[:-3]],[label for _,label,_ in items])
            self.assertLessEqual(len(view.children),8)
        await cog.show_main_menu_page(i,1)
        self.assertEqual(i.edit_original_response.await_args.kwargs['view'].page,1)
        self.assertEqual(cog.rendered_main_menu.await_args.kwargs['page'],1)
        await cog.open_menu_section(i,'style',page=2)
        self.assertEqual(section.value['menu_style'],'modern');self.assertEqual(i.edit_original_response.await_args.kwargs['view'].page,2)
        denied=SimpleNamespace(user=SimpleNamespace(id=99),response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await MainMenuView(cog,7).interaction_check(denied))

    async def test_command_directory_covers_all_player_commands(self):
        cog,section,i=self.fixture();seen=[];embed,view=cog.command_directory(i.user.id)
        pages=int(embed.footer.text.split('/')[1].split(' ')[0])
        for page in range(pages):
            embed,view=cog.command_directory(i.user.id,page);self.assertLessEqual(len(embed.fields),6)
            seen.extend(field.name for field in embed.fields)
        for command in cog.pokemon.walk_commands():
            if not command.hidden:self.assertTrue(any(name.startswith(command.qualified_name.replace('pokemon ','poke ',1)) for name in seen),command.qualified_name)
        self.assertEqual(len(seen),len(set(seen)))

    async def test_shop_filter_and_purchase_preserve_department_search_and_page(self):
        cog,section,i=self.fixture();cog.purchase_mart_item=AsyncMock(return_value=(True,'Purchased'))
        cog.rendered_mart=AsyncMock(return_value=(discord.Embed(title='TMs'),[],MartView(cog,7,[])))
        await cog.mart_button_purchase(i,'tm_thunderbolt',department='machines',page=2,query='thunder')
        cog.purchase_mart_item.assert_awaited_once_with(i.user,i.guild,'tm_thunderbolt',1)
        cog.rendered_mart.assert_awaited_once_with(i.user,i.guild,page=2,department='machines',query='thunder')
        self.assertEqual(i.edit_original_response.await_args.kwargs['content'],'Purchased')
        cog.purchase_mart_item.return_value=(False,'Insufficient funds');i.edit_original_response.reset_mock()
        await cog.mart_button_purchase(i,'tm_thunderbolt',department='machines')
        i.followup.send.assert_awaited_once_with('Insufficient funds',ephemeral=True);i.edit_original_response.assert_not_awaited()
        modal=MartSearchModal(cog,7,'machines','thunder');self.assertEqual(modal.search.default,'thunder')

    async def test_empty_shop_search_has_no_purchase_action_and_text_fallback(self):
        cog,section,i=self.fixture();cog.renderer=SimpleNamespace(mart_card=AsyncMock(side_effect=RenderError('unavailable')))
        with patch('pokemon.pokemon.bank.get_currency_name',AsyncMock(return_value='Credits')),patch('pokemon.pokemon.bank.get_balance',AsyncMock(return_value=1000)),patch('pokemon.pokemon.bank.is_global',AsyncMock(return_value=False)):
            embed,files,view=await cog.rendered_mart(i.user,i.guild,department='machines',query='no such move',page=500)
        self.assertIn('No matching items',embed.description);self.assertEqual(files,[])
        buy=next(child for child in view.children if getattr(child,'placeholder','')=='Buy one item...');self.assertTrue(buy.disabled)
        self.assertLessEqual(len(view.children),5)

    async def test_menu_falls_back_to_local_regional_scene_when_cover_unavailable(self):
        renderer=BattleRenderer(Path('/tmp/sgb-menu-region-tests'));renderer.get_cover=AsyncMock(side_effect=RenderError('offline'))
        output=await renderer.main_menu('Trainer',{'gym_region':'unova','collection':[],'party':[]},'modern')
        with Image.open(output) as image:self.assertEqual(image.size,(800,500))
        self.assertIn('Black Version',renderer.get_cover.await_args.args[0][0])
