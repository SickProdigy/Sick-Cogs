# Welcome

## Guided setup (2.7.0)

Run `[p]welcomeset setup` as a Red administrator or a member with Manage Channels:

1. Choose the welcome channel.
2. Choose **Text only**, **Classic embed**, or **Composed welcome card**.
3. Use **Edit text** for the heading and first greeting. `{0.name}` inserts the member
   name and `{1.name}` inserts the server name. Other saved greeting variants remain
   available for random selection; edit them through the existing advanced editor.
4. For a card, choose left/right avatar placement and optionally set a background.
5. **Preview** privately shows the current draft using your avatar.
6. **Save** keeps current enablement; **Save & enable** starts greetings.

Preview and Cancel do not write settings. Setup rechecks manager access, channel
permissions and whether settings changed while the editor was open. A timed-out editor
cannot save. Advanced commands and the button editor at `[p]welcomeset greeting list`
remain available.

## Welcome cards

Cards combine the background, up to three joining-member avatars, a heading, member
name (or grouped member count) and greeting text into a 1080×420 PNG attachment. The
bundled space background and licensed fonts work without an external background fetch.
The old thumbnail, author row and repeated description are omitted in card mode; an
existing configured mention is still sent separately. Names and greeting text are wrapped
or shortened to fit. Missing avatars use initials; animated images use a still frame.

**Background** accepts a stable HTTPS image hosted on `sickgaming.net`,
`cdn.discordapp.com` or `media.discordapp.net`. Clear the field to restore the bundled
space background. The classic embed option also accepts `avatar`, `guild` or `splash`.
Card downloads reject redirects and oversized/invalid images. Custom backgrounds are
cached only in memory (up to eight, for one hour); member avatars are not saved as assets.
Rendering is limited to two concurrent cards.

Cards use the normal join, grouped-greeting, whisper and greeting-test paths. If a custom
background fails, the space background is used; private setup previews report that fallback.
If card rendering or attachment permission is unavailable, the existing embed is used.
The bot needs View Channel, Send Messages, Embed Links and Attach Files in the chosen
channel for normal card delivery. Goodbye messages keep their existing presentation.

Existing installations retain their current presentation until a manager changes it in
setup. Registered additive defaults preserve the Config identifier and do not rerun the
completed legacy migration. Save applies the draft in one Config transaction and keeps
unrelated greeting/goodbye options intact.


## Replacing the external Welcome cog

Sick-Cogs Welcome uses its own Config namespace. On first load it reads the legacy Trusty Welcome namespace (`144465786453`) as a one-time migration source and copies normalized guild settings into the Sick-Cogs namespace. It does not reuse the legacy namespace for normal operation.

Before replacing the external cog, review its current settings and messages. Then unload and uninstall it **without clearing Red data**, install/load Sick-Cogs Welcome, and check the owner-only migration report:

```text
[p]welcomeset migrationstatus
[p]welcomeset settings
```

The import preserves known greeting/goodbye settings, channels, enablement, grouping, whispers, bot messages and role, account-age rules, deletion behavior, filters, mention policy, and complete embed data. Malformed fields are replaced by safe defaults and recorded for review; reloads do not repeat a completed import.

Do not remove the legacy configuration until the status report and controlled greeting/goodbye tests confirm the new cog behaves as expected.
