"""Bounded, read-only allowance observations and conservative reset estimates."""
import copy
import uuid

from .models import iter_limit_windows

DAY = 86400


def window_key(window):
    return f'{window.limit_id}:{window.window_name}'


def reset_text(window, record, now):
    reported = window.resets_at
    if reported and reported > now:
        text = f'Provider-reported reset: <t:{reported}:F> (<t:{reported}:R>).'
    elif reported:
        text = f'Provider-reported timestamp: <t:{reported}:F> (already past; next reset unknown).'
    else:
        text = 'Provider reset time: not reported; next reset unknown.'
    estimate = record.get('estimated_reset')
    if estimate and estimate > now:
        text += f' Estimated scheduled reset: <t:{estimate}:F> (<t:{estimate}:R>), retained after your manual-reset confirmation; unverified.'
    elif estimate:
        text += ' The retained scheduled estimate has expired; next scheduled reset is unknown.'
    return text


def observe(payload, previous, now, legacy=None, legacy_sent=()):
    state = copy.deepcopy(previous or {})
    for window in list(iter_limit_windows(payload))[:10]:
        key = window_key(window)
        old = state.get(key)
        if old is None:
            prior = (legacy or {}).get('windows', {}).get(key, {})
            old = dict(prior, cycle=uuid.uuid4().hex, alerted=[])
            # Import old timestamp-based receipts, once, without resending thresholds.
            prefix = f'{key}:{prior.get("resets_at") or window.resets_at or 0}:'
            old['alerted'] = [int(s[len(prefix):]) for s in legacy_sent
                              if s.startswith(prefix) and s[len(prefix):].isdigit()]
        record = copy.deepcopy(old)
        increased = 'used_percent' in old and window.used_percent < old['used_percent']
        if increased:
            before = old.get('resets_at')
            # A future timestamp with unchanged provider date and a small drop may be
            # a rolling-window adjustment. Keep threshold receipts in that case.
            new_cycle = (window.used_percent == 0 or (before and before <= now)
                         or (before and window.resets_at and before != window.resets_at))
            if new_cycle:
                record['cycle'] = uuid.uuid4().hex
                record['alerted'] = []
                record.pop('suggested', None)
            if old.get('event'):
                record['events'] = (record.get('events', []) + [copy.deepcopy(old['event'])])[-6:]
            record['event'] = {
                'id': uuid.uuid4().hex, 'at': now, 'before_reset': before,
                'before_estimate': old.get('estimated_reset'),
                'before_used': old['used_percent'], 'after_used': window.used_percent,
                'answer': None, 'delivered': False, 'new_cycle': bool(new_cycle),
            }
            # A new replenishment supersedes an old manual estimate and prompt.
            record.pop('estimated_reset', None)
        record.update(used_percent=window.used_percent, resets_at=window.resets_at,
                      observed_at=now, name=window.limit_name, duration=window.duration_minutes)
        history = list(record.get('history', []))
        history.append({'at': now, 'used': window.used_percent, 'reported': window.resets_at})
        record['history'] = history[-12:]
        state[key] = record
    return dict(list(state.items())[-20:])


def answer_reset(state, key, event_id, manual, now):
    record = state.get(key, {})
    event = record.get('event', {})
    if event.get('id') != event_id or event.get('answer') is not None:
        return False
    event['answer'] = 'manual' if manual else 'not_manual'
    event['answered_at'] = now
    estimate = event.get('before_estimate')
    before = estimate if estimate and estimate > now else event.get('before_reset')
    if manual and not event.get('new_cycle'):
        record['cycle'] = uuid.uuid4().hex
        record['alerted'] = []
        record.pop('suggested', None)
        event['new_cycle'] = True
    if manual and before and before > now:
        record['estimated_reset'] = before
    else:
        record.pop('estimated_reset', None)
    return True


def reminder_due(record, enabled, remaining, now):
    return (enabled and 100-record['used_percent'] <= remaining
            and now-record.get('last_low_delivery', 0) >= DAY)
