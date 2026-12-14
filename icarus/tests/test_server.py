import copy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from icarus.icarus import Icarus
from icarus.server import validate_address, connection_address


class Value:
    def __init__(self,data):self.data=data
    async def __call__(self):return copy.deepcopy(self.data.get('server_connection'))
    async def set(self,value):self.data['server_connection']=value


class ServerTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        data={1:copy.deepcopy(Icarus.default_guild),2:copy.deepcopy(Icarus.default_guild)}
        cog=Icarus.__new__(Icarus)
        cog.config=SimpleNamespace(guild=lambda guild:SimpleNamespace(server_connection=Value(data[guild.id])))
        ctx=SimpleNamespace(guild=SimpleNamespace(id=1),clean_prefix='-',send=AsyncMock())
        return cog,ctx,data

    async def test_all_aliases_are_available(self):
        for name in ['ip','server','connect']:
            self.assertIs(Icarus.icarus.get_command(name),Icarus.icarus_server)
        group=Icarus.icarusset.get_command('server')
        self.assertIsNotNone(group.get_command('address'))
        self.assertIsNotNone(group.get_command('clear'))
        self.assertTrue(Icarus.icarusset.checks)

    async def test_set_show_clear_preserves_announcements(self):
        cog,ctx,data=self.fixture()
        data[1].update(enabled=True,channel_id=123,posted_ids=['one'])
        await Icarus.icarusset_server_address.callback(cog,ctx,'GAME.Example.com',17777)
        self.assertEqual(data[1]['server_connection'],{'host':'game.example.com','port':17777})
        await Icarus.icarus_server.callback(cog,ctx)
        self.assertEqual(ctx.send.await_args.kwargs['embed'].description,'`game.example.com:17777`')
        self.assertFalse(ctx.send.await_args.kwargs['allowed_mentions'].everyone)
        await Icarus.icarusset_server_clear.callback(cog,ctx)
        self.assertIsNone(data[1]['server_connection'])
        self.assertTrue(data[1]['enabled'])
        self.assertEqual(data[1]['posted_ids'],['one'])
        self.assertEqual(data[1]['channel_id'],123)

    async def test_host_only_and_ipv6(self):
        cog,ctx,data=self.fixture()
        await Icarus.icarusset_server_address.callback(cog,ctx,'192.168.1.2')
        await Icarus.icarus_server.callback(cog,ctx)
        self.assertEqual(ctx.send.await_args.kwargs['embed'].description,'`192.168.1.2`')
        await Icarus.icarusset_server_address.callback(cog,ctx,'[2001:db8::1]',17777)
        await Icarus.icarus_server.callback(cog,ctx)
        self.assertEqual(ctx.send.await_args.kwargs['embed'].description,'`[2001:db8::1]:17777`')

    async def test_unconfigured_and_guild_isolation(self):
        cog,ctx,data=self.fixture()
        data[2]['server_connection']={'host':'other.example.com','port':1234}
        await Icarus.icarus_server.callback(cog,ctx)
        self.assertIn('No Icarus',ctx.send.await_args.args[0])
        self.assertNotIn('other.example.com',str(ctx.send.await_args))

    async def test_invalid_input_preserves_saved_address(self):
        cog,ctx,data=self.fixture()
        await Icarus.icarusset_server_address.callback(cog,ctx,'example.com')
        for host,port in [('https://bad',None),('bad/path',None),('@everyone',None),('host:1234',None),('example.com',65536),('example.com',0)]:
            await Icarus.icarusset_server_address.callback(cog,ctx,host,port)
            self.assertEqual(data[1]['server_connection'],{'host':'example.com','port':None})


class AddressTests(unittest.TestCase):
    def test_valid_addresses_and_optional_ports(self):
        self.assertEqual(validate_address('Example.com.'),('example.com',None))
        self.assertEqual(validate_address('192.168.1.2',1),('192.168.1.2',1))
        self.assertEqual(validate_address('::1',65535),('::1',65535))
        self.assertEqual(connection_address('::1',None),'::1')

    def test_bad_hostnames(self):
        for host in ['', 'bad host', 'bad..name', '-bad.com','bad-.com','x'*254]:
            with self.assertRaises(ValueError):validate_address(host)
