import io
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from pokemon.data import ENCOUNTER_LOCATIONS, SPECIES, SPECIES_HABITATS
from pokemon.pokemon import Pokemon
from pokemon.renderer import RenderError


class LocationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = Pokemon.__new__(Pokemon)
        self.cog.renderer = SimpleNamespace(encounter=AsyncMock(side_effect=lambda *a, **kw: io.BytesIO()))

    def test_catalog(self):
        self.assertEqual(set(ENCOUNTER_LOCATIONS), {str(sid) for sid in SPECIES})
        self.assertTrue(all(text.strip() for text in ENCOUNTER_LOCATIONS.values()))
        self.assertEqual(ENCOUNTER_LOCATIONS["134"], "Evolves from Eevee")
        self.assertIn("Gift", ENCOUNTER_LOCATIONS["133"])
        self.assertIn("Event", ENCOUNTER_LOCATIONS["649"])

    async def test_debut_region_and_game_examples(self):
        for sid, location in (
            (25, "Kanto · Viridian Forest (Red/Blue)"),
            (161, "Johto · Route 29 (Gold/Silver)"),
            (333, "Hoenn · Routes 114 & 115 (Ruby/Sapphire)"),
            (399, "Sinnoh · Routes 201 & 202 (Diamond/Pearl)"),
            (504, "Unova · Routes 1 & 2 (Black/White)"),
        ):
            with self.subTest(sid=sid):
                embed, files = await self.cog.rendered_open_encounter(sid, 49, "male", 0, True)
                habitat = {25: "Forest", 161: "Grassland", 333: "Forest"}.get(sid)
                suffix = f" · Habitat: {habitat}" if habitat else ""
                self.assertEqual(embed.footer.text, location + " · Lv. 49" + suffix)
                self.assertIn("Shiny", embed.title)
                self.assertEqual(len(files), 1)

    async def test_evolution_on_separate_line(self):
        self.assertEqual(set(map(int, SPECIES_HABITATS)), set(range(1, 387)))
        embed, _ = await self.cog.rendered_open_encounter(326, 59, "male", 0, False)
        self.assertEqual(embed.footer.text, "Hoenn · Lv. 59 · Habitat: Mountain\nEvolves from Spoink")
        embed, _ = await self.cog.rendered_open_encounter(448, 59, "male", 0, False)
        self.assertEqual(embed.footer.text, "Sinnoh · Lv. 59\nEvolves from Riolu")

    async def test_restored_card_ignores_legacy_player_location_even_on_render_failure(self):
        message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message))
        self.cog.bot = SimpleNamespace(get_channel=Mock(return_value=channel))
        self.cog.archive_sprites = True
        self.cog.renderer.encounter.side_effect = RenderError("offline")
        self.cog.species_media = AsyncMock(return_value=[])
        raw = dict(channel_id=1, message_id=2, state="open", species_id=333, level=31,
                   region="kanto", area="River Path", landmark="moss", biome="forest")
        self.assertTrue(await self.cog.sync_encounter_message("3", raw))
        embed = message.edit.await_args.kwargs["embed"]
        self.assertEqual(embed.footer.text, "Hoenn · Routes 114 & 115 (Ruby/Sapphire) · Lv. 31 · Habitat: Forest")
        self.assertIn("Moss Rock", embed.description)
