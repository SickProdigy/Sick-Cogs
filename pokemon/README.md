# Pokemon

Persistent cross-guild Pokemon catching and wild battles for Red.

Player commands use `[p]pokemon`, with `[p]poke` and `[p]pkmn` available as shorter aliases. Setup commands use `[p]pokemonset`, with `[p]pokeset` and `[p]pkmnset` as aliases.

## Included

- One global collection per Discord user across every guild served by the same bot, shown as an alphabetical nine-Pokemon grid with private add/replace party controls.
- Exact Pokemon-for-Pokemon trading with recipient confirmation, 15-minute expiry, immutable instance validation, restart-safe settlement recovery, and automatic party repair.
- All fifteen level-1 starters from Kanto through Unova with a generated laboratory carousel and personalized received-Pokemon reveal; immutable owned-Pokemon IDs; six-member parties; ten 30-slot boxes; Pokedex tracking; and profiles.
- Opt-in spawn channels with persisted jittered timers, bounded channel-aware concurrency, randomized activity thresholds, cooldowns, repeat suppression, owner-bounded generation filters, approachable rarity tiers, 15-minute wild encounter expiry, and administrator recovery.
- Per-server encounter notification controls with silent-by-default automatic posts, ordinary Discord delivery, tightly bounded opt-in role mentions, and IANA-timezone quiet hours that suppress both notifications and role alerts without hiding encounters.
- All 649 Kanto-through-Unova species bundled from PokeAPI records for offline startup, including base experience, growth rates and supported era-compatible learnsets. Gen 3–5 content is staged as described below.
- A persisted 1-in-4,096 spawn-time shiny roll uses shiny encounter, battle, result, collection, party, profile, progression, and registration sprites without rerolling on capture.
- A generated gold six-slot horizontal party lineup with no backend ownership IDs exposed.
- Generation-aware battles persist a `standard` mechanics ruleset separately from Kanto campaign content, allowing later regions without rewriting owned Pokemon or active battles.
- Persistent level-scaled wild battles with classic Fight/Pokemon/Bag/Run menus, 436 supported move records spanning level-up, machine, tutor and egg availability through the GBA era, authentic four-move progression, PP, accuracy, physical/special damage, priority/level-scaled Speed ordering, ruleset-versioned type effectiveness, same-type attack bonuses, modern critical-hit stages and stat-stage handling, level/IV-scaled combat stats for owned and wild Pokemon, critical hits, classic effectiveness/immunity/status/progression narration, persistent standard-ruleset sleep and confusion durations, type-based status immunities, burn Attack reduction, deterministic thaw/confusion behavior, supported status/stat/healing/fixed-damage/multi-hit/drain/recoil effects, switching, fainting, deterministic action history/recovery, XP, generated personalized outcome and informative first-catch Pokedex registration cards plus evolution and move-learning reveal cards, restart-safe four-move replacement choices, species base-XP rewards, authentic growth curves, conscious-participant XP sharing, and every Gen 1 level-based evolution.
- Generation-aware HP, species catch-rate, status, and ball-modifier calculations with Poke, Great, and Ultra Ball inventory and restart-safe, idempotent settlement.
- Move audits cover every bundled entry; regional content also records excluded moves and deferred ability mechanics.
- A validated catalog-version manifest independently versions typing, stats, learnsets, evolution methods, abilities, items, weather, and terrain; battles and owned Pokemon preserve their content provenance.
- Centered encounter art with in-image name, sex, level, and HP plus generated Game Boy-inspired battle scenes, trainer-avatar victory and catch compositions, bottom-box catch messages, battle-relative defeat and escape scenes, bounded sprite/render caches, and accessible embed text.
- An interactive Pokedex with paginated lists, direct entry selection, search, filters, generation selection, progressive seen/caught detail unlocks, and selectable Retro or Compact presentation.
- Separately selectable ordered Kanto, Johto, Hoenn, Sinnoh and Unova Gym Leader challenges, persistent badges, and a trainer-profile badge case without introducing a separate trainer XP level.
- Persistent party HP/status, server-configured Pokemon Center channels, and atomic Potion/Revive recovery.
- Red user-data deletion releases affected encounters.

Collections are global only within one bot installation. Separate bots do not share data.

### Encounter message recovery

Ongoing battles retain their controls when a saved move needs a Discord-message retry. Failed repairs use exponential backoff (one minute up to one hour); a newly saved turn resets that retry delay. Reload schedules a control refresh for ongoing saved battles, including older `active` encounter records, without replaying moves or extending their expiry. Expired and completed encounters are not reopened. Claimed wild battles that time out replace the battle card with a species-specific ran-away result; Gym timeouts and staff-cleared battles also replace their old cards and remove obsolete artwork and controls. Retry and timeout processing wait for an in-progress turn and reread the current record before acting. Recovery does not recreate a deleted Discord message.

## Setup

1. Load the cog.
2. Grant Embed Links and Attach Files in spawn channels.
3. Enable a spawn channel with `[p]pokemonset channel #channel` and designate any existing healing channel with `[p]pokemonset center #chat`. Server administrators or members with Manage Server may set `[p]pokemonset centercooldown <minutes>` or restore the inherited bot-wide default with `inherit`.
Pause encounters with `[p]pokemonset disable` and resume saved channels with `[p]pokemonset enable`; you do not need to select a channel again. Enabling without a configured channel explains how to set one up. Timed mode keeps a future deadline or schedules a fresh jittered timer if the old one has passed, so resuming does not force an immediate spawn.

4. Review settings with `[p]pokemonset settings` (or `status`). Use `[p]pokemonset pace active|normal|relaxed` to apply defaults for the current mode in one command. New servers use **normal** timed settings: a 30-minute jittered timer, 15-minute encounter lifetime, 15-minute battle inactivity limit, and two simultaneous encounters. Timed presets (timer/encounter/battle/slots) are **active** 10m/5m/15m/3, **normal** 30m/15m/15m/2, and **relaxed** 60m/20m/20m/1. Activity presets (points/cooldown) are **active** 5–9/60s, **normal** 8–15/120s, and **relaxed** 18–30/300s. Bot-wide limits adjust these values; the response reports the effective settings. With default limits, timed active uses 15m rather than 10m and relaxed uses a 15m rather than 20m encounter lifetime. `[p]pokemonownerset pace <name>` applies exact timed presets with per-server owner overrides; activity floors still apply. Presets do not switch modes or change channels, notifications, Center settings, generations, or rarity. `profile` and `balanced` are no longer command choices. Existing saved settings need no migration.
5. Members choose `[p]pokemon starter bulbasaur|charmander|squirtle`.

Fine-tuning remains available: `timer`, `encountertime`, `battleexpiry`, and `concurrency` mark the saved timed pace **custom**; `threshold` and `cooldown` mark activity pace **custom**. Each mode retains its own settings, so switching with `pokemonset mode timed|activity` does not overwrite either mode's tuning. Run `pace` after switching when you want fresh defaults. Existing posted encounters keep their saved lifetimes.
6. Timed encounters bring members back without requiring existing conversation. The earlier activity system remains available with `[p]pokemonset mode activity`; restore timers with `[p]pokemonset mode timed`.
7. Review the next Kanto Gym with `[p]pokemon gym` and challenge it with `[p]pokemon gym challenge`.

Returning trainers who run bare `[p]pokemon` receive an owner-restricted illustrated main menu featuring their Discord avatar with functional Party, Collection, Pokedex, Bag, Research, Profile, Goals, Gyms, Mart, and Trade controls. The default Retro presentation and a rotating Modern Kanto box-cover presentation share the same controls; switch in place or save a preference with `[p]pokemon menustyle retro|modern`. New trainers continue directly into starter selection. Choosing a Pokemon already in the current party uses “Move to” controls and swaps positions, while boxed Pokemon use “Replace” controls. The placement prompt and buttons show each Pokemon’s level; after a successful change, the collection browser and temporary placement prompt are removed to avoid channel clutter. Collection cards, accessible lists, and selectors mark active party order as `P1` through `P6`. Modern covers include Red, Blue, Yellow, Gold, Silver, Crystal, FireRed, LeafGreen, HeartGold, SoulSilver, and the paired Let’s Go Pikachu/Eevee artwork; they are validated, cached remote presentation assets and are not bundled in this repository.

Player commands include `[p]pokemon collection`, `collection release <number>`, `pokedex`, `pokedexstyle`, `gym`, `gym challenge`, `party`, `party add`, `party remove`, `moves`, `profile [@member]`, `profilestyle retro|gold`, `bag`, `menustyle retro|modern`, `achievements`, `research`, `mart`, `buy <item> [quantity]`, `use potion <slot-or-name>`, `use revive <slot-or-name>`, `use stone <stone> <slot-or-name>`, `center`, `trade` (interactive two-trainer lobby), `trade @trainer <your collection number> <their collection number>`, and `trade give @trainer <number> [number] [number]`. Underleveled evolved Pokemon inherit the moves their pre-evolution could have learned at that level; evolving early preserves existing moves instead of granting the evolved species’ entire level-1 set. Defeating a wild Pokemon awards its species/level reward across conscious Pokemon that participated; catching awards half that ruleset-controlled reward and adds the encountered Pokemon at its wild level. Battle Bag shows live quantities for Poke, Great, and Ultra Balls plus Potions and Revives. Medicine targets an eligible party member and consumes the turn, while each ball retains its progressively stronger catch modifier. When a Pokemon already knows four moves, its next species-authentic level-up move pauses for the trainer to choose a move to forget or give up learning it; use `[p]pokemon moves` to reopen an interrupted choice. Individual Pokedex entries track seen, completed battles, defeated, caught, and escaped totals. The first successful catch of each species displays a dedicated Pokedex registration card; repeat catches skip it. SickGaming VIP membership can be linked by the bot owner to one trusted Discord guild and role. Eligible trainer profiles display a gold VIP marker in both the embed and generated card. Eligible members receive an idempotent monthly pack on their first Pokemon activity each UTC month (20 Poke Balls, 5 Great Balls, 2 Ultra Balls, 10 Potions, and 3 Revives by default) and receive 480 PC-storage slots instead of 240, in addition to the six-Pokemon party. Losing VIP never deletes Pokemon; an over-limit trainer simply cannot store another catch until the owned total falls below the normal 246-Pokemon limit, while the catch still advances Pokedex statistics and consumes the used ball. One-time collection goals at 5, 10, 25, 50, and 100 unique species award progressively stronger Poke Balls; victory goals at the same milestones award Potions and Revives. Completed-encounter goals at 10, 25, 50, 100, 250, and 500 add modest ball supplies, while type-specialist goals at 3, 5, and 10 unique species sharing a type award two Poke Balls, one Great Ball, and one Ultra Ball respectively. Dual-type species contribute once to each of their types, and repeat catches do not advance type-specialist goals. Use `[p]pokemon achievements` to view permanent milestone progress. `[p]pokemon research` shows three daily Professor tasks that reset at 00:00 UTC: complete three encounters for two Poke Balls, win two battles for two Potions, and catch one Pokemon for one Great Ball. Daily and permanent rewards are granted automatically when battles settle. The interactive Poke Mart (`mart` or `market`) shows a generated card with live configured prices, balance, bank currency, and trainer-scoped one-click purchase buttons. Multi-item command purchases accept unquoted spaced names, such as `[p]poke buy fire stone 2`. The Poke Mart also sells Poke Balls, Great Balls, Ultra Balls, Potions, and Revives through Red's configured global or server-local bank. The Mart sells all nine evolution stones. Each defaults to 5,000 credits except the Moon Stone at 25,000. Use the Bag or `[p]pokemon use stone <stone> <party-slot-or-name>` on an eligible Pokémon. Default prices are 50, 150, 300, 75, and 400 credits respectively, calibrated around Economy's default 120-credit payday; the bot owner can tune each with `[p]pokemonownerset martprice <item> <price>`. The bundled Generation 1 and 2 rosters work without a catalog download. Existing server generation selections and bot-owner restrictions are preserved. To opt an existing installation into Johto encounters, the bot owner uses `[p]pokemonownerset generations 1 2`, then each server administrator uses `[p]pokemonset generations 1 2`. New installs permit generations 1 and 2 bot-wide while server encounter defaults remain Kanto. Legendary and mythical Johto species remain gated by the existing special-species policy; starter species remain excluded from ordinary wild spawns. The bot owner can populate a later-generation cache with `[p]pokemonownerset catalogsync <1-9>`; sync selects level-up learnsets from that generation’s game versions and labels the resulting cache with its catalog release.


Evolution stones shown in `[p]pokemon bag` are interactive: choose an owned stone, then an eligible active-party Pokemon. The existing `[p]pokemon use stone` command remains available as a text fallback and can target a uniquely named boxed Pokemon.

## Encounter fairness and control

Wild cards show the species’ debut region and an example location from the games, such as **Hoenn · Routes 114 & 115 (Ruby/Sapphire)** for Swablu. The level is for this Discord encounter. The first line ends with the habitat when known. Evolution details appear on their own line. The habitat comes from PokéAPI’s `pokemon_species.csv` and English `pokemon_habitat_names.csv` at the revision linked below. These habitat categories cover the first 386 species. The channel biome still affects spawn weighting and stays hidden on the card. The game location does not restrict the server’s spawn pool. Evolution bonuses appear separately from the game location.

The bundled `encounter_locations.json` uses National Pokédex IDs. It draws on [PokéAPI encounter data](https://github.com/PokeAPI/pokeapi/tree/acf7a9d3a061c6865648e8dc6ce970ae664962fc/data/v2/csv) for Generations I–V. Examples favor early versions with encounters in the debut region and list up to two routes. Paired versions share the listed location. Some entries describe gifts, trades, fossils, breeding, evolutions or historical distributions. Availability can depend on story progress, items, season or limited events.

Timed spawning is the default: each enabled server schedules an encounter around every hour with ±20% jitter, posted to one randomly selected configured channel that does not already contain an encounter or Gym battle. Server administrators may choose a base interval from the bot-owner-configured minimum through one week; fresh installations use a 15-minute administrator floor while each server still starts at a 60-minute selected interval; the bot owner sets that floor with `[p]pokemonownerset timermin` and may explicitly override an individual server from 1 minute through one week. Servers default to one active encounter. Server administrators may choose concurrency within the bot-wide ceiling; the fresh-install ceiling is five; the bot owner sets that ceiling from one through five with `[p]pokemonownerset globalconcurrency <1-5>` and may override an individual server up to five with `[p]pokemonownerset concurrency <1-5>`. When every slot or configured channel is occupied, the due spawn waits for capacity rather than being discarded. Schedules and active-slot usage persist across restarts and are visible through `[p]pokemonset settings`. The optional activity mode counts qualifying conversation and successfully completed member commands in configured spawn channels; bot output, failed commands, and rapid repeats are ignored. It retains bounded thresholds and cooldowns for servers that prefer it. Automatic wild levels follow the highest-level Pokémon in one active trainer’s party, within two levels and bounded to 1–100. Each minute of qualifying chat or successful commands across the server in the last hour counts once per trainer. Repeated messages in one minute add no extra weight. Only configured channels trigger or receive spawns. If nobody active has a party, wild levels default to 2–5. Regional badges unlock areas and landmarks. Changing campaigns keeps your party’s range. The Gym menu shows your area and level range and lets you travel between unlocked regions. Previous area selections are ignored. Server admins can use `[p]pokeset levels 10 25` to set a server-wide range for new encounters (1–100, inclusive), `[p]pokeset levels auto` to restore activity-weighted party scaling, and `[p]pokeset status` to check the setting. After the eighth badge, **Enter** opens the next campaign with your existing party. Server generation settings and evolution minimums still govern which species can appear. Species rarity remains independent of level. Wild encounters remain open for 15 minutes by default; unattended cards are deleted by default. Server administrators may use `[p]pokemonset expiredcards keep` to retain the existing named, control-free, visibly dimmed got-away card, or `delete` to restore automatic removal. The bot owner controls that lifetime, the friendly/standard/challenging rarity curve, available generations, activity-mode floors, and whether legendary or mythical species may enter ordinary spawns. Special species are event-only by default. Manual server spawns obey the selected mode’s rate limit; the bot owner retains a testing bypass and may use `[p]pokemonset spawn shiny` to force only the shiny state while exercising the normal encounter flow.

Server controls remain under `[p]pokemonset` (aliases `pokeset` and `pkmnset`), including `encountertime <minutes|default>` for choosing or inheriting the wild-card lifetime within the bot-wide range. Automatic encounters are silent by default. Administrators may use `notifications silent|normal|role`, `notificationrole <@role|role-id|clear>`, and `quiethours <IANA-timezone> <HH:MM> <HH:MM>` (or `quiethours off`) to configure delivery. Role mode mentions only the configured opt-in role; missing roles safely fall back to silent delivery, and quiet hours always suppress notifications and role mentions while leaving the encounter visible. Bot-wide controls are separated under `[p]pokemonownerset` (aliases `pokeownerset` and `pkmnownerset`), including `viprole <guild-id> <role-id>`, `vipclear`, `vippack <balls> <great> <ultra> <potions> <revives>`, `timermin <1-10080>`, `encounterlimits <1-15> <1-15>`, `globalconcurrency <1-5>`, `globalstatus` (aliases `settings` and `status`), `encountertime <minutes>`, `globallimits <activity> <seconds>`, `globalgenerations <1-9...>`, `rarity friendly|standard|challenging`, and `specials true|false`. `globalstatus` reports only bot-wide values and command boundaries—including the configured administrator timer floor and owner override range, Center cooldown, activity floors, generations, rarity, specials, default Pokedex style, and Mart prices—while effective guild settings remain under `[p]pokemonset status`. Server battle duration defaults to 15 minutes and remains adjustable through `[p]pokemonset battleexpiry <minutes>`. The bot owner sets the inherited lifetime with `[p]pokemonownerset encountertime <minutes>` and bounds server choices with `encounterlimits`; fresh installs allow 1–15 minutes and default to 15. Bot owners can reset a development-test profile with `[p]pokemonownerset resetplayer @user confirm`; this clears that user's complete Pokemon progress only.

## Healing and persistent health

Battle HP and primary status—including remaining sleep turns—persist on owned Pokemon; confusion is volatile and clears on switching. Use `[p]pokemon center` from the server's configured Pokemon Center channel for free full-party HP, status, PP, and fainting recovery. The command shows a five-second restoration-room scene and then offers the trainer a **Collect Party** button. Healing is saved before the animation begins, so a restart or deleted message cannot strand the party. Center use has a bot-wide 30-minute per-user cooldown by default; the bot owner can set 1–1440 minutes with `[p]pokemonownerset centercooldown <minutes>`. Outside a Center, `[p]pokemon use potion <slot-or-name>` restores up to 20 HP to a conscious Pokemon and `[p]pokemon use revive <slot-or-name>` returns a fainted Pokemon at half HP. New trainers receive ten Poke Balls, three Great Balls, one Ultra Ball, five Potions, and two Revives; the versioned migration adds the new ball tiers without replacing existing inventory. Item consumption and health updates are stored together. The unrestricted development `heal` command has been removed.

## Trading

Use `[p]pokemon trade collection @trainer [page]` to inspect another trainer’s alphabetized, numbered choices before proposing an exchange.

Use `[p]pokemon trade give @trainer <number> [number] [number]` to give one to three exact Pokemon without receiving one back. Gifts require recipient confirmation, available storage at acceptance, and leave the giver with at least one Pokemon. The three-Pokemon maximum keeps bulk transfers deliberate.

Use `[p]pokemon trade @trainer <your collection number> <their collection number>` to offer one exact Pokemon for one exact Pokemon from another trainer’s alphabetized collection. The offer shows both Pokemon’s name, shiny state, sex, and level. Kadabra, Machoke, Graveler, and Haunter evolve after a completed exchange or accepted gift while retaining their level, experience, and learned moves; the completion card identifies each evolution. Both exchanges and gifts require the recipient to accept; either trainer may decline or cancel, and unanswered offers expire after 15 minutes. Pokemon reserved by one pending trade cannot be reused in another; a Discord delivery failure immediately releases both reservations. Both trainers must finish active battles before offering or accepting. Settlement is journaled before either collection changes, serialized in a stable user-lock order, replay-safe after partial storage failure, and recovered when the cog loads. The received Pokemon goes to storage unless the outgoing Pokemon was the trainer’s only party member, in which case it takes that party slot. Pending offers and unresolved settlement journals are terminally cancelled if either trainer’s data is deleted, preventing later recovery from recreating deleted profile data. Expiry, command cancellation, and data deletion also retire the original offer controls so stale buttons cannot mislead trainers.

## Trainer profile and regional Gyms

`[p]pokemon profile [@member]` displays your or another server member's generated trainer card, six-slot current-party strip with sprites, names, levels, and sex marks, badge case, Pokedex progress, collection, bag, partner level/XP, and next Gym. Gym progress follows Brock through Giovanni in order, with all eight leaders available. Each leader uses their full Red/Blue team and levels and runs as an ordered restart-safe challenge with per-knockout XP, automatic leader switching, and dedicated badge victory cards. The Gym status conceals the roster and party size; active battles reveal opponents as the leader sends them out. For an unlocked leader, the Gym status shows that leader’s original FireRed/LeafGreen battle sprite, the footer shows the server’s exact `poke gym challenge` command, and a trainer-only Challenge Leader button starts the same validated flow. Active Gym scenes place the same leader sprite in a separate framed opponent portrait and show colored Poke Balls for the current and unrevealed party slots while defeated slots are dimmed; victory cards retain a smaller leader figure. Defeat each leader to unlock the next, ending with Giovanni and the Earth Badge. Members choose their own Retro or Gold card with `[p]pokemon profilestyle retro|gold`; viewers see the trainer's saved style. Each first victory awards that leader's badge exactly once; rematches are not required for progression. Gym battles award ordinary Pokemon battle XP, cannot award or consume a caught Gym Pokemon, and occupy one server encounter slot and their channel until victory, defeat, forfeit, or expiry.

All eight Kanto challenges support restart-safe opponent parties, including Koga’s two separate Koffing slots. Existing badges and active saved battles are preserved; no profile reset is needed.

Use `[p]pokemon gym region johto` or `[p]pokemon gym region kanto` to choose your campaign. Johto follows Falkner, Bugsy, Whitney, Morty, Chuck, Jasmine, Pryce, and Clair with full Gold/Silver teams and levels. Each campaign keeps its own ordered eight badges in the existing global profile, and the trainer card shows all five badge cases (40 total). Changing regions preserves the collection, party, levels, and badges; it is blocked during an active battle. Every new trainer begins the Kanto campaign, whichever starter they choose. Eight badges in each region unlock the next campaign: Kanto → Johto → Hoenn → Sinnoh → Unova. The campaigns do not reset or scale your existing party, so choose an appropriately leveled party for the original Johto levels. Trainer move sets are bundled from FireRed/LeafGreen and Crystal party data, matched to these existing rosters. Battles use modern mechanics and the cog’s move-selection logic, rather than cartridge AI.

Johto includes fixed-level evolution, Sun Stones for Gloom → Bellossom and Sunkern → Sunflora, friendship evolution, all six held-item trade evolutions, and Tyrogue’s three stat-based branches. Evolution preserves the owned instance, existing moves, and collection. Earlier captured records retain their catalog provenance; new Gen 2 content uses `bundled-gen2-gs-v2`, whose manifest retains the previous release as its parent.

### Friendship and held-item evolution

`[p]poke friendship [party-slot-or-name]` shows friendship, the held item, and the remaining evolution requirement. Friendship starts at 70, is bounded to 255, gains one point with a positive battle XP award, and gains 5/3/2 more per level while below 100/below 200/at least 200. At 220 friendship, the next level-up can evolve Golbat, Chansey, Pichu, Cleffa, Igglybuff, or Togepi. Eevee evolves into Espeon during **04:00–17:59 UTC**, or Umbreon during **18:00–03:59 UTC**. These are explicit UTC windows across guilds. There is no passive timer, message-spam friendship farming, or fainting penalty. Level-100 Pokemon cannot trigger another level-up.

Tyrogue evolves at level 20 using the same Attack/Defense calculation as this battle engine: higher Attack gives Hitmonlee, higher Defense gives Hitmonchan, and equal stats give Hitmontop.

The illustrated Bag has trainer-only give/take controls for held items; text commands also support boxed Pokemon through a unique name: `[p]poke hold metal_coat <slot-or-name>` and `[p]poke takeitem <slot-or-name>`. Giving another item returns the old one to the Bag. Active battles and pending trades/gifts block equipment changes. The Mart sells each evolution held item for 5,000 credits by default, with the existing owner price controls:

| Held item | Evolves when traded |
| --- | --- |
| Metal Coat | Onix → Steelix; Scyther → Scizor |
| King's Rock | Poliwhirl → Politoed; Slowpoke → Slowking |
| Dragon Scale | Seadra → Kingdra |
| Upgrade | Porygon → Porygon2 |

A matching trade consumes its required item in the trade/gift settlement journal. Timed held-item evolutions consume their required item on the qualifying level-up. Completed trades reset friendship to 70. Metal Coat also boosts Steel damage by 20%; King's Rock gives qualifying damaging attacks a 10% flinch chance. The expanded held-item catalog is available on later Bag/Mart pages.

### Special moves and recovery

The original 147 Kanto and 70 Johto move records, Struggle, and 119 additional era-compatible moves form the Kanto/Johto 337-record catalog; the staged regional batch adds 99 records for 436 total. `gen2_move_audit.json` records 69 supported and two deliberately standardized entries, with no deferred Johto entries. Protect/Detect/Endure, weather, Safeguard, Spikes, trapping, Curse, Perish Song, Destiny Bond, Heal Bell, copied moves, Encore, Spite, Conversion 2, Bide, Mirror Coat, Psywave, and Psych Up have explicit saved effects. Battle embeds expose active field effects. Accuracy/evasion changes affect actual hit checks. State changes occur through battle actions, not rendering or message retries.

Sketch permanently learns a supported catalog move; Mimic is temporary and restores its original move/PP when leaving battle or syncing collection state, while preserving genuine level-up moves. Baton Pass pauses for a trainer-only party choice, saves the exact remaining opposing action, and resumes it once after selection, including across reloads and an incoming teammate fainting to Spikes. Gym opponents that switch must still have every roster member defeated. Saved turn health/status remain authoritative over the starting collection record.

Rollout locks up to five attacks and consumes PP once; Present can damage or heal; Snore requires sleep; Sacred Fire/Flame Wheel thaw the user; Pursuit intercepts a voluntary switch; Rapid Spin clears Spikes; weather changes damage, healing, and sandstorm residuals. Modern Hidden Power has fixed 60 power and the encountered Pokemon’s actual IV-derived typing. Multi-hit moves roll critical hits and secondary effects per hit; Skill Link forces five hits for ordinary two-to-five-hit moves. Future Sight retains a documented cast-time offensive snapshot and current target defense. Baton Pass also transfers Substitute, Leech Seed and Focus Energy. This is the modern singles engine; learnset content remains bounded separately from battle rules.

### Kanto battle completion and training

All 31 previously deferred Kanto move entries now have explicit battle behavior. This includes charging and underground targeting, binding and Leech Seed residuals, five-turn Reflect/Light Screen/Mist, Substitute, Counter, Disable, temporary Transform, called moves, jump crashes, explosions, recharge, rampages, Rage, Pay Day and Tri Attack. Their saved effects survive restarts. Transform never replaces the owned species, stats, ability or permanent moves. Roar/Whirlwind force replacements in trainer battles and respect Suction Cups; Teleport escapes wild encounters or pauses for a normal trainer-battle switch, preserving the exact pending opposing action without passing stat boosts.

Battle stats now use IVs, bounded EVs (252 per stat, 510 total), and nature modifiers. Conscious experience recipients earn the defeated species’ EV yield. Existing stored EV values are preserved; calculations clamp invalid legacy values without deleting records. `[p]poke stats [slot-or-name]` shows calculated stats, nature, ability, IVs and EVs. Tyrogue uses those same Attack/Defense calculations.

Abilities now participate in entry triggers, stat and accuracy changes, immunities, damage, contact, trapping, PP pressure, weather, status recovery and post-battle Pickup. Examples include Intimidate/Trace, Levitate, absorptions, Huge Power, starter boosts, Sturdy, Skill Link, Synchronize, Natural Cure, Shadow Tag and Neutralizing Gas. Wild encounters retain one deterministic genome, so their nature, ability, IVs, calculated stats and Hidden Power agree with the Pokemon received on capture. Gluttony raises pinch-berry thresholds; Sticky Hold blocks Trick, Thief/Covet and Knock Off item changes.

Pay Day awards trainer-wide Mart credit only on a won/caught encounter, through the existing replay-safe result settlement. Purchases spend that credit before Red bank currency and save the remaining credit together with the received inventory. `[p]poke stats` shows the credit balance. This credit does not deposit into a server bank, so it cannot be duplicated across global/server-local banking modes.

The Kanto/Johto completion batch includes 251 species, 16 Gyms, both Elite Fours/Champions, stronger Kanto rematches and Red. The staged expansion below adds the next three regions. Player-versus-player battles remain a separate game-system milestone. Production bot reloads and Discord acceptance are separate from automated validation.

### Expanded held items and berries

The Bag shows six owned items per page and the Mart shows up to eight unlocked items per page with trainer-only Previous/Next controls. Purchases refresh the current page. Field medicine and stones remain available while browsing; held items on crowded pages use a selector. Text purchases and `[p]poke hold <item_key> <slot-or-name>` / `[p]poke takeitem <slot-or-name>` remain available. Equipment changes reject active battles and trade reservations. Berries default to 100 credits; other added held items default to 5,000, with existing owner overrides preserved.

Supported items include type boosters, Choice Band (saved move lock and Struggle fallback), Leftovers, Shell Bell, Focus Band, Quick Claw, Scope Lens, Bright Powder/Lax Incense, Light Ball, Thick Club, Metal Powder, Lucky Punch/Stick, Macho Brace, Exp Share, Lucky Egg, Amulet Coin, Soothe Bell, Everstone, White Herb and Mental Herb. Everstone blocks level/trade evolution. Exp Share includes conscious holders in the existing equal-share experience pool; Lucky Egg multiplies its holder’s share. Amulet Coin doubles Pay Day credit when its holder participated; it does not invent trainer prize money. Soothe Bell boosts the cog’s battle/level friendship gains.

Held Oran/Sitrus berries restore HP, status berries and Lum/Persim cure their conditions, Leppa restores depleted PP, flavor berries heal with nature-dependent confusion, and pinch/Lansat/Starf berries activate at the proper HP threshold (including Gluttony). Consumption changes the owned held-item record and survives battle reload and party settlement, including losses. Berries are currently held consumables, rather than additional field-medicine controls. Wild held-item drop tables remain an acquisition follow-up. Everstone and Flame Body/Magma Armor also participate in the Day Care workflow. Trick and theft persist real item exchanges; Knock Off suppresses an item for the encounter without deleting it from ownership.

### GBA move acquisition

`move_acquisition.json` covers all 251 species: FireRed/LeafGreen level-up data is preferred, with Emerald/Crystal/Gold-Silver fallbacks when needed, and compatible machine/tutor/egg availability through Generation III. Source ordering is retained for moves learned at the same level. New Pokemon receive the current catalog; existing owned moves and stored provenance are preserved. Legacy saved encounters retain their opponent moves, and the old underleveled-evolution repair continues to use its original catalog rather than silently substituting the new one.

Use `[p]poke learnset <slot-or-name> <level|tm|hm|tutor|relearn|egg>` to inspect compatibility. Buy named TMs/HMs or tutor vouchers on the later Mart pages, then use `[p]poke teach <tm|hm|tutor|relearn> <move_key> <slot-or-name>`. Relearning requires a Heart Scale and is limited to the species’ level-up moves available at its current level. TMs, tutor vouchers and Heart Scales cost 1,000 by default; reusable HMs cost 5,000. Owner price overrides apply normally. This is Mart-based acquisition, rather than reproducing cartridge route/NPC locations or badge field-move travel gates.

Teaching validates ownership, compatibility, battle/trade locks and inventory. A four-move Pokemon opens the normal forget/give-up choice; the teaching item is charged only when the replacement is confirmed in the same profile write. Giving up costs nothing, HMs remain reusable, duplicate confirmation cannot charge twice, and `[p]poke moves` reopens the persisted choice after a restart. Egg compatibility is cataloged for the breeding milestone; it cannot be taught as a TM.

The additional move handlers cover Fly/Dive/Bounce/Razor Wind, Toxic escalation, Nightmare, Belly Drum, Attract, Sleep Talk/Assist, Taunt/Torment/Imprison, Wish/Yawn, Stockpile/Swallow/Spit Up, item exchanges/removal/recovery, role/skill copying, Magic Coat/Snatch, Hail, sports, Focus Punch/Fake Out, variable power and negative self-stat changes. Rendering never advances these effects. New captures use `bundled-gen1-gba-modern-v2` or `bundled-gen2-gba-modern-v3`; older manifest entries remain valid.

### Day Care and Eggs

Use `[p]poke daycare` for parent compatibility and the numbered Egg queue. `[p]poke daycare deposit <slot-or-name>` deposits up to two owned parents; keep another Pokemon in the active party. `[p]poke daycare withdraw <1|2>` returns a parent to the party when there is room. Deposited parents remain in your collection/capacity, retain health/status/PP/held items, and cannot be battled, traded, gifted, released, equipped, taught or placed into the party until withdrawn. Depositing/withdrawing grants no healing or passive experience.

Compatibility uses Egg Groups, sex and Ditto rules; Undiscovered-group species and two Ditto cannot breed. Eggs use the lowest family species within the 251-species boundary, including Pichu/Elekid/Tyrogue and the other Johto babies; later-generation babies are excluded. A compatible pair produces one Egg after five won/caught encounters, with at most ten Eggs waiting. Existing Eggs advance one hatch cycle per won/caught encounter, or two when a conscious active-party Pokemon has Flame Body/Magma Armor. Running, losses, idle chat and restarted/replayed battle settlement grant no cycles. This deliberately replaces cartridge walking/step rolls with battle progress.

Egg species, shiny state, IVs, nature, ability and inherited moves are rolled once from a saved seed/sequence before the Egg is shown. Three distinct IVs come from the parents; Everstone preserves a parent's nature, regular ability slots favor the species parent, and inherited moves include compatible Egg moves, shared level-up moves and compatible paternal TM/HM moves. Both parents can supply Egg moves; when breeding with Ditto, the other parent supplies paternal machine moves. These are documented modern inheritance choices within the GBA move/species catalog; there are no hidden-ability, language/Masuda or Destiny Knot systems in this batch.

Ready Eggs stay safe until `[p]poke daycare hatch <number>`. Hatching creates the pre-rolled level-1 Pokemon, records it in the Pokedex and consumes the Egg in one profile write. Full normal/VIP storage retains the ready Egg. Repeated delivery of the same hatch command cannot hatch another Egg, and a failed save retains the original queue/collection. `[p]poke daycare discard <number> confirm` frees an Egg slot. Day Care data belongs to the trainer profile and is removed by the existing user-data deletion/reset flow.

### Elite Four, Champions and Hall of Fame

`[p]poke league` shows the next opponent and a trainer-only challenge button. Use `[p]poke league challenge [kanto|johto|kanto_rematch|red]` to start or continue. Omitting the route continues the active run, otherwise it follows the selected Gym region. League and Day Care status are also available from the main menu.

Eight regional badges unlock that region’s five consecutive Elite Four/Champion battles. Kanto uses the FireRed/LeafGreen initial and stronger rematch rosters; its first Champion victory unlocks `kanto_rematch`. Johto uses the original Gold/Silver/Crystal sequence. Red’s Mt. Silver team unlocks after all 16 badges and a Johto Champion victory. Blue currently uses the Charizard variant. These are additional trainer routes; they never create extra Gym badges or replace existing badge keys.

Starting reserves the exact party as the League team for the full run. Box/party-selection changes cannot substitute a different team, and reserved members cannot be traded, gifted, released or deposited at Day Care. HP/status/PP, consumed items and progression persist between opponents; there are no automatic heals. The Center and unrelated wild/Gym battles remain unavailable during the run. Bag medicine is usable in trainer battles and between stages, while catching controls are absent and Poké Balls are rejected by the backend. A loss, forfeit or timeout ends the run; `[p]poke league abandon` releases a team between stages without healing it.

Defeating the final trainer records a bounded Hall of Fame entry and releases the team. `[p]poke league halloffame [route]` shows the last ten teams; public profiles show completed-run totals. Stage settlement checks the exact saved battle ID, so replay cannot advance another stage or duplicate titles. Recovery handles a profile committed before the encounter snapshot, a saved expiry awaiting settlement, and an orphaned start. Reapplying a completed battle cannot roll back later owned-Pokemon progress.

`trainer_loadouts.json` supplies supported moves and provided held items for all 32 Gym/League/Red trainer records (134 Pokemon). FRLG trainer IV values are converted to the modern scale. Existing Gym roster order is preserved; Giovanni retains the previously established Rhydon rather than being changed to FRLG’s Rhyhorn. Johto uses Crystal’s specified moves; League sequences retain the original party ordering. Opponents use the cog’s move-selection logic and do not use trainer medicine. Overworld routes, story scripts and NPC locations are outside this cog’s regional content model.

League roster sources: [FireRed/LeafGreen](https://pokemondb.net/firered-leafgreen/gymleaders-elitefour), [Gold/Silver](https://pokemondb.net/gold-silver/gymleaders-elitefour), and [Mt. Silver](https://bulbapedia.bulbagarden.net/wiki/Mt._Silver_Cave). Move/held-item data and portraits: [pret/pokefirered](https://github.com/pret/pokefirered) (`src/data/trainer_parties.h`, `graphics/trainers/front_pics`) and [pret/pokecrystal](https://github.com/pret/pokecrystal) (`data/trainers/parties.asm`, `gfx/trainers`).

## Pokedex styles

The Retro style is the initial bot default. The bot owner can change that with `[p]pokemonownerset pokedexstyle retro|compact`. Members can select their own style with `[p]pokemon pokedexstyle retro|compact` or return to the owner-selected default with `[p]pokemon pokedexstyle default`.

Presentation is intentionally modular: a style implements list and detail embed rendering and is registered in `POKEDEX_STYLES`. Navigation, filtering, search, generation selection, ownership checks, and unseen/seen/caught disclosure rules remain shared. Community themes must preserve those disclosure rules, remain readable on mobile, avoid proprietary assets, and retain usable embed text independent of decorative imagery. Unknown or removed style keys safely fall back to Retro.

## Cumulative regions and staged expansion (1.4.42)

Server administrators can select `[p]pokeset region kanto|johto|hoenn|sinnoh|unova`. These presets include every earlier generation: Kanto = 1, Johto = 1–2, Hoenn = 1–3, Sinnoh = 1–4, Unova = 1–5. `[p]pokeset generations 3 5` still permits exact subsets. The bot owner sets the maximum with `[p]pokemonownerset region unova`; existing installations retain their saved owner limits and each server retains its saved selection until changed. Empty intersections pause automatic encounters rather than spawning a different generation. These settings control wild appearances; global ownership, trading, starters, badges and selected Gym campaigns remain independent.

Select a campaign with `[p]poke gym region hoenn|sinnoh|unova`. Teams and levels follow original Ruby/Sapphire, Diamond/Pearl and Black/White. Tate & Liza use their original pair sequentially in the existing singles engine. Striaton's leader counters the trainer's original starter type; older profiles fall back to a retained starter record, then Cilan. Drayden/Iris share the original identical roster. All 40 badge keys are permanent and distinct, including both Icicle badges. Kanto/Johto League unlocks still require only their original badges.

The new batch adds 398 species, 24 Gym stops, nine starters, 99 supported moves and 134 unbranched level evolutions. Level-up, machine, tutor and egg-move availability is filtered to implemented moves from the selected original games; current stats, types and move categories retain modern battle rules. `regional_content.json` records excluded moves, regional evolution data and per-ability support. Deferred abilities appear as **effect pending** in stats. This is a content stage, not complete Generation III–V cartridge mechanics: breeding beyond the existing Kanto/Johto Day Care, remaining special moves/abilities, new Leagues remain future work. Regional badges now use the matching sprite artwork; Hoenn portraits use `pret/pokeruby` trainer art, and Sinnoh/Unova portraits use static first frames from the archived PokéRogue trainer atlases. Existing Kanto/Johto captured moves and catalog provenance are preserved.

Sources: [PokeAPI records](https://github.com/PokeAPI/api-data), [Ruby/Sapphire teams](https://pokemondb.net/ruby-sapphire/gymleaders-elitefour), [Diamond/Pearl teams](https://pokemondb.net/diamond-pearl/gymleaders-elitefour), [Black/White teams](https://pokemondb.net/black-white/gymleaders-elitefour), and [Hoenn portrait source](https://github.com/pret/pokeruby/tree/master/graphics/trainers). Pokémon artwork belongs to its respective owners.

## Boundaries

The playable content includes 649 species and 40 Gyms with modern singles battle rules. Kanto/Johto retain their completed GBA-era feature batch; Hoenn/Sinnoh/Unova are staged with supported moves and the explicit gaps below. PvP, weather-based encounter tables, doubles, terrain variants and cross-bot ownership remain unfinished. `move_audit.json`, `gen2_move_audit.json` and `gba_move_audit.json` record the exact per-move scope, including Future Sight’s offensive snapshot, arena-based Nature Power/Camouflage, and singles-only failure of allied-target moves. These limits are not claims of full cartridge emulation.

This is an unofficial, noncommercial fan project. It uses replaceable PokeAPI data/sprite providers, including cached Pokemon and Poke Mart item sprites; operators are responsible for reviewing provider terms and Pokemon-related intellectual-property requirements before public distribution.

Collection management confirms both Pokemon affected by a party replacement or swap, refreshes the original collection with its current page and sort, and keeps it open for further changes. Use **Done** to close the collection browser.

Gym roster reference: [Red/Blue Gym teams](https://pokemondb.net/red-blue/gymleaders-elitefour). Added leader portraits are FireRed/LeafGreen front sprites from `pret/pokefirered`, under `graphics/trainers/front_pics/leader_*_front_pic.png` (Pokemon artwork belongs to its respective owners). Trainer move sets and supplied held items are bundled separately in `trainer_loadouts.json`; the cog’s modern mechanics and move-selection logic remain independent of cartridge AI.

Johto data source: [PokeAPI API data](https://github.com/PokeAPI/api-data), `data/api/v2/pokemon/152..251`, matching species records and Gold/Silver level-up move records; current standard stats, typing and move metadata are retained. [Gold/Silver Gym roster reference](https://pokemondb.net/gold-silver/gymleaders-elitefour). Johto portraits and badge artwork come from [pret/pokecrystal](https://github.com/pret/pokecrystal), `gfx/trainers` and `gfx/trainer_card/badges.png`; grayscale source art receives transparent backgrounds during rendering.

Move metadata and EV yields: [PokeAPI API data](https://github.com/PokeAPI/api-data). Modern contact/sound/target flags and ability suppression metadata: [Pokemon Showdown data](https://github.com/smogon/pokemon-showdown/tree/master/data), MIT licensed.

### Compact Bag and regional artwork (1.4.44)

`poke bag` shows only items the trainer owns, six per page, in a compact two-column image. Page controls and medicine, stone and held-item actions use the same owned-item page. Empty bags remain usable, equipped items can still be returned, and the full purchase catalog remains in `poke mart`. Existing inventory and ownership are unchanged.

All 24 Hoenn/Sinnoh/Unova badges use the regional badge PNGs from [Trainer Cards Studio](https://github.com/jonbarrow/trainercards.studio/tree/master/public/images/badges). Missing Sinnoh/Unova portraits use a static frame from [archived PokéRogue trainer atlases](https://github.com/pagefaultgames/pokerogue/tree/aae40d224658415f394723f8c114b4c5c53b7518/public/images/trainer); extraction coordinates and sources are recorded in `assets/regional-art.json`. Striaton's portrait follows the selected leader; Opelucid shows Drayden and Iris. These are Pokémon artwork, owned by their respective rights holders. Assets are bundled locally, so rendering does not fetch them from those repositories.

### Battle graphics (1.5.21)

Run `[p]poke battlestyle` to see your current choice. Try `[p]poke battlestyle preview ds`
to see your lead facing a shiny version of its species without saving or starting a fight.
Use `[p]poke battlestyle ds` to save. Available settings are `gb` (four gray shades),
`gbc` (limited palette), `gba` (full color, default) and `ds` (landscapes with dark HP panels).
A four-point star marks shiny combatants even in monochrome.

Shared wild cards stay in color. New wild and Gym battles remember the trainer’s
choice through switches, results and reloads. Older saved battles use GBA. Menu
style and campaign progress are independent. Themes use the same cached species
sprites and original scenery across all five regions. GBA and DS terrain follows
the first matching type of the opposing species and has no effect on battle rules.

### Catch results

**Caught** counts catches of that species. **Collection** shows how many Pokémon you own after the catch, including your party, out of 246 slots (486 for VIPs). When the collection is full, the catch still counts toward your records and the card explains that the Pokémon was not stored.

### Battle controls (1.5.18)

The bot acknowledges encounter claims, moves, switches, running, Bag and medicine menus, item use and throws before waiting on storage or artwork. Wait for the card to update before choosing again. A second action while that encounter is busy gets a private notice and spends no turn, ball or medicine. Other encounters can proceed independently.

If a turn's scene takes more than half a second to render, the interaction first replaces the previous image with current text HP and controls, then attaches the completed scene. Fast renders retain one message edit. Forced switches disable Fight and Bag and show the switch instruction immediately. Moves, catches, item consumption and settlement are not replayed during rendering; failed message updates retain the saved retry marker.

### Shop departments and paged menu (1.4.46)

`poke mart` opens Supplies. All trainers can buy Poké Balls, Great Balls, Ultra Balls, Potions and Revives immediately. The menu hides empty departments. Use the dropdown to browse or search a department by name with `poke mart machines thunderbolt`. Each page shows up to eight unlocked items.

Returning trainers' `poke` menu has **Journey**, **Challenges**, and **Services** pages with Previous/Next controls. Services includes a separate six-entry paged **Commands** guide covering all visible player commands and subcommands. Style switching retains the current page, and all menu, guide and shop controls remain requester-only.

Menu artwork follows the trainer's selected `poke gym region`, independently of the server's cumulative spawn setting. Use `[p]poke menustyle retro` for regional handheld layouts. Kanto has a red woodland list, Johto a sunset tower grid, Hoenn a coastal panel, Sinnoh a snowy mountain grid and Unova an illuminated city display. Use `[p]poke menustyle modern` to switch back to cover art. Modern style uses the corresponding original games' covers (Kanto R/B/Y, Johto G/S/C, Hoenn R/S, Sinnoh D/P, Unova B/W), with a generated regional scene/partner fallback during artwork outages. Cover sources remain libretro's corresponding Game Boy, Game Boy Color, Game Boy Advance and Nintendo DS thumbnail repositories; `renderer.py::REGION_COVERS` is the active selection map. No copied game menu backgrounds are used.

### Select, then buy (1.4.47)

The Mart no longer has a Search/Clear button. Choose an item from the dropdown, then press **Buy**. Selection alone does not charge anything. Each Buy click purchases exactly one at the current price and refreshes the balance while retaining the selected item, so it can be bought repeatedly. Changing department/page clears selection; Buy is disabled until a valid item is selected. Direct command searches and bulk `poke buy` remain available.

### One trainer journey and credit-based supplies (1.4.48)

All fifteen starter choices begin in Kanto. Story campaigns unlock in order: Kanto → Johto → Hoenn → Sinnoh → Unova. Earn a region's eight Gym badges, then select the next with `poke gym region <region>`; the completed region's League remains available separately. League completion is not required to unlock the next Gym campaign. The profile footer reports ordered story progress out of 40, and Gym completion names the next campaign.

### Regional Mart stock (1.5.17)

The Mart adds stock as soon as you finish each region’s eight Gyms. You can shop before pressing Enter for the next campaign, and you keep access when you travel back. The Gym victory message announces new stock. Earlier badges count automatically.

| Stock added | Required progress | Examples |
|---|---|---|
| Kanto | Start | All basic supplies, Moon Stone, TM Thunderbolt |
| Johto | Finish Kanto | Sun Stone, Metal Coat, King’s Rock |
| Hoenn | Finish Johto | Heart Scale, berries, Deep Sea Tooth |
| Sinnoh | Finish Hoenn | Dawn Stone, Dusk Stone, Shiny Stone, Razor Claw |
| Unova | Finish Sinnoh | Prism Scale, TM Scald, TM Bulldoze |

The same unlocks govern search, Buy and bulk `poke buy`. Prices, Pay Day credits and refunds work as before. Previously owned and rewarded items stay usable even if their department is locked. This is a custom progression system. The first region for each item is listed in `mart_stock.json`. Machines and tutor vouchers follow the move’s debut generation from [PokéAPI move data](https://github.com/PokeAPI/pokeapi/blob/acf7a9d3a061c6865648e8dc6ce970ae664962fc/data/v2/csv/moves.csv).

Server generation/region settings still control only wild encounters: an all-generation server can spawn newer species, and those Pokémon may battle Kanto Gyms. Existing Pokémon, items, badges and League history are preserved. Already-owned or rewarded supplies remain usable regardless of purchase unlocks. Out-of-order badges earned before this change remain saved and count when earlier gaps are filled. A saved campaign selection beyond the unlocked story frontier displays/starts the earliest unfinished campaign without rewriting that selection or the badges. Already-running battles settle normally; an existing Johto League run can finish even if its profile predates the Kanto prerequisite. No profile reset or bulk data migration is performed.

### Battle delivery latency (1.4.49)

New-species catches include a **New Pokedex entry** notice in the saved battle result,
so the initial text update identifies a first catch before the separate registration
artwork is ready. Slow battle artwork still clears the previous image and publishes
current HP/state/controls after the existing half-second grace. Artwork gets at most
five further seconds; a timeout keeps the authoritative text and releases the turn
instead of holding action locks indefinitely for optional images.

Gym/result trainer avatars have a one-second fetch budget and a bounded five-minute
memory cache, with short negative caching when unavailable. Sprite/item/cover cache
reads, image verification, atomic writes and cache pruning run in worker threads.
Concurrent cache fills use separate temporary files. These measures reduce rendering
and storage delays within the cog; Discord or host-wide event-loop stalls can still
increase observed delivery time. Collection, catch, XP and battle rules are unchanged.

### Shiny odds (1.5.20)

Bot owners can check both rates and switches with `[p]pokemonownerset shinyodds`.
Use `[p]pokemonownerset shinyodds weekend 8` or `[p]pokemonownerset shinyodds holiday 32`
to set the bot-wide defaults again. Choose 1, 2, 4, 8, 16, 32 or 64 times the normal
1/4,096 rate. Changes affect new wild encounters immediately, including during an
active event. Changing a rate leaves both event switches unchanged.

Use `[p]poke spawnstats` to see this server's automatic wild spawns and shinies.
The percentages show observed results. `[p]poke events` shows the configured odds.
Totals start at the first automatic spawn after installation or upgrade and survive
reloads. Normal, weekend and holiday totals include all tracked periods. During
an event, a separate line shows just that window. Each successful timed or activity
spawn counts once, even if nobody claims it. Manual tests and restored cards
do not add to the totals. Only aggregate counts and timestamps are stored.

### Shiny Weekend and announcements (1.5.0)

The bot owner enables the recurring event with `[p]pokemonownerset shinyweekend true`.
Friday 5 PM through Monday midnight in America/New_York (Sunday night), new wild
encounters default to 8× shiny odds (1/512). Daylight saving time is
observed. The feature defaults off. `[p]poke events` shows current odds and timing.
Existing encounters retain their original shiny roll; Eggs and starters are unaffected.

Server managers subscribe with `[p]pokeset announcements channel #pokemon-news`
and unsubscribe with `[p]pokeset announcements disable`. The bot needs View Channel,
Send Messages, and Embed Links there. Subscription starts with future notices only.
Start/end notices and bundled cog-version notes are checked every minute in a separate
background task. Failed sends retain their markers for retry; reloads do not normally
repeat delivered notices. A crash between sending and saving can repeat a notice.
Events missed entirely while offline are not replayed. No mentions are allowed.

`[p]pokemonownerset announce Your update here` queues an owner-written announcement
for opted-in servers on this bot instance. The latest 20 posts are retained; up to
three queued posts per server are delivered each minute. Independent bot installations
receive bundled version notes when upgraded; they do not share a remote news feed.
No channel is subscribed and no production event is enabled automatically.

### Automatic U.S. Shiny Holidays (1.5.1)

Enable once with `[p]pokemonownerset shinyholiday true`. No dates are needed:
the built-in calendar repeats yearly, including movable holidays. It covers New
Year's Day, Martin Luther King Jr. Day, Valentine's Day, Presidents Day, Easter,
Memorial Day, Juneteenth, Independence Day, Labor Day, Columbus Day / Indigenous
Peoples' Day, Halloween, Veterans Day, Thanksgiving, and Christmas Day.

Each event runs from midnight three days before the holiday through midnight
four days after it (seven calendar days, holiday in the middle), in America/New_York
with daylight saving observed. Actual holiday dates are used, rather than substitute
weekday days off. Touching/overlapping windows join into one continuous event, so
Christmas and New Year's run December 22 through January 4, ending January 5.

New wild encounters default to **32× shiny odds (1/128)** during holiday weeks.
Holiday odds take priority over Shiny Weekend. Outside them, the weekend schedule or
normal 1/4,096 odds resumes. `[p]poke events` shows current odds, holiday names,
and the next holiday window. `[p]pokemonownerset shinyholiday false` disables the
calendar. It defaults off. Announcement subscribers get automatic start/end notices;
existing encounters, Eggs, and starters keep their original shiny results.

Calendar rules follow [OPM's recurring federal holiday dates](https://www.opm.gov/frequently-asked-questions/pay-and-leave-faq/pay-administration/what-are-federal-holidays/)
and [USNO's Gregorian Easter calculation](https://aa.usno.navy.mil/faq/easter).
Valentine's Day and Halloween are additional game events. Dates are computed locally;
no external holiday service, annual setup, or new dependency is required.

### Collection party management and badge colors (1.5.3)

Managing a Pokémon stays in the collection's existing message, including private
menus. Choose a Pokémon and a party slot; the collection then refreshes in place,
retaining its page and sort order and showing the saved party markers. Back to
collection cancels a choice without changing the party. Release confirmation,
Keep Pokémon, and completed releases also return to the same collection page.
The panel acknowledges before rendering and clears the previous controls/art;
a slow/unavailable preview leaves a retry button without repeating a saved move.

Earned Kanto badges use individual colors. Unearned badges appear as muted silhouettes on menu and trainer cards.

### Level-up evolutions

Magikarp evolves into Gyarados on its first level-up at or above level 20. A higher-level catch can evolve by gaining one more level. An Everstone blocks level-up evolution. Use `[p]poke friendship <party slot or name>` to see a Pokémon’s requirement.

Seven Sinnoh-era evolutions require a known move. Lickitung needs Rollout, Aipom needs Double Hit, and Tangela, Yanma and Piloswine need Ancient Power. Bonsly and Mime Jr. need Mimic. These moves use their Diamond/Pearl learn levels. Use `[p]poke learnset <slot> relearn` to see available moves and `[p]poke teach relearn <move_key> <slot>` with a Heart Scale to recover a missed move. Level up after teaching it. Accepting a move offered by the level-up itself can trigger evolution immediately.

Mantyke evolves into Mantine when it levels up with Remoraid in the same party. Remoraid can stay on the bench.

Use evolution stones from the Bag or with `[p]poke use stone <stone> <slot>`. The Mart sells all nine stone types used through Unova. Dawn Stones evolve male Kirlia into Gallade and female Snorunt into Froslass. The friendship command lists stone options alongside other supported methods.

### Completing evolution families through Unova

All 320 species-to-species evolutions among National Pokédex #001–649 have a playable method. The cog uses the methods available by Black/White alongside its existing battle rules. The species catalog tracks one entry per National Pokédex number, including one entry for Wormadam. Phione hatches in the games and has no evolution link to Manaphy.

- **Trade.** Boldore and Gurdurr evolve on transfer. Karrablast and Shelmet must be exchanged for each other. Both evolve unless either holds an Everstone. Giving one away does not satisfy the paired trade.
- **Trade items.** Buy the item at the Mart, give it to the Pokémon, then trade. Rhydon needs a Protector, Electabuzz an Electirizer, Magmar a Magmarizer, Porygon2 a Dubious Disc, Dusclops a Reaper Cloth, and Feebas a Prism Scale. Clamperl becomes Huntail with a Deep Sea Tooth or Gorebyss with a Deep Sea Scale.
- **Friendship.** Azurill, Munchlax, Buneary, Woobat and Swadloon evolve on level-up at 220 friendship. Budew and Riolu also require daytime, and Chingling requires night. Day runs from 04:00 through 17:59 UTC.
- **Held items on level-up.** Happiny needs an Oval Stone during the day. Gligar needs a Razor Fang at night and Sneasel needs a Razor Claw at night.
- **Landmarks.** Unlocked landmarks appear automatically among wild encounters at the current level range. Level up in a wild battle at the named location. Sinnoh and Unova each offer a Moss Rock at one local badge, a magnetic area at four and an Ice Rock at six. Eevee becomes Leafeon at the Moss Rock and Glaceon at the Ice Rock, taking precedence over friendship. Magneton and Nosepass evolve at Mt. Coronet or Chargestone Cave.
- **Branches.** Wurmple’s stable individual value determines its level-7 branch. Female Burmy becomes Wormadam and male Burmy becomes Mothim at level 20. Female Combee becomes Vespiquen at level 21. Kirlia and Snorunt can follow their standard level-up paths or use a Dawn Stone if eligible.
- **Nincada.** Level it up to 20 or higher to get Ninjask. Leave room in both party and collection and keep a regular Poké Ball in the Bag to receive Shedinja when the battle settles. The shell costs one ball and does not copy Ninjask’s held item.

### Private archive sprites

The default provider remains public until a bot owner enables a private archive. The bot host must be able to reach the archive’s HTTPS origin and verify its certificate. Sign in to the archive website as an administrator, open **Admin Area → API clients**, and create a dedicated read-only service token. Use separate clients for the test bot and production.

1. Run `[p]pokeownerset archive setup <https-origin>` in a server. Click **Set API token** and enter the token in Red’s owner-only form. Never paste the key into a channel message. Red stores it as a shared API token scoped to that origin.
2. Run `[p]pokeownerset archive test`. This makes eight fresh API requests for #1 and #1025, front/back and normal/shiny, and checks the returned PNGs. It works before enabling the provider. A 401/403 means to check the key or its permissions. A 404 means a variant is missing. A 503 means the archive could not serve the stored asset. Redirects are refused.
3. Run `[p]pokeownerset archive enable true` to verify the connection and select archive-only numbered sprites. Run `[p]pokeownerset archive` to see the current origin and mode. To rotate a key, repeat setup for the same origin and run the test before revoking the previous key. Use `[p]pokeownerset archive enable false` to return to public sprites.

Both providers share the Pokémon cog’s existing `sprites/` directory and its 500-PNG limit, including item PNGs. Archive mode validates existing files by species, side and shiny state and fetches missing or invalid variants from the configured archive. Connection tests always contact the archive. During an outage, warm sprites work and unavailable cold sprites can leave a card text-only. Pokédex and fallback artwork use Discord attachments in archive mode. Item sprites, game covers, and catalog synchronization retain their separate providers. Browser External Sign-In is for people managing the archive; the bot authenticates directly with its service token.
