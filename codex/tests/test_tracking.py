import copy
import unittest
from unittest.mock import AsyncMock, patch

from codex.tracking import observe, answer_reset, reset_text, reminder_due, DAY
from codex.models import iter_limit_windows
from codex.codex import Codex, ResetConfirmationView
from codex.tests.test_resets import NOW, payload
from codex.tests import test_cog as fixtures


class TrackingTests(unittest.TestCase):
    def test_manual_reset_keeps_original_then_original_schedule_replenishes(self):
        initial = payload(used=95, reset=NOW+2*DAY)
        state = observe(initial, {}, NOW)
        state['codex:secondary']['alerted'] = [50, 75, 95]
        state = observe(payload(used=0, reset=NOW+7*DAY), state, NOW+900)
        record = state['codex:secondary']; event = record['event']
        self.assertTrue(answer_reset(state, 'codex:secondary', event['id'], True, NOW+1000))
        self.assertEqual(record['estimated_reset'], NOW+2*DAY)
        text = reset_text(next(iter_limit_windows(payload())), record, NOW+1000)
        self.assertIn('Estimated scheduled reset', text)
        state = observe(payload(used=80, reset=NOW+7*DAY), state, NOW+DAY)
        state = observe(payload(used=0, reset=NOW+9*DAY), state, NOW+2*DAY)
        self.assertNotIn('estimated_reset', state['codex:secondary'])
        self.assertEqual(state['codex:secondary']['alerted'], [])
        self.assertFalse(answer_reset(state, 'codex:secondary', event['id'], True, NOW+2*DAY))

    def test_timestamp_change_does_not_start_cycle(self):
        state=observe(payload(used=80), {}, NOW)
        state['codex:secondary']['alerted']=[50, 75]
        cycle=state['codex:secondary']['cycle']
        state=observe(payload(used=81, reset=NOW+8*DAY), state, NOW+900)
        self.assertEqual(state['codex:secondary']['cycle'], cycle)
        self.assertEqual(state['codex:secondary']['alerted'], [50,75])

    def test_ambiguous_drop_retains_threshold_receipts(self):
        state=observe(payload(used=60), {}, NOW)
        state['codex:secondary']['alerted']=[50]
        state=observe(payload(used=59), state, NOW+900)
        self.assertEqual(state['codex:secondary']['alerted'], [50])
        self.assertIsNone(state['codex:secondary']['event']['answer'])

    def test_no_missing_expired_and_repeated_confirmation(self):
        for before in (None, NOW-1):
            state={'x': {'event': {'id':'event', 'answer':None, 'before_reset':before}}}
            self.assertTrue(answer_reset(state,'x','event',True,NOW))
            self.assertNotIn('estimated_reset',state['x'])
            self.assertFalse(answer_reset(state,'x','event',False,NOW))
        state={'x': {'event': {'id':'event','answer':None,'before_reset':NOW+DAY}}}
        self.assertTrue(answer_reset(state,'x','event',False,NOW))
        self.assertNotIn('estimated_reset',state['x'])

    def test_expired_report_is_not_next_reset(self):
        window=next(iter_limit_windows(payload(reset=NOW-1)))
        self.assertIn('already past; next reset unknown', reset_text(window,{},NOW))
        self.assertIn('expired',reset_text(window,{'estimated_reset':NOW-2},NOW))

    def test_reminder_boundaries(self):
        r={'used_percent':95,'last_low_delivery':NOW}
        self.assertFalse(reminder_due(r,True,10,NOW+DAY-1))
        self.assertTrue(reminder_due(r,True,10,NOW+DAY))
        self.assertFalse(reminder_due(r,False,10,NOW+DAY))
        self.assertFalse(reminder_due(dict(r,used_percent=80),True,10,NOW+DAY))


class TrackingCogTests(unittest.IsolatedAsyncioTestCase):
    def cog(self, **extra):
        return fixtures.CogTests().cog({1:dict(connected=True,enabled=True,alert_levels=[95],**extra)},payload(used=91))

    async def test_daily_retry_restart_recovery_and_no_poll_spam(self):
        cog=self.cog(reminders_enabled=True)
        cog._send_user=AsyncMock(return_value=None)
        group=cog.config.user_from_id(1)
        with patch('codex.codex.time.time',return_value=NOW):
            await cog.process_user(1,await group.all())
            self.assertNotIn('last_low_delivery',group.data['allowance_state']['codex:secondary'])
            cog._send_user.return_value=object()
            await cog.process_user(1,await group.all())
            await cog.process_user(1,await group.all())
            self.assertEqual(cog._send_user.await_count,2)
        fresh=fixtures.CogTests().cog({1:copy.deepcopy(group.data)},payload(used=91))
        fresh._send_user=AsyncMock(return_value=object())
        with patch('codex.codex.time.time',return_value=NOW+DAY-1):
            await fresh.process_user(1,await fresh.config.user_from_id(1).all())
            fresh._send_user.assert_not_awaited()
        with patch('codex.codex.time.time',return_value=NOW+DAY):
            await fresh.process_user(1,await fresh.config.user_from_id(1).all())
            self.assertEqual(fresh._send_user.await_count,1)
        fresh.manager.payload=payload(used=10)
        with patch('codex.codex.time.time',return_value=NOW+2*DAY):
            await fresh.process_user(1,await fresh.config.user_from_id(1).all())
        self.assertFalse(any('reminder' in str(c.args).lower() for c in fresh._send_user.await_args_list[1:]))

    async def test_threshold_satisfies_reminder_and_dates_do_not_repeat_alert(self):
        cog=self.cog(reminders_enabled=True)
        cog.manager.payload=payload(used=95,count=0)
        cog._send_user=AsyncMock(return_value=object())
        group=cog.config.user_from_id(1)
        with patch('codex.codex.time.time',return_value=NOW):
            await cog.process_user(1,await group.all())
            self.assertEqual(cog._send_user.await_count,1)
            cog.manager.payload=payload(used=96,count=0,reset=NOW+9*DAY)
            await cog.process_user(1,await group.all())
            self.assertEqual(cog._send_user.await_count,1)

    async def test_failed_provider_and_paused_never_send(self):
        cog=self.cog(reminders_enabled=True)
        cog.manager.rate_limits=AsyncMock(side_effect=RuntimeError('offline'))
        cog._send_user=AsyncMock()
        group=cog.config.user_from_id(1)
        with self.assertRaises(RuntimeError):
            await cog.process_user(1,await group.all())
        self.assertEqual(group.data['allowance_state'],{})
        await group.enabled.set(False)
        await cog.process_user(1,await group.all())
        cog._send_user.assert_not_awaited()

    async def test_confirmation_owner_and_stale_checks(self):
        cog=self.cog()
        state=observe(payload(used=80),{},NOW)
        state=observe(payload(used=0),state,NOW+900)
        group=cog.config.user_from_id(1)
        await group.allowance_state.set(state)
        event=state['codex:secondary']['event']
        view=ResetConfirmationView(cog,1,'codex:secondary',event['id'])
        class Interaction:
            user=type('User',(),{'id':2})()
            response=type('Response',(),{'send_message':AsyncMock()})()
            message=None
        interaction=Interaction()
        await view.answer(interaction,True)
        self.assertIsNone(event['answer'])
        interaction.user.id=1
        with patch('codex.codex.time.time',return_value=NOW+1000):
            await view.answer(interaction,True)
            await view.answer(interaction,False)
        self.assertEqual(event['answer'],'manual')

    async def test_reminders_default_off_and_separate_windows(self):
        cog=self.cog()
        cog._send_user=AsyncMock(return_value=object())
        with patch('codex.codex.time.time',return_value=NOW):
            await cog.process_user(1,await cog.config.user_from_id(1).all())
        cog._send_user.assert_not_awaited()
        group=cog.config.user_from_id(1)
        await group.reminders_enabled.set(True)
        cog.manager.payload['rateLimits']['primary']={
            'usedPercent':92,'windowDurationMins':300,'resetsAt':NOW+10000}
        with patch('codex.codex.time.time',return_value=NOW+900):
            await cog.process_user(1,await group.all())
            self.assertEqual(cog._send_user.await_count,2)
            await cog.process_user(1,await group.all())
            self.assertEqual(cog._send_user.await_count,2)

    async def test_failed_prompt_retries_with_same_event_after_restart(self):
        cog=self.cog()
        group=cog.config.user_from_id(1)
        with patch('codex.codex.time.time',return_value=NOW):
            await cog.process_user(1,await group.all())
        cog.manager.payload=payload(used=0)
        cog._send_user=AsyncMock(return_value=None)
        with patch('codex.codex.time.time',return_value=NOW+900):
            await cog.process_user(1,await group.all())
        event=copy.deepcopy(group.data['allowance_state']['codex:secondary']['event'])
        self.assertFalse(event['delivered'])
        fresh=fixtures.CogTests().cog({1:copy.deepcopy(group.data)},payload(used=0))
        fresh._send_user=AsyncMock(return_value=object())
        with patch('codex.codex.time.time',return_value=NOW+1800):
            await fresh.process_user(1,await fresh.config.user_from_id(1).all())
        new=fresh.config.user_from_id(1).data['allowance_state']['codex:secondary']['event']
        self.assertEqual(new['id'],event['id'])
        self.assertTrue(new['delivered'])
        view=fresh._send_user.await_args.kwargs['view']
        self.assertIsNone(view.timeout)
        self.assertIn(event['id'],view.children[0].custom_id)

    async def test_legacy_alert_receipts_survive_upgrade(self):
        cog=self.cog()
        group=cog.config.user_from_id(1)
        await group.alert_levels.set([50,75])
        await group.sent_alerts.set([f'codex:secondary:{NOW+5*DAY}:50',f'codex:secondary:{NOW+5*DAY}:75'])
        cog._send_user=AsyncMock(return_value=object())
        with patch('codex.codex.time.time',return_value=NOW):
            await cog.process_user(1,await group.all())
        cog._send_user.assert_not_awaited()
        self.assertEqual(group.data['allowance_state']['codex:secondary']['alerted'],[50,75])

    async def test_concurrent_polls_do_not_double_deliver(self):
        import asyncio
        cog=self.cog(reminders_enabled=True)
        cog._send_user=AsyncMock(return_value=object())
        data=await cog.config.user_from_id(1).all()
        with patch('codex.codex.time.time',return_value=NOW):
            await asyncio.gather(cog.process_user(1,data),cog.process_user(1,data))
        self.assertEqual(cog._send_user.await_count,1)

    async def test_reminder_command_preserves_alerts_and_receipts(self):
        cog=self.cog()
        group=cog.config.user_from_id(1)
        cog.config.user=lambda user:group
        cog._private=AsyncMock()
        ctx=type('Context',(),{'author':type('User',(),{'id':1})()})()
        await Codex.reminders.callback(cog,ctx,True,15)
        self.assertTrue(group.data['reminders_enabled'])
        self.assertEqual(group.data['reminder_remaining'],15)
        self.assertEqual(group.data['alert_levels'],[95])
        await Codex.reminders.callback(cog,ctx,False)
        self.assertFalse(group.data['reminders_enabled'])
        await Codex.reminders.callback(cog,ctx,True,101)
        self.assertFalse(group.data['reminders_enabled'])

    async def test_deleted_account_rejects_old_prompt(self):
        cog=self.cog()
        state=observe(payload(used=80),{},NOW)
        state=observe(payload(used=0),state,NOW+900)
        await cog.config.user_from_id(1).allowance_state.set(state)
        view=ResetConfirmationView(cog,1,'codex:secondary',state['codex:secondary']['event']['id'])
        await cog.red_delete_data_for_user(requester='owner',user_id=1)
        interaction=type('Interaction',(),{
            'user':type('User',(),{'id':1})(),
            'response':type('Response',(),{'send_message':AsyncMock()})(),
            'message':None})()
        await view.answer(interaction,True)
        self.assertEqual(cog.config.user_from_id(1).data['allowance_state'],{})

    async def test_cog_load_restores_confirmation_buttons(self):
        from unittest.mock import Mock
        cog=self.cog()
        group=cog.config.user_from_id(1)
        state=observe(payload(used=80),{},NOW)
        state=observe(payload(used=0),state,NOW+900)
        await group.allowance_state.set(state)
        cog.manager.executable=Mock(return_value=True)
        cog.bot.add_view=Mock()
        with patch.object(cog.notification_loop,'start') as start:
            await cog.cog_load()
            try:
                start.assert_called_once()
                restored=cog.bot.add_view.call_args.args[0]
                self.assertEqual(restored.event_id,state['codex:secondary']['event']['id'])
                self.assertTrue(restored.is_persistent())
            finally:
                await cog.session.close()
                restored.stop()

    async def test_status_observation_does_not_lose_pending_prompt(self):
        cog=self.cog()
        with patch('codex.codex.time.time',return_value=NOW):
            await cog.usage_embed(1)
        cog.manager.payload=payload(used=0)
        with patch('codex.codex.time.time',return_value=NOW+900):
            await cog.usage_embed(1)
            cog._send_user=AsyncMock(return_value=object())
            await cog.process_user(1,await cog.config.user_from_id(1).all())
        self.assertEqual(cog._send_user.await_count,1)
        self.assertIn('manual reset',cog._send_user.call_args.args[1])

    async def test_second_manual_reset_retains_original_estimate(self):
        state=observe(payload(used=90,reset=NOW+2*DAY),{},NOW)
        state=observe(payload(used=0,reset=NOW+7*DAY),state,NOW+900)
        event=state['codex:secondary']['event']
        answer_reset(state,'codex:secondary',event['id'],True,NOW+1000)
        state=observe(payload(used=90,reset=NOW+7*DAY),state,NOW+2000)
        state=observe(payload(used=0,reset=NOW+8*DAY),state,NOW+3000)
        event=state['codex:secondary']['event']
        answer_reset(state,'codex:secondary',event['id'],True,NOW+3100)
        self.assertEqual(state['codex:secondary']['estimated_reset'],NOW+2*DAY)
