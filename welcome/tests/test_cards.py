import asyncio
import copy
import io
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from PIL import Image

from welcome.cards import CARD_DEFAULTS, CardRenderer, decode_image, render_card, validate_background
from welcome.events import Events
from welcome.setup import WelcomeSetup, save_draft, snapshot
from welcome.welcome import Welcome, default_settings


def image_bytes(color='purple'):
    stream=io.BytesIO(); Image.new('RGB',(256,256),color).save(stream,format='PNG');return stream.getvalue()


class Value:
    def __init__(self, data, key):self.data,self.key=data,key
    async def __call__(self):return copy.deepcopy(self.data[self.key])
    async def set(self,value):self.data[self.key]=copy.deepcopy(value)
    def __getattr__(self,name):return Value(self.data[self.key],name)


class All:
    def __init__(self,group):self.group=group
    def __await__(self):
        async def get():return copy.deepcopy(self.group.data)
        return get().__await__()
    async def __aenter__(self):
        await self.group.lock.acquire();self.value=copy.deepcopy(self.group.data);return self.value
    async def __aexit__(self,typ,value,tb):
        if typ is None:self.group.data.clear();self.group.data.update(self.value)
        self.group.lock.release()


class Group:
    def __init__(self,data):self.data=data;self.lock=asyncio.Lock()
    def all(self):return All(self)
    async def get_raw(self,key=None):return copy.deepcopy(self.data if key is None else self.data[key])
    def __getattr__(self,name):return Value(self.data,name)


def fixture():
    settings=copy.deepcopy(default_settings)
    settings.update(ON=True,EMBED=True,CARD_ENABLED=True,CHANNEL=20)
    settings['GREETING']=['Welcome {0.name} to {1.name}!']
    group=Group(settings)
    cog=Welcome.__new__(Welcome)
    cog.config=SimpleNamespace(guild=lambda guild:group)
    cog.bot=SimpleNamespace(get_cog=lambda name:None,is_owner=AsyncMock(return_value=False),is_admin=AsyncMock(return_value=False),cog_disabled_in_guild=AsyncMock(return_value=False))
    cog.today_count={'now':datetime.now(timezone.utc)};cog.joined={}
    permissions=discord.Permissions(view_channel=True,send_messages=True,embed_links=True,attach_files=True,manage_channels=True)
    channel=SimpleNamespace(id=20,mention='<#20>',permissions_for=lambda member:permissions,send=AsyncMock(return_value=SimpleNamespace(id=77)))
    guild=SimpleNamespace(id=1,name='Sick Gaming',get_channel=lambda ident:channel if ident==20 else None,
        get_channel_or_thread=lambda ident:channel if ident==20 else None,me=SimpleNamespace(id=999))
    members={}
    guild.get_member=lambda ident:members.get(ident)
    def member(ident=7,name='Test member'):
        m=MagicMock(spec=discord.Member);m.id=ident;m.name=name;m.display_name=name;m.mention=f'<@{ident}>';m.bot=False;m.pending=False;m.guild=guild
        m.created_at=datetime.now(timezone.utc)-timedelta(days=10);m.guild_permissions=permissions
        m.__str__.return_value=name;m.send=AsyncMock(return_value=SimpleNamespace(id=88))
        m.display_avatar.with_size.return_value.with_static_format.return_value.read=AsyncMock(return_value=image_bytes())
        members[ident]=m;return m
    author=member();guild.me=member(999,'Bot')
    ctx=SimpleNamespace(guild=guild,author=author,me=guild.me,channel=channel,message=SimpleNamespace(guild=guild,author=author),send=AsyncMock())
    return cog,group,ctx,channel,permissions,member


class RenderTests(unittest.TestCase):
    def test_render_long_names_and_grouped_placeholders(self):
        for position in ['left','right']:
            for names in [['Long Unicode 名称 '*30],['One','Two','Three','Four','Five']]:
                stream=render_card(None,[None]*3,names,'Sick Gaming', 'A long sentence '*100,'Welcome!',position)
                with Image.open(stream) as image:self.assertEqual(image.size,(1080,420))
                self.assertLess(stream.getbuffer().nbytes,2*1024*1024)

    def test_invalid_images_and_unsafe_background_urls(self):
        for raw in [None,b'not image',b'x'*(4*1024*1024+1)]:
            with self.assertRaises((ValueError,OSError)):decode_image(raw)
        for url in ['http://sickgaming.net/x.png','https://127.0.0.1/x','https://user:pass@sickgaming.net/x','https://sickgaming.net:8080/x','https://sickgaming.net.evil/x']:
            with self.assertRaises(ValueError):validate_background(url)
        self.assertEqual(validate_background('https://sickgaming.net/images/banner.jpg'),'https://sickgaming.net/images/banner.jpg')


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_join_path_has_card_without_duplicate_avatar_or_text(self):
        cog,group,ctx,channel,permissions,member=fixture()
        await cog.on_member_join(ctx.author)
        payload=channel.send.await_args.kwargs
        self.assertIn('file',payload)
        self.assertEqual(payload['embed'].image.url,'attachment://welcome.png')
        self.assertIsNone(payload['embed'].description)
        self.assertIsNone(payload['embed'].thumbnail.url)
        self.assertEqual(group.data['LAST_GREETING'],77)

    async def test_grouped_and_whisper_paths_and_test_command(self):
        cog,group,ctx,channel,permissions,member=fixture()
        group.data['GROUPED']=True
        await cog.on_member_join(ctx.author)
        self.assertEqual(cog.joined[1],[ctx.author])
        await cog.send_member_join([ctx.author,member(8,'Second')],ctx.guild)
        self.assertIn('file',channel.send.await_args.kwargs)
        group.data.update(GROUPED=False,WHISPER=True)
        channel.send.reset_mock()
        await cog.send_member_join(ctx.author,ctx.guild)
        ctx.author.send.assert_awaited()
        self.assertIn('file',ctx.author.send.await_args.kwargs)
        channel.send.assert_not_awaited()
        group.data['WHISPER']=False
        await cog.send_testing_msg(ctx)
        self.assertIn('file',channel.send.await_args.kwargs)
        self.assertEqual(channel.send.await_args.kwargs['delete_after'],60)

    async def test_render_failure_and_missing_attach_permission_use_existing_embed(self):
        cog,group,ctx,channel,permissions,member=fixture()
        cog._card_renderer=SimpleNamespace(compose=AsyncMock(side_effect=ValueError('bad render')))
        payload=await cog.message_payload(ctx.author,ctx.guild,'Welcome!',target=channel)
        self.assertNotIn('file',payload)
        self.assertEqual(payload['embed'].description,'Welcome!')
        cog._card_renderer.compose.reset_mock()
        permissions.attach_files=False
        payload=await cog.message_payload(ctx.author,ctx.guild,'Welcome!',target=channel)
        self.assertNotIn('file',payload)
        cog._card_renderer.compose.assert_not_awaited()

    async def test_classic_text_goodbye_and_unavailable_avatar(self):
        cog,group,ctx,channel,permissions,member=fixture()
        group.data['CARD_ENABLED']=False
        payload=await cog.message_payload(ctx.author,ctx.guild,'Welcome!')
        self.assertNotIn('file',payload)
        group.data['CARD_ENABLED']=True
        payload=await cog.message_payload(ctx.author,ctx.guild,'Bye!',False)
        self.assertNotIn('file',payload)
        group.data['EMBED']=False
        self.assertEqual(await cog.message_payload(ctx.author,ctx.guild,'Hi!'),{'content':'Hi!'})
        group.data['EMBED']=True
        ctx.author.display_avatar.with_size.return_value.with_static_format.return_value.read.side_effect=OSError('offline')
        payload=await cog.message_payload(ctx.author,ctx.guild,'Hi!')
        self.assertIn('file',payload)

    async def test_bad_custom_background_uses_local_space(self):
        cog,group,ctx,channel,permissions,member=fixture()
        renderer=CardRenderer()
        renderer.background=AsyncMock(side_effect=ValueError('offline'))
        image=await renderer.compose([ctx.author],ctx.guild.name,'Hello','Welcome!',{'background':'https://sickgaming.net/no.jpg'})
        self.assertEqual(Image.open(image).size,(1080,420))


    async def test_card_display_names_respect_existing_filter(self):
        cog,group,ctx,channel,permissions,member=fixture()
        ctx.author.display_name='Bad nickname'
        filtered=SimpleNamespace(filter_hits=AsyncMock(return_value={'bad'}))
        cog.bot.get_cog=lambda name:filtered if name=='Filter' else None
        cog._card_renderer=SimpleNamespace(compose=AsyncMock(return_value=io.BytesIO(image_bytes())))
        await cog.message_payload(ctx.author,ctx.guild,'Welcome!')
        names=cog._card_renderer.compose.await_args.kwargs['names']
        self.assertEqual(names[0],'[Redacted] nickname')


class SetupTests(unittest.IsolatedAsyncioTestCase):
    def interaction(self,ctx):
        return SimpleNamespace(user=ctx.author,guild=ctx.guild,channel=ctx.channel,
            response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),send_modal=AsyncMock(),defer=AsyncMock(),is_done=lambda:False),
            followup=SimpleNamespace(send=AsyncMock()))

    async def test_preview_and_cancel_do_not_write_or_enable(self):
        cog,group,ctx,channel,permissions,member=fixture()
        group.data['ON']=False
        before=copy.deepcopy(group.data)
        view=WelcomeSetup(cog,ctx,await group.all())
        interaction=self.interaction(ctx)
        view.draft['GREETING']=['Draft message']
        await view.preview.callback(interaction)
        self.assertIn('file',interaction.followup.send.await_args.kwargs)
        self.assertTrue(interaction.followup.send.await_args.kwargs['ephemeral'])
        self.assertEqual(group.data,before)
        await view.cancel.callback(interaction)
        self.assertEqual(group.data,before)

    async def test_explicit_save_enable_preserves_unrelated_settings_and_other_greetings(self):
        cog,group,ctx,channel,permissions,member=fixture()
        group.data.update(ON=False,WHISPER='BOTH',MINIMUM_DAYS=2)
        group.data['GREETING']=['First','Second']
        view=WelcomeSetup(cog,ctx,await group.all())
        view.draft['GREETING'][0]='Edited'
        await view.save(self.interaction(ctx),True)
        self.assertTrue(group.data['ON'])
        self.assertEqual(group.data['GREETING'],['Edited','Second'])
        self.assertEqual(group.data['MINIMUM_DAYS'],2)
        self.assertEqual(group.data['WHISPER'],'BOTH')

    async def test_save_keeps_enabled_state_and_conflicts_do_not_overwrite(self):
        cog,group,ctx,channel,permissions,member=fixture()
        group.data['ON']=False
        view=WelcomeSetup(cog,ctx,await group.all())
        view.draft['CARD']['position']='right'
        await save_draft(group,view.base,view.draft)
        self.assertFalse(group.data['ON'])
        view=WelcomeSetup(cog,ctx,await group.all())
        group.data['GREETING']=['Changed elsewhere']
        with self.assertRaisesRegex(ValueError,'changed while'):await save_draft(group,view.base,view.draft,True)
        self.assertEqual(group.data['GREETING'],['Changed elsewhere'])

    async def test_only_invoking_manager_and_live_permissions(self):
        cog,group,ctx,channel,permissions,member=fixture()
        view=WelcomeSetup(cog,ctx,await group.all())
        interaction=self.interaction(ctx)
        self.assertTrue(await view.interaction_check(interaction))
        interaction.user=member(9,'Other manager')
        self.assertFalse(await view.interaction_check(interaction))
        interaction.user=ctx.author;permissions.manage_channels=False
        self.assertFalse(await view.interaction_check(interaction))
        permissions.manage_channels=True
        view.stop()
        self.assertFalse(await view.interaction_check(interaction))

    async def test_enable_requires_channel_and_card_permissions(self):
        cog,group,ctx,channel,permissions,member=fixture()
        group.data.update(ON=False,CHANNEL=None)
        view=WelcomeSetup(cog,ctx,await group.all())
        interaction=self.interaction(ctx)
        await view.save(interaction,True)
        self.assertFalse(group.data['ON'])
        view.draft['CHANNEL']=20;permissions.attach_files=False
        await view.save(interaction,True)
        self.assertFalse(group.data['ON'])

    async def test_text_and_background_modal_updates_are_draft_only(self):
        from welcome.setup import SetupTextModal, SetupBackgroundModal
        cog,group,ctx,channel,permissions,member=fixture()
        before=copy.deepcopy(group.data)
        view=WelcomeSetup(cog,ctx,await group.all())
        view.message=SimpleNamespace(edit=AsyncMock())
        interaction=self.interaction(ctx)
        modal=SetupTextModal(view)
        modal.heading._value='Welcome aboard'
        modal.greeting._value='Hi {0.name}!'
        await modal.on_submit(interaction)
        self.assertEqual(view.draft['GREETING'][0],'Hi {0.name}!')
        self.assertEqual(group.data,before)
        modal=SetupBackgroundModal(view)
        modal.url._value='https://127.0.0.1/secret'
        await modal.on_submit(interaction)
        self.assertIsNone(view.draft['CARD']['background'])
        modal.url._value='https://sickgaming.net/images/space-cadet/banner-bg.jpg'
        await modal.on_submit(interaction)
        self.assertEqual(group.data,before)
        self.assertIsNotNone(view.draft['CARD']['background'])


class BackgroundTests(unittest.IsolatedAsyncioTestCase):
    def session(self,raw,status=200,mime='image/png'):
        async def chunks():
            yield raw
        response=MagicMock()
        response.status=status;response.headers={'Content-Type':mime}
        response.content.iter_chunked.return_value=chunks()
        response.__aenter__=AsyncMock(return_value=response)
        response.__aexit__=AsyncMock(return_value=False)
        session=MagicMock()
        session.__aenter__=AsyncMock(return_value=session)
        session.__aexit__=AsyncMock(return_value=False)
        session.get.return_value=response
        return session

    async def test_cache_and_redirect_rejection(self):
        renderer=CardRenderer()
        session=self.session(image_bytes())
        with patch('welcome.cards.aiohttp.ClientSession',return_value=session):
            first=await renderer.background('https://sickgaming.net/x.png')
            self.assertEqual(await renderer.background('https://sickgaming.net/x.png'),first)
            session.get.assert_called_once_with('https://sickgaming.net/x.png',allow_redirects=False)
        for raw,status,mime in [(b'',302,'image/png'),(b'x',200,'text/html'),(b'x'*(4*1024*1024+1),200,'image/png')]:
            session=self.session(raw,status,mime)
            with patch('welcome.cards.aiohttp.ClientSession',return_value=session):
                with self.assertRaises(ValueError):await renderer.background('https://sickgaming.net/bad.png')


class EditorPreviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_existing_editor_attaches_cards_and_clears_old_files_on_navigation(self):
        from welcome.menus import WelcomePages, BaseMenu
        cog,group,ctx,channel,permissions,member=fixture()
        menu=BaseMenu(WelcomePages(group.data['GREETING']),cog)
        menu.ctx=ctx;menu.message=SimpleNamespace(edit=AsyncMock())
        menu.show_preview=True
        await menu.show_page(0,None)
        payload=menu.message.edit.await_args.kwargs
        self.assertNotIn('file',payload)
        self.assertEqual(len(payload['attachments']),1)
        menu.show_preview=False
        await menu.show_page(0,None)
        self.assertEqual(menu.message.edit.await_args.kwargs['attachments'],[])

class SetupComponentTests(unittest.IsolatedAsyncioTestCase):
    async def test_components_and_modal_fields_fit_discord_limits(self):
        from welcome.setup import SetupTextModal, SetupBackgroundModal
        cog,group,ctx,channel,permissions,member=fixture()
        group.data['GREETING']=[]
        before=copy.deepcopy(group.data)
        view=WelcomeSetup(cog,ctx,await group.all())
        rows=view.to_components()
        self.assertLessEqual(len(rows),5)
        self.assertTrue(view.draft['GREETING'])
        self.assertEqual(group.data,before)
        for modal in [SetupTextModal(view),SetupBackgroundModal(view)]:
            self.assertLessEqual(len(modal.children),5)
            for item in modal.children:self.assertLessEqual(len(item.label),45)
