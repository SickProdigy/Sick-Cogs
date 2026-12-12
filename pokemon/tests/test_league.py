"""League gauntlets share trainer battles without sharing badge identities."""
import copy
import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import discord
from PIL import Image
from pokemon.data import SPECIES
from pokemon.gyms import GYMS,gym_leader_image
LEGACY_GYMS={key:gym for key,gym in GYMS.items() if gym.region in {"kanto","johto"}}
from pokemon.league import TRAINER_LOADOUTS,LEAGUE_ROUTES,LEAGUE_TRAINERS,league_state,league_unlocked,clear_league_run
from pokemon.models import Battle,OwnedPokemon,pokemon_max_hp
from pokemon.pokemon import Pokemon,GLOBAL,GUILD
from pokemon.renderer import BattleRenderer
from pokemon.views import BagView,LeagueChallengeView
from pokemon.tests.test_cog import StoredSection,StoredValue


class LeagueDataTests(unittest.TestCase):
    def test_routes_rosters_portraits_and_badge_boundary(self):
        self.assertEqual(set(TRAINER_LOADOUTS),set(LEGACY_GYMS)|set(LEAGUE_TRAINERS));self.assertEqual(len(GYMS),40);self.assertEqual([trainer.leader for trainer in LEAGUE_ROUTES['kanto']],['Lorelei','Bruno','Agatha','Lance','Blue'])
        self.assertEqual([trainer.leader for trainer in LEAGUE_ROUTES['johto']],['Will','Koga','Bruno','Karen','Lance'])
        self.assertEqual(LEAGUE_ROUTES['kanto'][-1].team[-1],(6,63));self.assertEqual(LEAGUE_ROUTES['kanto_rematch'][-1].team[-1],(6,75));self.assertEqual(LEAGUE_ROUTES['red'][0].team[0],(25,81))
        for trainer in LEAGUE_TRAINERS.values():
            self.assertTrue(all(1<=sid<=251 and 1<=level<=100 for sid,level in trainer.team));self.assertTrue(gym_leader_image(trainer.key))
            with Image.open(io.BytesIO(gym_leader_image(trainer.key))) as image:self.assertEqual(image.convert('RGBA').getchannel('A').getextrema(),(0,255))

    def test_all_trainer_loadouts_match_rosters_and_supported_moves(self):
        from pokemon.data import MOVES
        for key,trainer in {**LEGACY_GYMS,**LEAGUE_TRAINERS}.items():
            self.assertEqual(len(TRAINER_LOADOUTS[key]),len(trainer.team))
            for given,(sid,level) in zip(TRAINER_LOADOUTS[key],trainer.team):
                self.assertEqual((given['species_id'],given['level']),(sid,level));self.assertTrue(1<=len(given['moves'])<=4);self.assertTrue(all(move in MOVES for move in given['moves']))
        self.assertIn('attract',TRAINER_LOADOUTS['plain'][-1]['moves']);self.assertIn('water_pulse',TRAINER_LOADOUTS['cascade'][-1]['moves']);self.assertEqual(TRAINER_LOADOUTS['earth'][-1]['species_id'],112)

    def test_badges_and_titles_unlock_only_their_routes(self):
        conf={'badges':[]};self.assertFalse(league_unlocked(conf,'kanto'));conf['badges']=list(GYMS);self.assertTrue(league_unlocked(conf,'kanto'));self.assertTrue(league_unlocked(conf,'johto'));self.assertFalse(league_unlocked(conf,'red'));self.assertFalse(league_unlocked(conf,'kanto_rematch'))
        league_state(conf,'johto')['wins']=1;self.assertTrue(league_unlocked(conf,'red'));league_state(conf,'kanto')['wins']=1;self.assertTrue(league_unlocked(conf,'kanto_rematch'))


class LeagueFlowTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        lead=OwnedPokemon.create('lead',6,80,seed=3);second=OwnedPokemon.create('second',9,80,seed=4);lead.current_hp=50
        section=StoredSection({'collection':[lead.raw(),second.raw()],'party':['lead','second'],'badges':list(LEGACY_GYMS),'league':{},'items':{'potion':4,'revive':2}})
        encounters=StoredValue({});guild_section=SimpleNamespace(all=AsyncMock(return_value=copy.deepcopy(GUILD)),battle_timeout=StoredValue(900),center_channel=StoredValue(30))
        cog=Pokemon.__new__(Pokemon);cog.battles={};cog.locks={};cog.config=SimpleNamespace(user=lambda user:section,user_from_id=lambda uid:section,guild=lambda guild:guild_section,guild_from_id=lambda gid:guild_section,all=AsyncMock(return_value=copy.deepcopy(GLOBAL)),encounters=encounters,next_encounter=StoredValue(100),trades=StoredValue({}))
        cog.rendered_battle=AsyncMock(return_value=(discord.Embed(title='Trainer battle'),[]));user=SimpleNamespace(id=7,display_name='Trainer');guild=SimpleNamespace(id=42);channel=SimpleNamespace(id=20);send=AsyncMock(return_value=SimpleNamespace(id=30,edit=AsyncMock()))
        return cog,section,user,guild,channel,send

    async def start(self,cog,user,guild,channel,send,route):
        self.assertTrue(await cog.start_gym_challenge(user,guild,channel,send,league_route=route))
        return next(current for current in cog.battles.values() if current.state=='active')

    async def finish(self,cog,current):
        while current.state=='active':
            current=Battle.from_raw(current.raw());current.wild_hp=0;current._finish_if_needed()
        await cog.sync_battle_player(current);await cog.save_battle(current)
        for key in list(cog.battles):
            if key==current.encounter_id:cog.battles[key]=current
        return current

    async def test_both_complete_leagues_record_once_without_extra_badges_or_heals(self):
        for route in ['kanto','johto']:
            with self.subTest(route=route):
                cog,section,user,guild,channel,send=self.fixture()
                for index,trainer in enumerate(LEAGUE_ROUTES[route]):
                    current=await self.start(cog,user,guild,channel,send,route);self.assertEqual(current.gym_key,trainer.key);self.assertEqual(current.player_hp,50);self.assertEqual(current.effect_moves(False),tuple(TRAINER_LOADOUTS[trainer.key][0]['moves']))
                    current=await self.finish(cog,current);before=copy.deepcopy(section.value);await cog.sync_battle_player(Battle.from_raw(current.raw()));self.assertEqual(section.value,before)
                    if index<4:self.assertEqual(section.value['league'][route]['next'],index+1);self.assertTrue(section.value['collection'][0]['in_league'])
                state=section.value['league'][route];self.assertFalse(state['active']);self.assertEqual(state['wins'],1);self.assertEqual(len(state['hall_of_fame']),1);self.assertEqual(len(section.value['badges']),16);self.assertFalse(any(raw['in_league'] for raw in section.value['collection']))

    async def test_losing_or_forfeiting_resets_run_and_unlocks_team(self):
        for outcome in ['lost','ran','expired']:
            cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto');current.state=outcome;await cog.sync_battle_player(current)
            self.assertFalse(section.value['league']['kanto']['active']);self.assertEqual(section.value['league']['kanto']['next'],0);self.assertFalse(any(raw['in_league'] for raw in section.value['collection']))

    async def test_failed_message_or_encounter_save_restores_run_and_reservations(self):
        for kind in ['message','save']:
            cog,section,user,guild,channel,send=self.fixture();before=copy.deepcopy(section.value)
            if kind=='message':send.side_effect=RuntimeError('Discord failed')
            else:cog.put_encounter=AsyncMock(side_effect=RuntimeError('storage failed'))
            with self.assertRaises(RuntimeError):await cog.start_gym_challenge(user,guild,channel,send,league_route='kanto')
            self.assertEqual(section.value,before);self.assertFalse(cog.battles)

    async def test_profile_first_commit_recovery_does_not_resume_stale_active_battle(self):
        cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto');raw=copy.deepcopy(cog.config.encounters.value[str(current.encounter_id)])
        current.state='won';await cog.sync_battle_player(current);before=copy.deepcopy(section.value)
        recovered=await cog.recover_league_encounter(str(current.encounter_id),raw);self.assertEqual(recovered['state'],'won');self.assertTrue(recovered['message_sync_pending']);self.assertEqual(section.value,before)

    async def test_expired_battle_recovery_unlocks_without_recreating_deleted_user(self):
        cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto');raw=copy.deepcopy(cog.config.encounters.value[str(current.encounter_id)]);raw['state']='expired'
        await cog.recover_league_encounter(str(current.encounter_id),raw);self.assertFalse(section.value['league']['kanto']['active'])
        section.value={'collection':[]};await cog.recover_league_encounter(str(current.encounter_id),raw);self.assertEqual(section.value,{'collection':[]})

    async def test_medicine_bag_excludes_all_balls_and_league_controls_are_owner_scoped(self):
        cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto')
        bag=BagView(cog,current.encounter_id,{'potion':4,'revive':2});self.assertEqual([item.label for item in bag.children],['Potion x4','Revive x2','Back'])
        view=LeagueChallengeView(cog,user.id,'kanto','Lorelei');response=SimpleNamespace(send_message=AsyncMock());self.assertFalse(await view.interaction_check(SimpleNamespace(user=SimpleNamespace(id=99),response=response)))

    async def test_center_is_blocked_until_run_abandonment_without_changing_cooldown(self):
        cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto');current=await self.finish(cog,current)
        ctx=SimpleNamespace(author=user,guild=guild,channel=SimpleNamespace(id=30),send=AsyncMock());before=copy.deepcopy(section.value)
        await Pokemon.pokemon_center.callback(cog,ctx);self.assertIn('League',ctx.send.await_args.args[0]);self.assertEqual(section.value,before)
        await Pokemon.league_abandon.callback(cog,ctx);self.assertFalse(section.value['league']['kanto']['active']);self.assertEqual(section.value['collection'][0]['current_hp'],50)

    async def test_league_victory_card_has_trainer_title_and_renders_without_badge_lookup(self):
        cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto');current.state='won';current.result='League victory.'
        embed=cog.battle_embed(current);self.assertIn('Elite Four Lorelei',embed.title)
        renderer=BattleRenderer(Path('/tmp/pokemon-league-render'));raw=io.BytesIO();Image.new('RGBA',(48,48),(30,180,90,255)).save(raw,'PNG')
        with Image.open(renderer._gym_victory_sync(current,[raw.getvalue()])) as image:self.assertEqual(image.size,(800,450))

    async def test_orphaned_start_resumes_same_stage_and_stale_settlement_cannot_rollback(self):
        cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto')
        cog.config.encounters.value={};cog.battles={};resumed=await self.start(cog,user,guild,channel,send,'kanto');self.assertEqual(resumed.gym_key,current.gym_key)
        resumed=await self.finish(cog,resumed);section.value['collection'][0]['experience']+=10;before=copy.deepcopy(section.value)
        await cog.sync_battle_player(resumed);self.assertEqual(section.value,before)

    async def test_reserved_roster_survives_party_selection_changes(self):
        cog,section,user,guild,channel,send=self.fixture();current=await self.start(cog,user,guild,channel,send,'kanto');current=await self.finish(cog,current)
        outsider=OwnedPokemon.create('outsider',25,10,seed=2);section.value['collection'].append(outsider.raw());section.value['party']=['outsider']
        current=await self.start(cog,user,guild,channel,send,'kanto');self.assertEqual([owned.instance_id for owned in current.party],['lead','second'])

    async def test_main_menu_opens_league_and_daycare_status(self):
        cog,section,user,guild,channel,send=self.fixture();interaction=SimpleNamespace(user=user,response=SimpleNamespace(send_message=AsyncMock()))
        await cog.open_menu_section(interaction,'league');payload=interaction.response.send_message.await_args.kwargs;self.assertIsInstance(payload['view'],LeagueChallengeView);self.assertIn('Kanto',payload['embed'].title)
        await cog.open_menu_section(interaction,'daycare');self.assertEqual(interaction.response.send_message.await_args.kwargs['embed'].title,'Pokemon Day Care')
