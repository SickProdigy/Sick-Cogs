import asyncio
import logging
import time
from urllib.parse import quote

import aiohttp
import discord
from redbot.core import commands

from .announcements import SteamAnnouncements

from .utils import TTLCache,attach_guide,normalize_text,parse_guide_html,parse_page,rank_pages,record_page


log=logging.getLogger("red.sick-cogs.GrayZoneWarfare")
VERSION="1.1.3"
WIKI_NAME="Gray Zone Warfare Wiki"
WIKI_BASE="https://gray-zone-warfare.fandom.com"
API_NAME="GZW Data API"
API_URL="https://gzw-data.dev/api/v1/tasks"
CATALOG_URLS=(API_URL,"https://gzw-data.dev/api/v1/contract","https://gzw-data.dev/api/v1/task_guides")
FANDOM_API_URL=f"{WIKI_BASE}/api.php"
USER_AGENT=f"Sick-Cogs-GrayZoneWarfare/{VERSION} (+https://gitea.rcs1.top/sickprodigy/Sick-Cogs)"


class WikiUnavailable(RuntimeError):
    pass


class QuestResultSelect(discord.ui.Select):
    def __init__(self,cog,author_id,pages):
        self.cog=cog;self.author_id=author_id;self.pages=pages
        options=[discord.SelectOption(label=str(page.get("title") or "Quest")[:100],value=str(index),description=" • ".join(str(page.get(key) or "") for key in ("vendor","location"))[:100] or None) for index,page in enumerate(pages[:5])]
        super().__init__(placeholder="Choose the matching quest…",options=options)

    async def callback(self,interaction):
        if interaction.user.id!=self.author_id:
            await interaction.response.send_message("Run the command yourself to choose a quest.",ephemeral=True);return
        await interaction.response.defer()
        page=await self.cog.enrich_guide(self.pages[int(self.values[0])])
        await interaction.edit_original_response(content=None,embeds=self.cog.quest_embeds(page),view=self.view)


class QuestResultView(discord.ui.View):
    def __init__(self,cog,author_id,pages):
        super().__init__(timeout=90);self.message=None;self.add_item(QuestResultSelect(cog,author_id,pages))

    async def on_timeout(self):
        for child in self.children:child.disabled=True
        if self.message:
            try:await self.message.edit(view=self)
            except discord.HTTPException:pass


class GrayZoneWarfare(SteamAnnouncements):
    """Source-linked Gray Zone Warfare quest assistance."""

    __version__=VERSION

    def __init__(self,bot):
        self.init_announcements()
        self.bot=bot;self.cache=TTLCache(ttl=600,max_entries=128);self.request_lock=asyncio.Lock();self.last_request=0.0
        self.session=aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15),headers={"User-Agent":USER_AGENT})

    async def red_delete_data_for_user(self,**kwargs):
        """Nothing to delete."""
        return

    def cog_unload(self):
        self.news_loop.cancel()
        self.cache.clear();asyncio.create_task(self.session.close())

    @commands.group(name="grayzonewarfare",aliases=["gzw"],invoke_without_command=True)
    async def grayzonewarfare(self,ctx):
        """Find Gray Zone Warfare quest guidance from the wiki."""
        await ctx.send_help()

    @grayzonewarfare.command(name="updates", aliases=["news"])
    @commands.bot_has_permissions(embed_links=True)
    async def updates(self, ctx):
        """Show the latest official Steam announcement. Configure autopost with gzwset."""
        await self.show_news(ctx)

    @grayzonewarfare.command(name="quest",aliases=["task","mission"])
    @commands.bot_has_permissions(embed_links=True)
    @commands.cooldown(1,3,commands.BucketType.user)
    async def quest(self,ctx,*,query:str):
        """Find a quest by exact name or partial keywords."""
        query=" ".join(query.split())
        if not 2<=len(query)<=100:
            await ctx.send("Quest searches must be between 2 and 100 characters.");return
        try:
            async with ctx.typing():pages=await self.search_quests(query)
        except WikiUnavailable:
            log.warning("GZW Data API request failed",exc_info=True)
            await ctx.send("I could not reach the GZW Data API. No quest steps were guessed; try again later.");return
        if not pages:
            search_url=f"{WIKI_BASE}/wiki/Special:Search?query={quote(query)}"
            await ctx.send(f"No quest pages matched **{query}**. Try the [full wiki search]({search_url}).");return
        exact=normalize_text(pages[0].get("title"))==normalize_text(query)
        if exact:
            selected=await self.enrich_guide(pages[0])
            await ctx.send(embeds=self.quest_embeds(selected))
            return
        view=QuestResultView(self,ctx.author.id,pages[:5])
        search_url=f"{WIKI_BASE}/wiki/Special:Search?query={quote(query)}"
        view.message=await ctx.send(
            "No exact quest title matched. These are possible matches, not a confirmed quest. "
            "Choose the quest you meant below to see its walkthrough. "
            f"If none is right, try the [full wiki search]({search_url}); the catalog may be missing your quest.",
            view=view,
        )

    async def search_quests(self,query):
        key=normalize_text(query);cached=self.cache.get(key)
        if cached is not None:return cached
        catalog=self.cache.get("__catalog__")
        if catalog is None:
            merged={}
            try:
                for url in CATALOG_URLS:
                    page_number=1
                    while page_number<=5:
                        payload=await self._get_json(url,{"page":str(page_number),"per_page":"100"})
                        if not isinstance(payload,dict):raise WikiUnavailable("Unexpected API response")
                        page_records=payload.get("data")
                        if not isinstance(page_records,list):raise WikiUnavailable("Unexpected API response")
                        for record in page_records:
                            if not isinstance(record,dict) or not str(record.get("name") or "").strip():
                                raise WikiUnavailable("Unexpected quest record")
                            page=record_page(dict(record,_guide_only=url==CATALOG_URLS[2]),payload.get("dataVersion",""))
                            identity=normalize_text(page["title"])
                            if identity not in merged:merged[identity]=page
                            else:
                                # Prefer structured task fields; supplement only missing values.
                                existing=merged[identity]
                                for field,value in page.items():
                                    if not existing.get(field) and value:existing[field]=value
                                existing["search_text"]+=" "+page["search_text"]
                        total_pages=max(1,int(payload.get("totalPages",1) or 1))
                        if total_pages>5:raise WikiUnavailable("Quest catalog exceeds pagination limit")
                        if page_number>=total_pages:break
                        page_number+=1
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError) as exc:
                raise WikiUnavailable("API request failed") from exc
            catalog=list(merged.values())
            self.cache.set("__catalog__",catalog)
        ranked=rank_pages(query,catalog);self.cache.set(key,ranked);return ranked

    async def enrich_guide(self,page):
        key=f"__guide__:{normalize_text(page.get('title'))}";cached=self.cache.get(key)
        if cached is not None:return attach_guide(page,cached)
        params={"action":"parse","page":page.get("title", ""),"prop":"sections","format":"json","origin":"*"}
        try:
            sections=await self._get_json(FANDOM_API_URL,params)
            entries=sections.get("parse",{}).get("sections",[])
            guide_section=next((item.get("index") for item in entries if normalize_text(item.get("line"))=="guide"),None)
            if guide_section is None and not page.get("guide_only"):guide={"steps":[],"images":[]}
            else:
                params.update({"prop":"text|images|displaytitle"})
                if guide_section is not None:params["section"]=str(guide_section)
                payload=await self._get_json(FANDOM_API_URL,params)
                html=payload.get("parse",{}).get("text",{}).get("*","")
                guide=parse_guide_html(html)
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError,WikiUnavailable) as exc:
            log.info("Fandom guide enrichment failed for %s: %s",page.get("title"),exc)
            guide={"steps":[],"images":[]}
        self.cache.set(key,guide);return attach_guide(page,guide)

    async def _get_json(self,url,params):
        async with self.request_lock:
            delay=max(0.0,0.75-(time.monotonic()-self.last_request))
            if delay:await asyncio.sleep(delay)
            async with self.session.get(url,params=params) as response:
                self.last_request=time.monotonic()
                if response.status!=200:raise WikiUnavailable(f"HTTP {response.status}")
                return await response.json(content_type=None)

    @staticmethod
    def quest_embeds(page):
        quest=parse_page(page);main=GrayZoneWarfare.quest_embed(page);images=quest["guide_images"][:10]
        if images:main.set_image(url=images[0]["url"])
        if len(main)>6000:
            main.description=(main.description or "")[:max(0,len(main.description or "")-(len(main)-6000))]
        embeds=[main];remaining=max(0,6000-len(main))
        for number,item in enumerate(images[1:],start=2):
            caption=(item.get("caption") or f"Guide image {number}")[:min(256,remaining)]
            image=discord.Embed(title=caption or None,url=quest["url"] or None,colour=main.colour)
            remaining-=len(image)
            image.set_image(url=item["url"]);embeds.append(image)
        return embeds

    @staticmethod
    def quest_embed(page):
        quest=parse_page(page);description=[]
        if quest["type"]:description.append("**{}**".format(quest["type"]))
        if quest["faction_specific"]:description.append("Briefing or location wording differs by faction; check the linked page for your faction.")
        if not any((quest["vendor"],quest["location"],quest["objectives"],quest["guide"],quest["walkthrough"])):
            description.append("The data source returned this quest without structured guidance. Open the linked wiki page for current details.")
        embed=discord.Embed(title=quest["title"][:256],url=quest["url"] or None,description="\n".join(description)[:4096],colour=discord.Colour.from_rgb(191,124,46))
        if quest["vendor"]:embed.add_field(name="Task giver",value=quest["vendor"][:1024],inline=True)
        if quest["location"]:embed.add_field(name="Location",value=quest["location"][:1024],inline=True)
        if quest["objectives"]:
            value="\n".join(f"• {item}" for item in quest["objectives"]);embed.add_field(name="Mission check",value=value[:1024],inline=False)
        if quest["required_items"]:
            lines=[]
            for item in quest["required_items"]:
                line=item["name"]
                if item.get("amount"):line=f"{item['amount']} × {line}"
                details=[f"{label}: {item[key]}" for key,label in (("faction","Faction"),("provided","Provided"),("notes","Notes")) if item.get(key)]
                lines.append("• "+line+(" — "+"; ".join(details) if details else ""))
            embed.add_field(name="Required Items",value="\n".join(lines)[:1024],inline=False)
            icons=[image for item in quest["required_items"] for image in item.get("images",[]) if image.get("url","").startswith("https://")]
            if icons:embed.set_thumbnail(url=icons[0]["url"])
        if quest["walkthrough"]:
            value="\n".join(quest["walkthrough"]);embed.add_field(name="How to complete it",value=value[:1024],inline=False)
        elif quest["guide"]:
            embed.add_field(name="Mission briefing",value=quest["guide"][:800],inline=False)
            embed.add_field(name="Walkthrough",value="This wiki page does not currently expose a structured Guide section. Use the linked title for the full page.",inline=False)
        updated=quest["updated"][:10] if quest["updated"] else "unknown"
        embed.set_footer(text=f"Source: {API_NAME} + {WIKI_NAME} • Data snapshot: {updated} • Guidance may change after patches")
        return embed
