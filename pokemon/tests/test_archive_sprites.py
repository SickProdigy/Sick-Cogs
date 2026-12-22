"""Exercise private sprite requests with synthetic credentials and no upstream access."""
import asyncio
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from types import SimpleNamespace

from PIL import Image

from pokemon.archive_sprites import ArchiveSprites, MAX_BYTES, RenderError, archive_origin
from pokemon.pokedex import PokedexSession
from pokemon.pokemon import Pokemon
from pokemon.renderer import BattleRenderer
from pokemon.tests.test_effects import encounter


def png():
    image = io.BytesIO()
    Image.new("RGBA",(96,96)).save(image,format="PNG")
    return image.getvalue()


class Response:
    def __init__(self, body, status=200):
        self.body, self.status = body, status
        self.content_length = None
        self.content_type = "image/png"
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self,*args):
        pass

    async def iter_chunked(self,size):
        for pos in range(0,len(self.body),size):
            yield self.body[pos:pos+size]


class ArchiveTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.body = png()
        self.session = MagicMock()
        self.session.get.return_value = Response(self.body)
        self.credentials = AsyncMock(return_value={"token":"synthetic-test-token"})
        self.cog = Pokemon.__new__(Pokemon)
        self.cog.renderer = BattleRenderer(self.root/"disposable")
        self.cog.renderer._session = AsyncMock(return_value=self.session)
        self.archive = ArchiveSprites("https://archive.example", self.cog.renderer, self.credentials)
        self.cog.set_archive_client(self.archive)

    async def test_probe_checks_every_variant_uncached_without_saving_or_switching(self):
        await self.archive.probe()
        calls = self.session.get.call_args_list
        self.assertEqual(len(calls),8)
        self.assertEqual({(call.args[0],*call.kwargs["params"].values()) for call in calls},
                         {(f"https://archive.example/api/v1/sprites/{n}",b,s) for n in (1,1025)
                          for b in ("false","true") for s in ("false","true")})
        for call in calls:
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertEqual(call.kwargs["headers"]["Authorization"],"Bearer synthetic-test-token")
        self.assertFalse(self.archive.cache.exists())

    async def test_concurrent_requests_atomic_cache_corruption_and_outage(self):
        fetch = self.cog.renderer.get_sprite
        results = await asyncio.gather(*(fetch(25,shiny=True) for _ in range(8)))
        self.assertEqual(results,[self.body]*8)
        self.assertEqual(self.session.get.call_count,1)
        self.session.get.return_value = Response(b"",503)
        self.assertEqual(await fetch(25,shiny=True),self.body)
        with self.assertRaisesRegex(RenderError,"503"):
            await fetch(25,back=True)
        path, = self.archive.cache.iterdir()
        path.write_bytes(b"broken")
        self.session.get.return_value = Response(self.body)
        self.assertEqual(await fetch(25,shiny=True),self.body)
        self.assertEqual(path.read_bytes(),self.body)
        self.assertEqual(path.parent,self.cog.renderer.cache_dir)

    async def test_existing_public_sprite_and_shared_pruning(self):
        cache = self.cog.renderer.cache_dir
        cache.mkdir()
        for n in range(1, 501):
            (cache / f"{n}-front-normal.png").write_bytes(self.body)
        self.assertEqual(await self.cog.renderer.get_sprite(25), self.body)
        self.session.get.assert_not_called()
        self.assertEqual(await self.cog.renderer.get_sprite(25, back=True), self.body)
        self.session.get.assert_called_once()
        self.assertEqual(len(list(cache.glob("*.png"))), 500)
        self.cog.set_archive_client(None)
        self.assertEqual(await self.cog.renderer.get_sprite(25, back=True), self.body)
        self.session.get.assert_called_once()

    async def test_bounded_validation_and_redacted_errors(self):
        for invalid in ("http://archive.example","https://user:secret@archive.example","https://archive.example/path",
                        "https://archive.example/?secret=x","https://archive.example/#fragment"):
            with self.assertRaises(RenderError):archive_origin(invalid)
        another = ArchiveSprites("https://other.example", self.cog.renderer, self.credentials)
        self.assertNotEqual(another.service,self.archive.service)
        for status in (301,307,401,403,404,503):
            self.session.get.return_value = Response(b"synthetic-test-token",status)
            with self.assertRaisesRegex(RenderError,str(status)) as err:await self.archive.get(25)
            self.assertNotIn("synthetic-test-token",str(err.exception))
        for data in (b"<html>",self.body[:20],b"x"*(MAX_BYTES+1)):
            self.session.get.return_value = Response(data)
            with self.assertRaises(RenderError):await self.archive.get(25)
        self.session.get.side_effect = asyncio.TimeoutError
        with self.assertRaisesRegex(RenderError,"timed out"):await self.archive.get(25)
        self.credentials.return_value = {}
        with self.assertRaisesRegex(RenderError,"not been configured"):await self.archive.get(25)
        self.assertFalse(self.archive.cache.exists())

    async def test_archive_cards_attachments_and_cold_failure(self):
        with patch("pokemon.pokemon.sprite",side_effect=AssertionError("public URL")), patch("pokemon.renderer.sprite",side_effect=AssertionError("public renderer")):
            self.cog.bot = SimpleNamespace(get_user=lambda _:None)
            battle = encounter()
            self.cog.renderer.battle = AsyncMock(side_effect=RenderError("scene unavailable"))
            embed, files = await self.cog.rendered_battle(battle)
            self.assertEqual(embed.thumbnail.url, "attachment://"+files[0].filename)
            self.assertIsNone(self.cog.battle_embed(battle).thumbnail.url)
            files[0].close()
            self.cog.renderer.starter_choice = AsyncMock(side_effect=RenderError("scene unavailable"))
            embed, files = await self.cog.rendered_starter_choice(SimpleNamespace(name="test"))
            self.assertEqual(embed.image.url,"attachment://"+files[0].filename)
            files[0].close()
            session = PokedexSession(7,{25},{25},selected_id=25)
            embed,files = await self.cog.pokedex_card(session)
            self.assertTrue(embed.thumbnail.url.startswith("attachment://"))
            files[0].close()
            self.session.get.return_value = Response(b"",401)
            session.seen.add(26)
            session.selected_id = 26
            embed,files = await self.cog.pokedex_card(session)
            self.assertIsNone(embed.thumbnail.url)
            self.assertEqual(files,[])
