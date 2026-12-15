import re
from datetime import datetime, timedelta, timezone
from random import choice as rand_choice
from typing import List, Optional, Pattern, Union, cast

import discord
from red_commons.logging import getLogger
from redbot import VersionInfo, version_info
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.i18n import Translator, cog_i18n
from redbot.core.utils.chat_formatting import humanize_list

from .cards import CardRenderer

RE_CTX: Pattern = re.compile(r"{([^}]+)\}")
RE_POS: Pattern = re.compile(r"{((\d+)[^.}]*(\.[^:}]+)?[^}]*)\}")
_ = Translator("Welcome", __file__)
log = getLogger("red.Sick-Cogs.Welcome")


@cog_i18n(_)
class Events:
    def __init__(self):
        self.bot: Red
        self.config: Config
        self.joined: dict
        self.today_count: dict

    @staticmethod
    def transform_arg(result: str, attr: str, obj: Union[discord.Guild, discord.Member]) -> str:
        attr = attr[1:]  # strip initial dot
        if not attr:
            return str(obj)
        raw_result = "{" + result + "}"
        # forbid private members and nested attr lookups
        if attr.startswith("_") or "." in attr:
            return raw_result
        return str(getattr(obj, attr, raw_result))

    async def convert_parms(
        self,
        member: Union[discord.Member, List[discord.Member]],
        guild: discord.Guild,
        msg: str,
        is_welcome: bool,
    ) -> str:
        results = RE_POS.findall(msg)
        raw_response = msg
        user_count = self.today_count[guild.id] if guild.id in self.today_count else 1
        raw_response = raw_response.replace("{count}", str(user_count))
        has_filter = self.bot.get_cog("Filter")
        filter_setting = await self.config.guild(guild).FILTER_SETTING() or "[Redacted]"
        if isinstance(member, list):
            username = humanize_list(member)
        else:
            username = str(member)
        for result in results:
            param = "{" + result[0] + "}"
            if int(result[1]) == 1:
                param = self.transform_arg(result[0], result[2], guild)
            elif int(result[1]) == 0:
                if isinstance(member, discord.Member):
                    param = self.transform_arg(result[0], result[2], member)
                else:
                    params = []
                    for m in member:
                        params.append(self.transform_arg(result[0], result[2], m))
                    if len(params) > 1:
                        param = humanize_list(params)
                    else:
                        param = params[0]
            raw_response = raw_response.replace("{" + result[0] + "}", param)
        if has_filter:
            if version_info < VersionInfo.from_str("3.5.10"):
                bad_name = await has_filter.filter_hits(username, guild)
            else:
                bad_name = await has_filter.filter_hits(guild, username)
            if bad_name:
                for word in bad_name:
                    raw_response = re.sub(rf"(?i){word}", filter_setting, raw_response)
                    if isinstance(member, list):
                        raw_response = re.sub(
                            "|".join(m.mention for m in member), filter_setting, raw_response
                        )
                    else:
                        raw_response = re.sub(
                            rf"(?i){member.mention}", filter_setting, raw_response
                        )
        if await self.config.guild(guild).JOINED_TODAY() and is_welcome:
            raw_response = _("{raw_response}\n\n{count} users joined today!").format(
                raw_response=raw_response, count=user_count
            )
        return raw_response

    async def make_embed(
        self,
        member: Union[discord.Member, List[discord.Member]],
        guild: discord.Guild,
        msg: str,
        is_welcome: bool,
        settings=None,
    ) -> discord.Embed:
        EMBED_DATA = settings["EMBED_DATA"] if settings is not None else await self.config.guild(guild).EMBED_DATA()
        converted_msg = await self.convert_parms(member, guild, msg, is_welcome)
        has_filter = self.bot.get_cog("Filter")
        username = str(member)
        if has_filter:
            replace_word = await self.config.guild(guild).FILTER_SETTING() or "[Redacted]"
            if version_info < VersionInfo.from_str("3.5.10"):
                bad_words = await has_filter.filter_hits(username, guild)
            else:
                bad_words = await has_filter.filter_hits(guild, username)
            if bad_words:
                for word in bad_words:
                    username = username.replace(word, replace_word)
        em = discord.Embed(description=converted_msg[:4096])
        colour = EMBED_DATA.get("colour", 0)
        goodbye_colour = EMBED_DATA.get("colour_goodbye", 0)
        em.colour = colour
        if not is_welcome:
            em.colour = goodbye_colour or colour

        if EMBED_DATA["title"]:
            em.title = await self.convert_parms(member, guild, EMBED_DATA["title"], False)
        if EMBED_DATA["footer"]:
            em.set_footer(
                text=await self.convert_parms(member, guild, EMBED_DATA["footer"], False)
            )
        if EMBED_DATA["thumbnail"]:
            url = EMBED_DATA["thumbnail"]
            if url == "guild":
                url = str(guild.icon.url) if guild.icon else ""
            elif url == "splash":
                url = str(guild.splash) if guild.splash else ""
            elif url == "avatar":
                url = str(member.display_avatar) if isinstance(member, discord.Member) else ""
            em.set_thumbnail(url=url)
        if EMBED_DATA["image"] or EMBED_DATA["image_goodbye"]:
            url = ""
            if EMBED_DATA["image"] and is_welcome:
                url = EMBED_DATA["image"]
            if EMBED_DATA["image_goodbye"] and not is_welcome:
                url = EMBED_DATA["image_goodbye"]
            if url == "guild":
                url = str(guild.icon.url) if guild.icon else ""
            elif url == "splash":
                url = str(guild.splash) if guild.splash else ""
            elif url == "avatar":
                url = str(member.display_avatar) if isinstance(member, discord.Member) else ""
            em.set_image(url=url)
        if EMBED_DATA["icon_url"]:
            url = EMBED_DATA["icon_url"]
            if url == "guild":
                url = str(guild.icon.url) if guild.icon else ""
            elif url == "splash":
                url = str(guild.splash) if guild.splash else ""
            elif url == "avatar":
                url = str(member.display_avatar) if isinstance(member, discord.Member) else ""
            em.set_author(name=username, icon_url=url)
        if EMBED_DATA["timestamp"]:
            em.timestamp = datetime.now(timezone.utc)
        if EMBED_DATA["author"] and isinstance(member, discord.Member):
            em.set_author(name=username, icon_url=str(member.display_avatar))
        return em

    async def message_payload(self, member, guild, msg, is_welcome=True, *, settings=None, target=None):
        preview = settings is not None
        settings = settings if settings is not None else await self.config.guild(guild).all()
        if not settings['EMBED']:
            return {'content': await self.convert_parms(member, guild, msg, is_welcome)}
        attach = not hasattr(target, 'permissions_for') or target.permissions_for(guild.me).attach_files
        if is_welcome and settings.get('CARD_ENABLED') and attach:
            try:
                if not hasattr(self, '_card_renderer'):
                    self._card_renderer = CardRenderer()
                members = member if isinstance(member, list) else [member]
                text = await self.convert_parms(member, guild, msg, True)
                def mention_name(match):
                    found = guild.get_member(int(match.group(1)))
                    return found.display_name if found else 'member'
                def plain_card_text(value):
                    value = re.sub(r'<@!?(\d+)>', mention_name, value)
                    def channel_name(match):
                        channel = guild.get_channel(int(match.group(1)))
                        return '#' + channel.name if channel else '#channel'
                    value = re.sub(r'<#(\d+)>', channel_name, value)
                    value = re.sub(r'<a?:([A-Za-z0-9_]+):\d+>', r':\1:', value)
                    return discord.utils.remove_markdown(value)
                text = plain_card_text(text)
                title = await self.convert_parms(member, guild, settings['EMBED_DATA'].get('title') or 'Welcome!', False)
                title = plain_card_text(title)
                names = []
                name_filter = self.bot.get_cog('Filter')
                for person in members[:3]:
                    name = person.display_name
                    if name_filter:
                        if version_info < VersionInfo.from_str('3.5.10'):
                            hits = await name_filter.filter_hits(name, guild)
                        else:
                            hits = await name_filter.filter_hits(guild, name)
                        replacement = await self.config.guild(guild).FILTER_SETTING() or '[Redacted]'
                        for word in hits:
                            name = re.sub(re.escape(word), lambda match: replacement, name, flags=re.IGNORECASE)
                    names.append(name)
                names.extend(['member'] * max(0, len(members)-3))
                image = await self._card_renderer.compose(members, guild.name, text, title, settings.get('CARD') or {}, names=names)
                file = discord.File(image, filename='welcome.png', description=text[:1024])
                embed = discord.Embed().set_image(url='attachment://welcome.png')
                if preview and getattr(image, 'welcome_background_fallback', False):
                    embed.set_footer(text='Custom background unavailable; this preview uses the space background.')
                return {'embed': embed, 'file': file}
            except Exception as exc:
                log.warning('Welcome card could not be rendered; using the configured embed (%s).', type(exc).__name__)
        return {'embed': await self.make_embed(member, guild, msg, is_welcome, settings=settings)}

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        guild = member.guild
        if guild is None:
            return
        if await self.config.guild(guild).PENDING() and member.pending:
            log.debug("Ignoring member join %r to wait for pending", member)
            return
        await self.check_member_join(member)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        guild = after.guild
        if await self.config.guild(guild).PENDING():
            if before.pending and not after.pending:
                await self.check_member_join(after)

    async def check_member_join(self, member: discord.Member):
        guild = member.guild
        if guild is None:
            return
        if not await self.config.guild(guild).ON():
            return
        if await self.bot.cog_disabled_in_guild(self, guild):
            return
        if member.bot and await self.config.guild(guild).BOTS_MSG() is not None:
            return await self.bot_welcome(member, guild)
        td = timedelta(days=await self.config.guild(guild).MINIMUM_DAYS())
        if (datetime.now(timezone.utc) - member.created_at) <= td:
            log.info("Member joined with an account newer than required days.")
            return
        has_filter = self.bot.get_cog("Filter")
        filter_setting = await self.config.guild(guild).FILTER_SETTING()
        if has_filter and filter_setting is None:
            if version_info < VersionInfo.from_str("3.5.10"):
                if await has_filter.filter_hits(member.name, guild):
                    log.info("Member joined with a bad username.")
                    return
            else:
                if await has_filter.filter_hits(guild, member.name):
                    log.info("Member joined with a bad username.")
                    return

        if datetime.now(timezone.utc).date() > self.today_count["now"].date():
            self.today_count = {"now": datetime.now(timezone.utc)}
            # reset the daily count when a user joins the following day or when the cog is reloaded

        if guild.id not in self.today_count:
            self.today_count[guild.id] = 1
        else:
            self.today_count[guild.id] += 1

        if await self.config.guild(guild).GROUPED():
            if guild.id not in self.joined:
                self.joined[guild.id] = []
            log.debug("member joined")
            if member not in self.joined[guild.id]:
                return self.joined[guild.id].append(member)
        await self.send_member_join(member, guild)

    async def bot_welcome(self, member: discord.Member, guild: discord.Guild):
        bot_welcome = await self.config.guild(guild).BOTS_MSG()
        bot_role = await self.config.guild(guild).BOTS_ROLE()
        msg = bot_welcome or rand_choice(await self.config.guild(guild).GREETING())
        channel = await self.get_welcome_channel(member, guild)
        is_embed = await self.config.guild(guild).EMBED()
        mentions = await self.config.guild(guild).MENTIONS()
        allowed_mentions = discord.AllowedMentions(**mentions)

        if bot_role:
            try:
                role = cast(discord.abc.Snowflake, guild.get_role(bot_role))
                await member.add_roles(role, reason=_("Automatic Bot Role"))
            except Exception:
                log.error(
                    "welcome.py: unable to add  a role. %s %s",
                    bot_role,
                    member,
                    exc_info=True,
                )
            else:
                log.debug("welcome.py: added %s role to bot, %s", role, member)
        if bot_welcome:
            # finally, welcome them
            if not channel:
                return
            if is_embed and channel.permissions_for(guild.me).embed_links:
                payload = await self.message_payload(member, guild, msg, True, target=channel)
                if await self.config.guild(guild).EMBED_DATA.mention():
                    await channel.send(member.mention, **payload, allowed_mentions=allowed_mentions)
                else:
                    await channel.send(**payload, allowed_mentions=allowed_mentions)
            else:
                await channel.send(
                    await self.convert_parms(member, guild, bot_welcome, True),
                    allowed_mentions=allowed_mentions,
                )

    async def get_welcome_channel(
        self, member: Union[discord.Member, List[discord.Member]], guild: discord.Guild
    ) -> Optional[discord.TextChannel]:
        # grab the welcome channel
        # guild_settings = await self.config.guild(guild).guild_settings()
        c_id = await self.config.guild(guild).CHANNEL()
        channel = cast(Optional[discord.TextChannel], guild.get_channel(c_id))
        only_whisper = await self.config.guild(guild).WHISPER() is True
        if channel is None:  # complain even if only whisper
            if c_id is not None:
                await self.config.guild(guild).CHANNEL.set(None)
            if not only_whisper:
                log.info(
                    "welcome.py: Channel not found. It was most likely deleted. User joined: %s",
                    member,
                )
                return None
            else:
                # We will not complain here since some people only want the bot to whisper at times
                return None
        # we can stop here

        if not channel.permissions_for(guild.me).send_messages:
            log.info("Permissions Error. User that joined: %s", member)
            log.info(
                "Bot doesn't have permissions to send messages to %s's $%s",
                guild.name,
                channel.name,
            )
            return None
        return channel

    async def send_member_join(
        self, member: Union[discord.Member, List[discord.Member]], guild: discord.Guild
    ) -> None:
        only_whisper = await self.config.guild(guild).WHISPER() is True
        channel = await self.get_welcome_channel(member, guild)
        msgs = await self.config.guild(guild).GREETING()
        if not msgs:
            return
        msg = rand_choice(msgs)
        is_embed = await self.config.guild(guild).EMBED()
        delete_after = await self.config.guild(guild).DELETE_AFTER_GREETING()
        save_msg = None
        mentions = await self.config.guild(guild).MENTIONS()
        allowed_mentions = discord.AllowedMentions(**mentions)

        if await self.config.guild(guild).DELETE_PREVIOUS_GREETING():
            old_id = await self.config.guild(guild).LAST_GREETING()
            if channel is not None and old_id is not None:
                old_msg = None
                try:
                    old_msg = await channel.fetch_message(old_id)
                except discord.errors.NotFound:
                    pass
                except discord.errors.Forbidden:
                    await self.config.guild(guild).DELETE_PREVIOUS_GREETING.set(False)
                if old_msg:
                    await old_msg.delete()
        # whisper the user if needed
        if not await self.config.guild(guild).GROUPED():
            if await self.config.guild(guild).WHISPER():
                try:
                    if is_embed:
                        payload = await self.message_payload(member, guild, msg, True, target=member)
                        if await self.config.guild(guild).EMBED_DATA.mention():
                            await member.send(member.mention, **payload)  # type: ignore
                        else:
                            await member.send(**payload)  # type: ignore
                    else:
                        converted = await self.convert_parms(member, guild, msg, True)
                        await member.send(converted)  # type: ignore
                except discord.errors.Forbidden:
                    log.info(
                        "welcome.py: unable to whisper %s. Probably doesn't want to be PM'd",
                        member,
                    )
                except Exception:
                    log.error("error sending member join message", exc_info=True)
        if only_whisper:
            return
        if not channel:
            return
        if is_embed and channel.permissions_for(guild.me).embed_links:
            payload = await self.message_payload(member, guild, msg, True, target=channel)
            if await self.config.guild(guild).EMBED_DATA.mention():
                if await self.config.guild(guild).GROUPED():
                    members = cast(List[discord.Member], member)
                    save_msg = await channel.send(
                        humanize_list([m.mention for m in members]),
                        **payload,
                        delete_after=delete_after,
                        allowed_mentions=allowed_mentions,
                    )
                else:
                    member = cast(discord.Member, member)
                    save_msg = await channel.send(
                        str(member.mention),
                        **payload,
                        delete_after=delete_after,
                        allowed_mentions=allowed_mentions,
                    )
            else:
                save_msg = await channel.send(
                    **payload,
                    delete_after=delete_after,
                    allowed_mentions=allowed_mentions,
                )
        else:
            save_msg = await channel.send(
                await self.convert_parms(member, guild, msg, True),
                delete_after=delete_after,
                allowed_mentions=allowed_mentions,
            )
        if save_msg is not None:
            await self.config.guild(guild).LAST_GREETING.set(save_msg.id)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        guild = member.guild
        if guild is None:
            return

        if await self.bot.cog_disabled_in_guild(self, guild):
            return
        if await self.config.guild(guild).GROUPED():
            if guild.id not in self.joined:
                self.joined[guild.id] = []
            if member in self.joined[guild.id]:
                self.joined[guild.id].remove(member)

        if not await self.config.guild(guild).LEAVE_ON():
            return
        if member.bot and await self.config.guild(guild).BOTS_GOODBYE_MSG():
            await self.bot_leave(member, guild)
            return
        msgs = await self.config.guild(guild).GOODBYE()
        if not msgs:
            return
        msg = rand_choice(msgs)
        is_embed = await self.config.guild(guild).EMBED()
        delete_after = await self.config.guild(guild).DELETE_AFTER_GOODBYE()
        save_msg = None
        mentions = await self.config.guild(guild).GOODBYE_MENTIONS()
        allowed_mentions = discord.AllowedMentions(**mentions)

        # grab the welcome channel
        # guild_settings = await self.config.guild(guild).guild_settings()
        leave_channel_id = await self.config.guild(guild).LEAVE_CHANNEL()
        channel = guild.get_channel(leave_channel_id)
        if channel is None:  # complain even if only whisper
            log.debug("welcome.py: Channel not found in %s. It was most likely deleted.", guild)
            if leave_channel_id is not None:
                await self.config.guild(guild).LEAVE_CHANNEL.set(None)
            return
        # we can stop here
        if await self.config.guild(guild).DELETE_PREVIOUS_GOODBYE():
            old_id = await self.config.guild(guild).LAST_GOODBYE()
            if channel is not None and old_id is not None:
                old_msg = None
                try:
                    old_msg = await channel.fetch_message(old_id)
                except discord.errors.NotFound:
                    log.debug("Message not found for deletion.")
                    pass
                except discord.errors.Forbidden:
                    await self.config.guild(guild).DELETE_PREVIOUS_GOODBYE.set(False)
                if old_msg:
                    await old_msg.delete()

        if not channel.permissions_for(guild.me).send_messages:
            log.info("Permissions Error in {guild}")
            return
        elif not member.bot:
            if is_embed and channel.permissions_for(guild.me).embed_links:
                payload = await self.message_payload(member, guild, msg, False)
                if await self.config.guild(guild).EMBED_DATA.mention():
                    save_msg = await channel.send(
                        member.mention,
                        **payload,
                        delete_after=delete_after,
                        allowed_mentions=allowed_mentions,
                    )
                else:
                    save_msg = await channel.send(
                        **payload, delete_after=delete_after, allowed_mentions=allowed_mentions
                    )
            else:
                save_msg = await channel.send(
                    await self.convert_parms(member, guild, msg, False),
                    delete_after=delete_after,
                    allowed_mentions=allowed_mentions,
                )
        if save_msg is not None:
            await self.config.guild(guild).LAST_GOODBYE.set(save_msg.id)

    async def bot_leave(self, member: discord.Member, guild: discord.Guild):
        bot_welcome = await self.config.guild(guild).BOTS_GOODBYE_MSG()
        msg = bot_welcome or rand_choice(await self.config.guild(guild).GOODBYE())
        leave_channel_id = await self.config.guild(guild).LEAVE_CHANNEL()
        channel = guild.get_channel(leave_channel_id)
        if channel is None:
            if leave_channel_id is not None:
                await self.config.guild(guild).LEAVE_CHANNEL.set(None)
            return
        is_embed = await self.config.guild(guild).EMBED()
        mentions = await self.config.guild(guild).GOODBYE_MENTIONS()
        allowed_mentions = discord.AllowedMentions(**mentions)
        if bot_welcome:
            # finally, welcome them
            if is_embed and channel.permissions_for(guild.me).embed_links:
                payload = await self.message_payload(member, guild, msg, False)
                if await self.config.guild(guild).EMBED_DATA.mention():
                    await channel.send(member.mention, **payload, allowed_mentions=allowed_mentions)
                else:
                    await channel.send(**payload, allowed_mentions=allowed_mentions)
            else:
                await channel.send(
                    await self.convert_parms(member, guild, bot_welcome, False),
                    allowed_mentions=allowed_mentions,
                )

    async def send_testing_msg(
        self, ctx: commands.Context, bot: bool = False, msg: str = None, leave: bool = False
    ) -> None:
        # log.info(leave)
        default_greeting = "Welcome {0.name} to {1.name}!"
        default_goodbye = "See you later {0.name}!"
        default_bot_msg = "Hello {0.name}, fellow bot!"
        guild = cast(discord.Guild, ctx.message.guild)
        guild_settings = await self.config.guild(guild).get_raw()
        # log.info(guild_settings)
        mentions = await self.config.guild(guild).MENTIONS()
        allowed_mentions = discord.AllowedMentions(**mentions)
        channel = guild.get_channel(guild_settings["CHANNEL"])
        if leave:
            channel = guild.get_channel(guild_settings["LEAVE_CHANNEL"])
        choices = guild_settings["GREETING"] or [default_greeting]

        if leave:
            choices = guild_settings["GOODBYE"] or [default_goodbye]
        rand_msg = rand_choice(choices)
        if bot and guild_settings["BOTS_MSG"]:
            rand_msg = guild_settings["BOTS_MSG"]

        if rand_msg is None and msg is None:
            rand_msg = default_greeting
        if rand_msg is None and bot:
            rand_msg = default_bot_msg
        if rand_msg is None and leave:
            rand_msg = default_goodbye
        is_welcome = not leave
        is_embed = guild_settings["EMBED"]
        member = cast(discord.Member, ctx.message.author)
        members = cast(List[discord.Member], [ctx.author, ctx.me])
        whisper_settings = guild_settings["WHISPER"]
        if channel is None and whisper_settings not in ["BOTH", True]:
            msg = _("I can't find the specified channel. It might have been deleted.")
            await ctx.send(msg)
            return
        msg = _("Sending test message to {location}. ").format(
            location="DM" if channel is None else channel.mention
        )
        if not guild_settings["GREETING"] and not leave:
            msg += _("Using default greeting because there are none saved.")
        elif not guild_settings["GOODBYE"] and leave:
            msg += _("Using default goodbye because there are none saved.")
        await ctx.send(msg, allowed_mentions=allowed_mentions)
        if not bot and guild_settings["WHISPER"]:
            if is_embed:
                payload = await self.message_payload(member, guild, rand_msg, is_welcome, target=ctx.author)
                await ctx.author.send(**payload, delete_after=60)
            else:
                await ctx.author.send(
                    await self.convert_parms(member, guild, rand_msg, is_welcome),
                    delete_after=60,
                    allowed_mentions=allowed_mentions,
                )
            if guild_settings["WHISPER"] != "BOTH":
                return
        if bot or whisper_settings is not True:
            if not channel:
                return

            if is_embed and channel.permissions_for(guild.me).embed_links:
                if guild_settings["GROUPED"]:
                    payload = await self.message_payload(members, guild, rand_msg, is_welcome, target=channel)
                    # only pass the list of members to simulate a grouped welcome
                else:
                    payload = await self.message_payload(member, guild, rand_msg, is_welcome, target=channel)

                if await self.config.guild(guild).EMBED_DATA.mention():
                    if guild_settings["GROUPED"]:
                        await channel.send(
                            humanize_list([m.mention for m in members]), **payload, delete_after=60
                        )
                    else:
                        await channel.send(
                            member.mention,
                            **payload,
                            delete_after=60,
                            allowed_mentions=allowed_mentions,
                        )
                else:
                    await channel.send(
                        **payload, delete_after=60, allowed_mentions=allowed_mentions
                    )
            else:
                test_member = members if guild_settings["GROUPED"] else member
                await channel.send(
                    await self.convert_parms(test_member, guild, rand_msg, is_welcome),
                    delete_after=60,
                    allowed_mentions=allowed_mentions,
                )
