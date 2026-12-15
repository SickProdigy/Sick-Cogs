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

- `ark` - Official ARK: Survival Ascended Steam announcements with category filters and optional role notifications.
- `advancedhelp` - Audience-first, permission-filtered interactive Red help with a sanitized owner-only command inventory export.
- `avatar` - Display a Discord user's avatar as a direct, clickable image URL.
- `azerothcore` - AzerothCore/WoW server utilities using SOAP.
- `clanker` - Base Sepolia token launches with reviewed CryptoWallet execution, token rundowns, rewards, and owner controls.
- `coc` - Clash of Clans clan and war status utilities.
- `codex` - Private live Codex allowance, reset confirmations and optional daily low-allowance reminders.
- `dadjokes` - On-demand and scheduled random dad jokes.
- `dayz` - Official DayZ Steam announcements with category filters and card or article delivery.
- `cryptowallet` - Provider-backed multichain testnet wallets with protected authorization, recovery, and sends.
- `dictionary` - English definitions, pronunciations, related words, and community slang.
- `donate` - Configurable donation information command.
- `giveaways` - Persistent button giveaways with core entry rules and weighted draws.
- `grayzonewarfare` - Gray Zone Warfare quest search with actionable wiki walkthroughs and source-linked guide images.
- `gameroles` - Interactive, tightly scoped role delegation for game and clan communities.
- `gmod` - Safe Garry's Mod server status monitoring and official Steam announcements.
- `imagine` - Private, provider-neutral AI image generation with OpenAI and managed Codex support.
- `icarus` - Official Icarus Steam announcements with category filters and card or article delivery.
- `minecraft` - Java/Bedrock server status and official release announcements.
- `movies` - Configurable TMDb new movie release announcements.
- `navidrome` - Per-server Navidrome connections, linked users, and album announcements.
- `nsfw` - NSFW-channel-only mature media with configurable external providers.
- `palworld` - Official Pocketpair Steam announcements with category filters and card or article delivery.
- `pokemon` - Persistent global Pokémon catching, battles, trading, progression, and server-configured encounters.
- `predictions` - Interactive server prediction games with optional fictional Red Bank stakes and staff-reviewed payouts.
- `reminder` - Persistent personal reminders with restart recovery and timezone-aware display.
- `rocketleague` - Cached RLCS schedules, official game updates, community tournaments, and clips.
- `rsspublisher` - Configurable RSS and Atom feed publishing and notification tools.
- `runescape` - RuneScape/OSRS player hiscores and interactive wiki lookups.
- `tokenfactory` - Protected fixed-supply Base Sepolia token deployments through Discord or external wallets.
- `wolfram` - Wolfram|Alpha text, image, and step-by-step query tools.

Develop-only cogs and experiments are not part of the stable Index release.

## Credits

Several cogs began with, or retain portions of, work by community authors who are
listed in their cog metadata: skeith (Avatar), UltimatePancake (DadJokes), flaree
(Giveaways), Predä and aikaterna (NSFW), and TrustyJAID (RuneScape). RSSPublisher and Wolfram were originally based on aikaterna's cogs; RSSPublisher has since been substantially rewritten.
Their contributions remain credited regardless of current maintenance ownership. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for preserved upstream notices and links.

## License

Sick-Cogs original code is licensed under the MIT License. Third-party code keeps any license terms that apply to its original source.
