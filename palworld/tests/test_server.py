import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from palworld.palworld import Palworld, ServerPasswordModal, ServerPasswordView
from palworld.server import validate_address, connection_address


class Field:
    def __init__(self, data, key):
        self.data, self.key = data, key

    async def set(self, value):
        self.data[self.key] = value


class Group:
    def __init__(self, data):
        self.data = data

    async def all(self):
        return copy.deepcopy(self.data)

    def __getattr__(self, key):
        return Field(self.data, key)


class AddressTests(unittest.TestCase):
    def test_ipv4_hostname_and_ipv6(self):
        for value, expected in [('192.168.1.4','192.168.1.4'), ('GAME.Example.com.','game.example.com'),
                                ('[2001:db8::1]','2001:db8::1')]:
            host,port=validate_address(value)
            self.assertEqual((host,port),(expected,8211))
        self.assertEqual(connection_address('2001:db8::1',8211),'[2001:db8::1]:8211')
        self.assertEqual(validate_address('example.com',27015),('example.com',27015))

    def test_rejects_paths_mentions_control_characters_and_invalid_ports(self):
        for host in ['https://example.com','example.com:8211','bad/path','bad host','@everyone','-bad.com','bad..com','']:
            with self.assertRaises(ValueError):validate_address(host)
        for port in [0,-1,65536]:
            with self.assertRaises(ValueError):validate_address('example.com',port)


class ServerTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        cog=Palworld.__new__(Palworld)
        data={gid:copy.deepcopy(Palworld.default_guild) for gid in [1,2]}
        cog.config=SimpleNamespace(guild=lambda guild:Group(data[guild.id]))
        tokens={}
        async def get(namespace):return dict(tokens.get(namespace,{}))
        async def set_tokens(namespace,**values):tokens.setdefault(namespace,{}).update(values)
        cog.bot=SimpleNamespace(get_shared_api_tokens=AsyncMock(side_effect=get),
            set_shared_api_tokens=AsyncMock(side_effect=set_tokens),is_owner=AsyncMock(return_value=False),
            is_admin=AsyncMock(return_value=False))
        guild=SimpleNamespace(id=1,name='Test guild')
        author=SimpleNamespace(id=10,guild_permissions=SimpleNamespace(manage_guild=False,administrator=False))
        ctx=SimpleNamespace(guild=guild,author=author,send=AsyncMock())
        return cog,ctx,data,tokens

    def interaction(self,ctx):
        return SimpleNamespace(guild=ctx.guild,user=ctx.author,response=SimpleNamespace(
            send_message=AsyncMock(),send_modal=AsyncMock()))

    async def test_any_member_can_show_address_and_optional_password_in_chat(self):
        cog,ctx,data,tokens=self.fixture()
        data[1].update(server_host='example.com',server_port=8211)
        tokens['palworld_server_1']={'password':'test||@everyone`secret'}
        await Palworld.palworld_server.callback(cog,ctx)
        kwargs=ctx.send.await_args.kwargs
        self.assertEqual(kwargs['embed'].fields[0].value,'`example.com:8211`')
        self.assertTrue(kwargs['embed'].fields[1].value.startswith('||'))
        self.assertIn(r'\|\|',kwargs['embed'].fields[1].value)
        self.assertFalse(kwargs['allowed_mentions'].everyone)
        self.assertEqual(Palworld.palworld_server.aliases,['connect'])
        tokens['palworld_server_1']={}
        await Palworld.palworld_server.callback(cog,ctx)
        self.assertEqual(ctx.send.await_args.kwargs['embed'].fields[1].value,'None configured')

    async def test_unconfigured_and_cross_guild_isolation(self):
        cog,ctx,data,tokens=self.fixture()
        data[2]['server_host']='other.example.com'
        tokens['palworld_server_2']={'password':'other-guild-password'}
        await Palworld.palworld_server.callback(cog,ctx)
        self.assertIn('No Palworld',ctx.send.await_args.args[0])
        cog.bot.get_shared_api_tokens.assert_not_awaited()
        data[1]['server_host']='own.example.com'
        await Palworld.palworld_server.callback(cog,ctx)
        self.assertNotIn('other-guild-password',str(ctx.send.await_args))

    async def test_address_save_and_validation_preserves_announcement_settings(self):
        cog,ctx,data,tokens=self.fixture()
        data[1].update(channel_id=123,enabled=True,posted_ids=['old'])
        await Palworld.palworldset_server_address.callback(cog,ctx,'example.com',8211)
        self.assertEqual(data[1]['server_host'],'example.com')
        await Palworld.palworldset_server_address.callback(cog,ctx,'https://bad',0)
        self.assertEqual(data[1]['server_host'],'example.com')
        self.assertEqual(data[1]['posted_ids'],['old'])
        self.assertTrue(data[1]['enabled'])

    async def test_password_form_is_owner_bound_and_rechecks_management_permission(self):
        cog,ctx,data,tokens=self.fixture()
        view=ServerPasswordView(cog,1,10)
        interaction=self.interaction(ctx)
        await view.configure.callback(interaction)
        interaction.response.send_modal.assert_not_awaited()
        ctx.author.guild_permissions.manage_guild=True
        await view.configure.callback(interaction)
        self.assertIsInstance(interaction.response.send_modal.await_args.args[0],ServerPasswordModal)
        interaction.user=SimpleNamespace(id=20,guild_permissions=ctx.author.guild_permissions)
        interaction.response.send_modal.reset_mock()
        await view.configure.callback(interaction)
        interaction.response.send_modal.assert_not_awaited()
        interaction.guild=SimpleNamespace(id=2)
        self.assertFalse(await cog.can_configure_server(interaction,1,20))

    async def test_password_submit_store_clear_and_no_secret_echo(self):
        cog,ctx,data,tokens=self.fixture()
        ctx.author.guild_permissions.manage_guild=True
        interaction=self.interaction(ctx)
        modal=ServerPasswordModal(cog,1,10)
        modal.password._value='synthetic-password'
        await modal.on_submit(interaction)
        self.assertEqual(tokens['palworld_server_1']['password'],'synthetic-password')
        self.assertNotIn('synthetic-password',str(interaction.response.send_message.await_args))
        self.assertTrue(interaction.response.send_message.await_args.kwargs['ephemeral'])
        ctx.author.guild_permissions.manage_guild=False
        modal.password._value='changed'
        await modal.on_submit(interaction)
        self.assertEqual(tokens['palworld_server_1']['password'],'synthetic-password')
        ctx.author.guild_permissions.manage_guild=True
        modal.password._value=''
        await modal.on_submit(interaction)
        self.assertEqual(tokens['palworld_server_1']['password'],'')

    async def test_status_masks_password_and_clear_preserves_feed(self):
        cog,ctx,data,tokens=self.fixture()
        data[1].update(server_host='example.com',enabled=True,channel_id=123,posted_ids=['old'])
        tokens['palworld_server_1']={'password':'synthetic-password'}
        await Palworld.palworldset_server.callback(cog,ctx)
        self.assertNotIn('synthetic-password',str(ctx.send.await_args))
        self.assertIn('Configured',ctx.send.await_args.args[0])
        await Palworld.palworldset_server_clear.callback(cog,ctx)
        self.assertIsNone(data[1]['server_host'])
        self.assertEqual(tokens['palworld_server_1']['password'],'')
        self.assertEqual(data[1]['posted_ids'],['old'])
        self.assertTrue(data[1]['enabled'])
