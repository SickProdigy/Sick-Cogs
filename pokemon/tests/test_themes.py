import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image

from pokemon.models import Battle
from pokemon.pokemon import Pokemon
from pokemon.renderer import BattleRenderer
from pokemon.tests.test_cog import StoredValue
from pokemon.tests.test_models import battle
from pokemon.themes import BATTLE_STYLES, battle_style


class ThemeTests(unittest.IsolatedAsyncioTestCase):
    def test_saved_battle_and_older_records(self):
        b = battle()
        b.battle_style = "ds"
        raw = b.raw()
        self.assertEqual(Battle.from_raw(raw).battle_style, "ds")
        raw.pop("battle_style")
        self.assertEqual(Battle.from_raw(raw).battle_style, "gba")
        self.assertEqual(battle_style("unknown"), "gba")

    def test_active_style_colors_and_shiny_marks(self):
        renderer = BattleRenderer(Path("/tmp/theme-test"))
        source = io.BytesIO()
        color = (11,179,194)
        Image.new("RGB",(43,43),color).save(source,"PNG")
        data = source.getvalue()
        b = battle(wild=272)
        for style in BATTLE_STYLES:
            b.battle_style = style
            b.player.shiny = b.wild_shiny = False
            normal = Image.open(renderer._battle_sync(b,data,data))
            b.player.shiny = b.wild_shiny = True
            snapshot = b.raw()
            card = Image.open(renderer._battle_sync(b,data,data))
            self.assertEqual(snapshot,b.raw())
            for x,y in ((333,58),(723,293)):
                mark = (x-13,y-13,x+14,y+14)
                self.assertNotEqual(normal.crop(mark).tobytes(),card.crop(mark).tobytes())
            if style in ("gba","ds"):
                self.assertEqual(card.getpixel((595,150)),color)
                self.assertEqual(card.getpixel((205,280)),color)
            else:
                self.assertIsNotNone(card.getcolors(4 if style=="gb" else 32))

    async def test_preview_does_not_save_or_play(self):
        lead = battle().player
        profile = dict(collection=[lead.raw()],party=[lead.instance_id],menu_style="modern")
        section = SimpleNamespace(all=AsyncMock(return_value=profile),battle_style=StoredValue("gb"))
        cog = Pokemon.__new__(Pokemon)
        cog.config = SimpleNamespace(user=lambda user:section)
        cog.renderer = SimpleNamespace(battle=AsyncMock(return_value=io.BytesIO(b"preview")))
        ctx = SimpleNamespace(author=SimpleNamespace(id=12),send=AsyncMock(),clean_prefix="-")
        command = Pokemon.pokemon_battle_style.callback
        await command(cog,ctx,"preview","ds")
        sample = cog.renderer.battle.await_args.args[0]
        self.assertTrue(sample.wild_shiny)
        self.assertEqual(sample.battle_style,"ds")
        self.assertEqual(section.battle_style.value,"gb")
        await command(cog,ctx,"bad")
        self.assertEqual(section.battle_style.value,"gb")
        await command(cog,ctx,"GBC")
        self.assertEqual(section.battle_style.value,"gbc")
        self.assertEqual(profile["menu_style"],"modern")
