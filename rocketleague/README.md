# RocketLeague

RocketLeague posts Rocket League Championship Series schedule updates. Once every seven
days it requests the public BLAST tournament catalog and, for at most ten newly completed
events, their official detail pages. It stores server-side snapshots in Red Config and
serves commands and guild announcements from that cache. The documented start.gg GraphQL
API remains an optional supplemental source.

## Open registration alerts

Configure the bot's start.gg token privately as described below. Anyone can run
`[p]rl tournaments open` to browse open Rocket League events, including community cups.
Use `[p]rl tournaments open online 3v3 2` for page two of online triples. Defaults follow
the server filters. Use `all all` for the unfiltered list.

- `[p]rlset signups channel #tournaments online 3v3` enables automatic digests. Omit both filters for all events. Repeat with new filters to change them.
- `[p]rlset signups` shows the channel and filters. `[p]rlset signups off` stops delivery.
- `[p]rlset signups capacity <event-id> <slots>` records an organizer-confirmed entrant limit for this server. Zero clears it. The public API reports registered entrants. When a cap and count are available, cards show remaining slots and full events are hidden.

Choose `all`, `online`, `lan`, a two-letter country code or a region
(`na`, `eu`, `sam`, `oce`, `mena`, `apac`, `ssa`), then `all`, `1v1`, `2v2`, `3v3` or `4v4`.
Regional filters use explicit title tags or region names first and organizer country
as a fallback. Country filters require country data. Online events with unknown regions
are still included in `online` and `all`. Check the organizer’s eligibility rules.

The bot checks when you enable digests and every 12 hours thereafter. It shares a
12-hour in-memory cache of up to 125 tournaments across servers and manual searches.
Each server gets at most one digest per 24 hours, only when there are unannounced
open events starting within seven days. Zero or unknown entrant counts are welcome.
The five soonest matches appear first. Only displayed events count as announced.
The delivery time and event IDs survive restarts and filter changes. Manual browsing
includes later dates. BLAST announcements use their own settings.

## Setup

1. Choose a server announcement channel:

   ```text
   [p]rlcsset channel #rlcs-news
   ```

2. The scheduler fetches BLAST when the seven-day window permits it and announces newly
   discovered or materially changed events beginning within 45 days.
3. Configure provider credentials privately when using supplemental tournaments:

   ```text
   [p]set api startgg token,YOUR_STARTGG_TOKEN
   [p]set api challonge client_id,YOUR_CLIENT_ID client_secret,YOUR_CLIENT_SECRET
   ```

   Challonge uses its OAuth client-credentials flow. No callback URL is needed because the
   bot acts only as the registered server-side application.

4. Use `[p]rlcsset status` to inspect the cache and `[p]rlcs upcoming` to display it.

## Commands

`[p]rocketleague` is the canonical user command group. Running it without a
subcommand displays a focused user card. `[p]help rocketleague` provides the complete
reference, including the separate `[p]rlcsset` administrator commands:

- `[p]rocketleague rlcs` - show the next event from the weekly BLAST cache.
- `[p]rocketleague rlcs upcoming [1-10]` - show later scheduled events.
- `[p]rocketleague rlcs recent [1-10]` - show recently completed official events retained
  prospectively from verified weekly BLAST snapshots.
- `[p]rocketleague rlcs events` (alias `list`) - list known official events with stable
  cache IDs and BLAST slugs.
- `[p]rocketleague rlcs event <start.gg URL or slug>` - optional detailed
  start.gg lookup. With no argument it lists cached official events; a listed cache ID or
  BLAST slug opens that official event without a network request.
- `[p]rocketleague rlcs results <reference>` - show official cached BLAST final standings,
  semifinal and Grand Final scores, top-rated players, post-tournament power rankings,
  tournament artwork, and event details when available; otherwise show verified placements
  from a confidently matched start.gg tournament. Ratings and power-ranking points retain
  BLAST's labels and are not presented as in-game score.

`[p]rl` is an alias for the complete `[p]rocketleague` group, so commands such as
`[p]rl tourney` and `[p]rl rlcs` follow the canonical structure. `[p]rlcs` remains a
direct shortcut to the official schedule; `[p]rlcs upcoming`, `[p]rlcs event <URL or
slug>`, and `[p]rlcs results <reference>` remain available, alongside `[p]rlcs recent` and
`[p]rlcs events`.

Completed official-event history is built prospectively from the permitted weekly BLAST
refresh; commands never make an extra BLAST request. Retention is bounded to 100 records and
one year. A weekly refresh checks at most ten newly completed retained events for structured
BLAST final-day matchup data, preserves the last good results, and rejects tied or incomplete
finals. When official detail data is unavailable, a confidently matched cached
start.gg tournament may supply verified placements with explicit attribution. Events lacking
either source retain a results-unavailable state.

Tournament URLs are configured independently for each Discord server. Administrators do
not need to choose a provider-specific command; the cog identifies the provider from the
URL:

- `[p]rocketleagueset tournamentadd <url>` - validate and save a tournament URL.
- `[p]rocketleagueset tournamentremove <id>` - remove a saved tournament by its short server ID.
- `[p]rocketleagueset tournamentrefresh [id]` - explicitly refresh one or all cached tournament records.
- `[p]rocketleagueset tournaments` - list the server’s saved tournament URLs.
- `[p]rocketleague tournaments` or `tourney`/`tourneys` - show upcoming saved tournaments.
- `[p]rocketleague tournaments recent` - show recently completed saved tournaments.

Direct start.gg and Challonge tournament URLs are supported. start.gg uses a shared
developer token; Challonge uses a shared OAuth client ID and client secret to obtain a
short-lived API v2.1 access token in memory. Adding a URL validates it and caches its public
details, including available format, entrant counts, capacity, registration status and closing time, location,
and prize information. start.gg cards also preserve tournament and per-event lifecycle state, phase schedules, team sizes, direct phase links, and the last successful refresh time without guessing missing provider fields. Normal tournament views read only the cache and make no provider
requests. Active records are refreshed automatically about once per day and duplicate provider
URLs shared across servers are fetched only once per cycle. Failed refreshes retain the previous
good cache. Completed tournaments stop refreshing.

The Challonge sandbox budget is capped at seven automatic tournament refreshes per UTC day;
each rich refresh can use one tournament request and one participant-count request. Manual
`tournamentrefresh` remains available when an organizer changes a date or status. Each server
can save up to 25 tournament URLs.

## Official game updates

Official Rocket League developer announcements are polled from Steam's machine-readable news feed once
per ten-minute cycle when at least one server subscription is due. Cards link to the canonical Steam Community post and preserve Steam paragraphs and list
items. They include publication time and artwork when the developer post provides an image;
some official posts contain no artwork. Each server keeps a bounded delivery history across
restarts. Selecting or starting a
feed remembers current posts first, so enabling the feature never floods a channel with old news.

```text
[p]rocketleagueset gameupdateschannel #rocket-league-news
[p]rocketleagueset gameupdates start
# Or post the five newest announcements while starting:
[p]rocketleagueset gameupdates start 5
```

Users can browse a full announcement card without changing automatic posting.
`[p]rocketleague updates` shows the newest, while `[p]rocketleague updates 2` shows the
second-newest. Use `[p]rocketleague updates list [1-10]` for a compact list of recent posts.

`true` is accepted in place of `start`; `false` is accepted in place of `stop`. The channel
and enable switch are independent from RLCS schedule announcements and community clips. Use
`[p]rocketleagueset gameupdates stop` to pause delivery without removing the channel or history.

## Automatic community clips

Each Discord server can follow a mix of creator feeds and general Rocket League feeds.
The cog rotates between sources, avoids reposting remembered clips, and posts the provider's
canonical URL so Discord can render its native player. It never downloads or re-uploads video.
Provider results are cached for 24 hours, while the posting interval defaults to about 12 hours
with timing jitter. The default maximum clip length is 180 seconds.

Configure a channel and add sources:

```text
[p]rocketleagueset clips channel #rocket-league-clips
[p]rocketleagueset clips sourceadd https://medal.tv/games/rocket-league
[p]rocketleagueset clips sourceadd https://medal.tv/u/creator
[p]rocketleagueset clips sourceadd twitch creator_name
[p]rocketleagueset clips sourceadd https://www.youtube.com/@creator
[p]rocketleagueset clips sourceadd https://www.youtube.com/playlist?list=PLAYLIST_ID
[p]rocketleagueset clips sources
[p]rocketleagueset clips notifications silent
[p]rocketleagueset clips enable
```

A recognized Medal, Twitch, or YouTube URL selects its provider automatically. For a bare
creator name, put `medal`, `twitch`, or `youtube` before the name. A Medal clip URL follows
that clip's creator; the Rocket League game URL follows Medal's general discovery feed.
YouTube channels are filtered by duration because YouTube does not expose a dependable
Shorts-only API flag; a dedicated clips playlist provides the most precise source.

Twitch reuses the same Red shared API credentials as the core Streams cog:

```text
[p]set api twitch client_id,YOUR_ID client_secret,YOUR_SECRET
```

YouTube uses Red's shared `youtube` API-key namespace (also recognized by core Streams):

```text
[p]set api youtube api_key,YOUR_API_KEY
```

Medal uses a developer API key stored in Red.s shared token namespace:

```text
[p]set api medal api_key,YOUR_API_KEY
```

Useful controls:

- `[p]rocketleagueset clips sourceremove <id>` - remove a source listed by `sources`.
- `[p]rocketleagueset clips interval <hours>` - set an approximate 1-168 hour interval.
- `[p]rocketleagueset clips notifications <silent|normal>` - choose delivery for automatic clips; the default is silent. Manual `postnow` posts remain normal.
- `[p]rocketleagueset clips maxlength <seconds>` - allow clips from 15-600 seconds.
- `[p]rocketleagueset clips refresh` - refresh every configured source now.
- `[p]rocketleagueset clips postnow` - post one unseen eligible clip for testing.
- `[p]rocketleagueset clips status` - display the current server settings.
- `[p]rocketleagueset clips disable` - pause posting without deleting configuration.

The separate `[p]rlcsset` group is server-administrator configuration:

- `[p]rlcsset channel #channel` - enable automatic schedule updates for a server.
- `[p]rlcsset disable` - disable automatic updates.
- `[p]rlcsset status` - show the channel and global cache timestamps.
- `[p]rlcsset postnow` - post a cache-only preview without contacting BLAST.
- `[p]rlcsset refresh` - bot-owner-only refresh that enforces the seven-day minimum.

Server administrators can also subscribe to a start.gg tournament series with a complete
league URL. League discovery uses start.gg's documented paginated league-event connection,
keeps only Rocket League events, de-duplicates their parent tournaments, and retains the last
good daily snapshot when refreshes fail:

- `[p]rocketleagueset leagueadd <https://www.start.gg/league/...>` - validate and subscribe.
- `[p]rocketleagueset leagues` - list subscription IDs, state, and cached tournament counts.
- `[p]rocketleagueset leaguerefresh [id]` - refresh one or all subscriptions now.
- `[p]rocketleagueset leaguedisable <id>` - pause refresh and hide its cached tournaments.
- `[p]rocketleagueset leagueremove <id>` - remove the subscription and its cached snapshot.

Automatic RLCS posts cover the [BLAST schedule](https://rocketleague.blast.tv/tournaments).
Use `[p]rocketleague tournaments` to browse the combined schedule. Matching events show
one BLAST listing with the start.gg link and available registration status. Direct tournament URLs take precedence
when the same start.gg tournament is also discovered through a league. Manual commands and
restarts cannot bypass the weekly BLAST refresh window or the ten-detail-page cap. A failed
catalog request records the attempt and retains the previous good schedule; individual detail
failures do not discard cached results. Announcements persist fingerprints per guild, so
unchanged events are not posted twice.

## Scope

Player rank/MMR lookup and the experimental PsyNet companion are deferred. Weekly data is
appropriate for schedules and upcoming-event reminders, not live scores or fast-changing
brackets. Those require a separately authorized higher-frequency source.
