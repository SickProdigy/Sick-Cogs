# Codex allowance notifications

Codex privately links each participating Discord member to their own ChatGPT account
through the official Codex CLI device-code flow. It reads live Codex allowance windows
from Codex app-server and sends optional low-allowance DMs.

No website, callback listener, inbound port, copied token, browser cookie, API key, or
manual usage estimate is required. The bot makes outbound HTTPS connections only.

## Bot-owner setup

On first load, the cog automatically installs the official standalone Codex CLI into a
shared Sick-Cogs data directory. Other Sick-Cogs integrations can reuse the same executable while retaining separate
authentication homes. The owner can manually install or
update it at any time:

    [p]codexset install

The installer is downloaded from https://chatgpt.com/codex/install.sh, bounded to 512 KiB,
and checked for the expected official release source before execution. The bot host must
allow outbound HTTPS and execution from Red's data directory.

## Member commands

- [p]codex connect - receive an OpenAI authorization link and one-time device code by DM.
- [p]codex - privately show live used/remaining percentages and reset times.
- [p]codex alerts PERCENT... - set used-percentage milestones, such as 50 75 95.
- [p]codex reminders - show daily reminder settings.
- [p]codex reminders true 10 - enable daily DMs at 10% remaining or less.
- [p]codex reminders false - disable daily reminders without changing threshold alerts.
- [p]codex pause or resume - control all automatic DMs.
- [p]codex disconnect true - revoke and delete the local account connection.
- [p]codex about - explain the connection and data boundary.

The default milestones are 50, 75, and 95 percent used. The cog polls connected accounts every
15 minutes and sends each milestone once per allowance window.

### Reset timing and confirmation (1.1.0)

All status cards, threshold alerts, replenishment notices, reminders and banked-reset
suggestions distinguish the provider-reported timestamp from any estimated scheduled
reset. Dates include an absolute Discord-local date and relative time. An already-past
provider timestamp is labelled stale, with the next reset unknown. The cog never adds
seven days to an allowance increase, assumes a weekday, or consumes reset credits.

When remaining allowance increases, a private **Was this a manual reset?** prompt offers
a green **Yes, manual reset** and **No** button. Only the linked account owner can answer.
Yes retains the previous still-future provider date as an **unverified scheduled estimate**;
it does not prove the provider will replenish then. Missing or expired dates remain
unknown. No records that the owner did not manually reset, without declaring it scheduled.
No answer remains unconfirmed. A later replenishment supersedes the old prompt and
estimate. Buttons and answers survive reloads; already-answered or superseded clicks
cannot change newer observations. Disconnect/reconnect invalidates previous prompts.

Threshold receipts follow observed allowance cycles, independently of changing provider
timestamps. A decrease in used percentage opens a new observed cycle when it reaches
zero, follows the previous reported reset time, or accompanies a changed reset date.
Other decreases may be rolling-window adjustments: keep existing receipts unless the
owner confirms a manual reset. Timestamp changes alone never reopen a threshold.
These are conservative observations, not proof of scheduled versus manual replenishment;
changes entirely between polls can be missed. Up to ten windows are processed per check.

### Optional daily reminders

Daily reminders are **off by default**, independent of the existing 50/75/95%-used
threshold settings. Use `codex reminders true 10` for reminders when **10% or less
remains**; the configurable threshold accepts 0–100. `codex reminders false` turns
only these reminders off. `codex pause` stops all automatic DMs.

A fresh successful poll is required. Each limit/window can send at most one daily
reminder per 24 hours; a successfully delivered threshold alert at or below the remaining
threshold counts for that day. Recovery stops low-allowance reminders; if allowance
becomes low again, the same 24-hour delivery floor still applies, including across resets,
settings changes and restarts. Delivery failures do not consume the daily receipt and
retry on the next 15-minute poll. Failed provider checks, paused notifications and
disconnected accounts send no reminders. Windows retain independent receipts.

Banked-reset count increases still produce a private notice. When a weekly Codex window
has at most 5% remaining, a future reported reset (or retained estimate) more than four
days away, and a reported available reset credit, the cog suggests using one in Codex.
Suggestions are deduplicated per observed cycle. Future credit-grant dates remain unknown.

## Privacy and storage

Each Discord user receives a separate private Codex home directory with mode 0700. Codex
stores its renewable ChatGPT authorization there so background checks can run while the
member is offline. Account credentials are never placed in Red Config, Discord messages,
URLs, logs, source control, or another member's process environment.

Red Config stores only the Discord user ID, connection state, notification preference,
alert milestones, sent-alert keys, last-check time, bounded allowance observations and
the last reported banked-reset count. Window state keeps the last 12 samples and up to
six superseded replenishment events, including confirmation answers; at most 20 window
records are retained. Daily preferences and last successful low-allowance deliveries are
also stored. Existing connection and alert preferences are preserved. The cog does not read or store prompts,
conversations, source code, or OpenAI API keys. Disconnect and Red user-data deletion
attempt remote logout, remove the user's private Codex home, and clear their configuration.

## Live data source

Codex app-server's account/rateLimits/read response supplies each available limit name,
used percentage, window duration, and reset timestamp. Remaining percentage is calculated
as 100 minus the reported used percentage. Both legacy single-bucket and current
multi-bucket responses are supported.

Official references:

- https://learn.chatgpt.com/docs/app-server (rate limits and earned-reset fields)

- https://developers.openai.com/siwc/token-sharing-open-source
- https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server
- https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions
