# Palworld

Publish official Pocketpair Palworld announcements from Steam to Discord. Optionally show manually configured game-server connection details. The cog does not query game servers, use RCON, or require an API key.

## Source behavior

Palworld is Steam App `1623730`. Steam's public news API mixes the app's own posts with third-party articles, so this cog requests the official feed directly and independently accepts only `steam_community_announcements` records and ignores feeds such as PC Gamer and PCGamesN. Official posts currently use both `pocketpair_dev` and `pocketpair_admin`; the publisher-controlled feed is therefore more reliable than a single author name.

Steam supplies stable `gid` identifiers, timestamps, full BBCode content, original links, and artwork. A second source is not currently needed for the requested update, maintenance, event, and release announcements. Posts not published to Palworld's official Steam announcements will not be discovered.

## Setup

```text
[p]palworldset channel #palworld-updates
[p]palworldset mode card
[p]palworldset role @Palworld Updates
[p]palworldset autopost start 1
```

Setting the channel seeds the current official Steam IDs without posting them. Future matching announcements publish once, oldest to newest, across reloads and restarts. `autopost start` may optionally publish 1–10 recent matching posts without mentioning the notification role.

Delivery defaults to `card`, a compact embed with suitable Steam artwork. `article` posts longer text with up to four resized Steam images. External text cannot mention users or everyone.

## Categories

- `updates` — versions, patches, balance adjustments, and bug fixes
- `hotfixes` — posts explicitly identified as hotfixes
- `maintenance` — maintenance, downtime, and server-restart notices
- `events` — raids, campaigns, festivals, and other in-game events
- `releases` — content releases and collaborations
- `promotions` — sales, discounts, free weekends, and bundles
- `community` — polls, community features, fan art, and award posts
- `all` — every official Palworld Steam announcement

Uncertain posts receive the `official` classification and are delivered only when `all` is enabled. Categories are derived conservatively from official post titles and text; they are not Steam publication badges.

## Commands

```text
[p]palworld
[p]palworld server                   # game address and optional password
[p]palworld latest [category]
[p]palworld updates [position]       # newest is 1
[p]palworld updates list [1-10]
[p]palworldset status
[p]palworldset channel [channel]
[p]palworldset autopost start [1-10]
[p]palworldset autopost stop
[p]palworldset role [role]
[p]palworldset mode [card|article]
[p]palworldset categories [categories...]
[p]palworldset interval <5-1440>
[p]palworldset preview [category]
[p]palworldset check
```

Configuration commands require Manage Server or Red administrator access.

## Game-server details (1.0.0)

Members can run `[p]palworld server` or `[p]palworld connect` to show this Discord's
saved game IP/hostname, port and optional password **in the invoking channel**.
Passwords use click-to-reveal spoiler text. All Discord members can use the command;
Manage Server or Red administrator access is required to change configuration.

```text
[p]palworldset server address play.example.com 8211
[p]palworldset server password
[p]palworldset server
[p]palworldset server clear
```

The address accepts IPv4, IPv6 or a hostname; the game port defaults to 8211.
Use the password command's requester-only button to open a private form. Enter a new
password there, or submit an empty form to clear it. The form never prefills or echoes
the saved password, and rechecks management access on submission. The command has no
password argument, so setup does not require posting a password into chat history.
The server settings summary reports only whether a password is configured.

Connection details are manually maintained, not discovered or verified against the game
server. An unset password displays “None configured.” Each guild has separate settings;
passwords use the `palworld_server_<guild_id>` Red shared API-token namespace. Clearing
server details leaves announcement channels, filters and posting history unchanged.
Existing announcement settings and the Config identifier are preserved on upgrade.
