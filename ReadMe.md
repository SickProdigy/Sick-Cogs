# Sick-Cogs

Sick-Cogs is a Red-DiscordBot cog repository maintained for SickProdigy's Discord projects.

The repo is organized around two goals:

- Keep `main` as the stable release branch.
- Use `develop` for active work, experiments, and cogs that are still being shaped.

Contribution notes are in [CONTRIBUTING.md](CONTRIBUTING.md).

## Installation

Add this repository with Red's Downloader:

```text
[p]repo add Sick-Cogs https://github.com/SickProdigy/Sick-Cogs
```

Review the available cogs and each cog's setup message before installing:

```text
[p]repo list Sick-Cogs
[p]cog install Sick-Cogs <cog>
[p]load <cog>
```

Use `[p]cog update` to install future updates. Replace `[p]` with your bot's configured prefix when typing commands.

Image-rendering cogs that require Pillow use `Pillow>=13.0.0,<14` and require Python
3.11 or newer. Keep these requirements aligned when installing multiple cogs in one
Red environment; older cog releases may otherwise request a vulnerable Pillow downgrade.

## Available Cogs

- `avatar` - Display a Discord user's avatar as a direct, clickable image URL.
- `azerothcore` - AzerothCore/WoW server utilities using SOAP.
- `coc` - Clash of Clans clan and war status utilities.
- `dadjokes` - On-demand and scheduled random dad jokes.
- `dictionary` - English definitions, pronunciations, related words, and community slang.
- `donate` - Configurable donation information command.
- `giveaways` - Persistent button giveaways with core entry rules and weighted draws.
- `grayzonewarfare` - Gray Zone Warfare quest search with actionable wiki walkthroughs and source-linked guide images.
- `movies` - Configurable TMDb new movie release announcements.
- `navidrome` - Per-server Navidrome connections, linked users, and album announcements.
- `nsfw` - NSFW-channel-only mature media with configurable external providers.
- `pokemon` - Persistent global Pokémon catching, battles, trading, progression, and server-configured encounters.
- `reminder` - Persistent personal reminders with restart recovery and timezone-aware display.
- `rsspublisher` - Configurable RSS and Atom feed publishing and notification tools.
- `runescape` - RuneScape/OSRS player hiscores and interactive wiki lookups.

Develop-only cogs and experiments are not part of the stable Index release.

Assistant is no longer bundled or synced by Sick-Cogs. Future Assistant work may
use the creators' upstream cog or a separately reviewed contribution; the former
local fork remains recoverable from Git history. BotUpdates' optional Assistant
integration requires a separately installed compatible cog.

Current develop experiments include:

- `gameroom` — unified free-play games and Red native-game discovery.
- `gitforge` — Gitea, GitHub, and GitLab issue and repository monitoring.
- `ark` — official ARK: Survival Ascended Steam announcements.
- `rocketleague` — RLCS schedules, community tournaments and clips, and official game updates.
- `dayz` — official DayZ Steam announcements.
- `icarus` — official Icarus Steam announcements.
- `windrose` — official Windrose Steam announcements.
- `rust` — official Facepunch Rust Steam announcements.
- `minecraft` — Java/Bedrock server status and official release announcements.
- `palworld` — official Pocketpair Palworld Steam announcements.
- `imagine` — private provider-neutral AI image generation with explicit allowlisting.
- `mybb` — per-server SickProdigy MyBB browsing and publishing.
- `tickets` — private text-channel support with persistent staff controls.
- `advancedhelp` — audience-first, permission-filtered interactive Red help with a sanitized owner-only command inventory export.
- `codex` — private live Codex allowance, reset confirmations and optional daily low-allowance reminders.
- `botupdates` — collaborative, human-approved bot update announcements.
- `twitter` — native X API post announcements.
- `mtg` — experimental persistent two-player Magic rules prototype.
- `yugioh` — experimental persistent two-player Yu-Gi-Oh rules prototype.

## External Cog Sync Helper

Source links for refreshable external cog folders live in `external_cogs.json`.

Preview configured sources:

```bash
python sync_external_cogs.py --list
```

Preview a specific sync without replacing files:

```bash
python sync_external_cogs.py --only dadjokes
```

Apply updates to selected local cog folders:

```bash
python sync_external_cogs.py --apply --only dadjokes
```

Apply all configured external cog updates:

```bash
python sync_external_cogs.py --apply
```

The sync helper replaces selected local cog folders from upstream. Commit or stash local edits before using `--apply`.

## Credits

Several cogs began with, or retain portions of, work by community authors who are
listed in their cog metadata: skeith (Avatar), UltimatePancake (DadJokes), flaree
(Giveaways), Predä and aikaterna (NSFW), and TrustyJAID (RuneScape). RSSPublisher
was originally based on aikaterna's RSS cog and has since been substantially rewritten.
Their contributions remain credited regardless of current maintenance ownership. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for preserved upstream notices and links.

## License

Sick-Cogs original code is licensed under the MIT License. Third-party code keeps any license terms that apply to its original source.
