# Gray Zone Warfare

Find Gray Zone Warfare quests, actionable walkthrough steps, and source images without leaving Discord to search manually.

## Commands

```text
[p]grayzonewarfare quest <quest name or keywords>
[p]gzw quest <quest name or keywords>
[p]gzw task <quest name or keywords>
```

Exact titles open directly. Partial terms and common spelling variations use local ranking across the current quest catalog. Every non-exact search shows up to five possible matches in a requester-only selection menu, including task giver and location. No walkthrough is displayed until the player chooses a quest, even when only one candidate is found. Common connecting words alone do not qualify a match. If none is right, use the provided full wiki search link; the source catalog may be missing a quest. After matching the task, the cog fetches that page's structured Guide section (or the article body for guide-only pages without sections) through Fandom's MediaWiki API. Results show required-item names, quantities, provided status, faction restrictions, and notes from the Guide’s Required Items tables, with the first available item icon as a thumbnail. Results prioritize the mission check and actionable completion steps, can display up to ten sourced guide images after filtering inventory key/sample art, placeholders, and wiki decorations, and keep the full wiki page one click away.

## Source and limitations

The cog combines the public GZW Data API’s `tasks`, `contract`, and `task_guides` datasets for discovery, deduplicating normalized titles and preferring structured task fields. This API is a third-party import of the community wiki, rather than a direct complete wiki index. It then uses the selected Fandom wiki's supported MediaWiki API to request that page's Guide section, or its article body when the provider explicitly classifies it as a guide-only page without sections. Each result links to the source page and displays its API data-snapshot date. Fields may include task giver, location, task type, objectives, faction-specific wording, walkthrough steps, and up to ten guide images. Raw guide-dataset text is not rendered as instructions because it can contain unprocessed wiki markup. If a page has no structured Guide section or guide enrichment is unavailable, the cog keeps the sourced mission summary and direct page link instead of inventing steps.

Gray Zone Warfare is updated frequently. Quest names, locations, faction wording, and objectives can change after game patches, and community wiki pages may lag behind. Treat the linked page and displayed data-snapshot date as the source of record. The cog reports unavailable or unparseable pages instead of generating missing steps.

No API key or inbound network access is required. The bot needs outbound HTTPS access to `gzw-data.dev` and `gray-zone-warfare.fandom.com`. It does not scrape rendered pages or require a Fandom login; guide enrichment uses the public MediaWiki API.

## Caching and privacy

Search terms are matched locally against the cached GZW Data quest catalog. Task results and selected guide sections are cached only in memory for up to 10 minutes, with at most 128 cached searches, and are discarded when the cog unloads or the bot restarts. The cog does not persistently store user data or search history. Live requests are throttled globally and command use is rate-limited per user.

## Attribution

Quest records are supplied by the GZW Data API from Gray Zone Warfare Wiki community data. Gray Zone Warfare is developed by MADFINGER Games. This cog is unofficial and is not affiliated with MADFINGER Games or Fandom.

Quest results use at most ten embeds in one message, with the first image sharing the mission summary embed. Additional images remain available on the linked wiki page. Captions are shortened when needed to keep combined embed text within Discord’s 6,000-character limit; mission guidance takes priority.
