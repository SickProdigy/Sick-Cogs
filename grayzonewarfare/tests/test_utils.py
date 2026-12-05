import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock

from grayzonewarfare.grayzonewarfare import GrayZoneWarfare,QuestResultView,WikiUnavailable
from grayzonewarfare.utils import TTLCache,attach_guide,normalize_text,parse_guide_html,parse_page,rank_pages,record_page,source_url


def record(name="First Recon",**changes):
    value={
        "id":normalize_text(name).replace(" ","-"),"name":name,"vendor":"Handshake",
        "location":"Kiu Vongsa , Nam Thaven , Pha Lang",
        "briefing":"Recon an enemy observation post and gather intelligence on the hostile forces.",
        "objectives":"Investigate the observation post and report your findings to Handshake",
    }
    value.update(changes);return value


def page(name="First Recon",**changes):
    return record_page(record(name,**changes),"2026-11-03T21:05:01.337678Z")


class UtilityTests(unittest.TestCase):
    def test_record_adapter_extracts_compact_sourced_guidance(self):
        parsed=parse_page(page())
        self.assertEqual(parsed["vendor"],"Handshake")
        self.assertEqual(parsed["location"],"Kiu Vongsa, Nam Thaven, Pha Lang")
        self.assertEqual(parsed["objectives"],["Investigate the observation post and report your findings to Handshake"])
        self.assertIn("gather intelligence",parsed["guide"])
        self.assertTrue(parsed["faction_specific"])
        self.assertEqual(parsed["updated"],"2026-11-03T21:05:01.337678Z")

    def test_source_url_is_direct_and_encoded(self):
        self.assertEqual(source_url("Jets N Marks"),"https://gray-zone-warfare.fandom.com/wiki/Jets_N_Marks")

    def test_ranking_handles_exact_partial_and_common_misspelling(self):
        pages=[page("Little Bird Down"),page("First Recon"),page("First Hit")]
        self.assertEqual(rank_pages("First Recon",pages)[0]["title"],"First Recon")
        self.assertEqual(rank_pages("recon",pages)[0]["title"],"First Recon")
        self.assertEqual(rank_pages("frist recon",pages)[0]["title"],"First Recon")

    def test_ranking_uses_objective_keywords_and_rejects_nonsense(self):
        pages=[page("A Single Drop",objectives="Check the fuel levels in two tanker trucks"),page("First Hit"),page("No Questions Asked")]
        self.assertEqual(rank_pages("tanker trucks",pages)[0]["title"],"A Single Drop")
        self.assertEqual(rank_pages("zzzz-no-real-quest-98765",pages),[])

    def test_common_words_do_not_match_a_different_missing_quest(self):
        self.assertEqual(rank_pages("letter from beyond",[page("Letters from Lamang")]),[])

    def test_guide_only_html_keeps_location_captions_and_filters_broken_markup(self):
        html='<p>Locate the body.</p><p>[[File:broken.png|thumb|broken</p><p>]]]]</p><figure><img src="https://images.example/map.png/scale-to-width-down/298"><p>Body location 189/163</p></figure><noscript><img src="https://images.example/duplicate.png"></noscript><p>Letter location 189/160</p>'
        guide=parse_guide_html(html)
        self.assertEqual(guide["steps"],["Locate the body.","Body location 189/163","Letter location 189/160"])
        self.assertEqual(len(guide["images"]),1)
        self.assertIn("/scale-to-width-down/1000",guide["images"][0]["url"])

    def test_quest_images_exclude_items_and_decorations_before_image_limit(self):
        names=["Avian_tissue_sample.png","BP_Elders_Room_Key.png","Red_X.svg",
               "Placeholder.png","Quest_icon.png","Fandom_logo.png",
               "Ban_Pa_north_entrance.jpg","Ban_Pa_south_entrance.jpg",
               "Ground_samples_location.jpg","Elders_key_spawn.jpg","Dovecot.jpg"]
        html='<p>Bring the samples and the BP Elder room key.</p>'+"".join(
            f'<img data-src="https://images.example/{name}/revision/latest/scale-to-width-down/200" alt="{name}">'
            for name in names)
        guide=parse_guide_html(html)
        self.assertEqual(guide["steps"],["Bring the samples and the BP Elder room key."])
        self.assertEqual(len(guide["images"]),5)
        self.assertIn("Ban_Pa_north_entrance",guide["images"][0]["url"])
        self.assertIn("Ground_samples_location",guide["images"][2]["url"])
        embeds=GrayZoneWarfare.quest_embeds(attach_guide(page(),guide))
        self.assertEqual(len(embeds),5)
        self.assertTrue(all("/scale-to-width-down/1000" in embed.image.url for embed in embeds))

    def test_image_filter_uses_encoded_filename_alt_and_decorative_role(self):
        html=('<img src="https://images.example/BP%20Elder%20Key.png/revision/latest" alt="">'
              '<img src="https://images.example/a.png" alt="Red X">'
              '<img src="https://images.example/b.png" role="presentation">'
              '<figure><img src="https://images.example/c.jpg" alt="Key location 205/137">'
              '<p>Key location 205/137</p></figure>')
        guide=parse_guide_html(html)
        self.assertEqual(guide["images"],[{"url":"https://images.example/c.jpg","caption":"Key location 205/137"}])
        self.assertEqual(guide["steps"],["Key location 205/137"])

    def test_required_items_preserve_table_details_and_item_thumbnail(self):
        html="""<h2>Guide</h2><h3><span>Required Items</span><span class="mw-editsection">edit</span></h3>
        <table><tr><th>Faction</th><th>Icon</th><th>Item name</th><th>Provided</th><th>Amount</th><th>Notes</th></tr>
        <tr><td>All Factions</td><td><img src="data:image/gif;base64,x" data-src="https://images.example/Tracker.png" alt="Tracker"></td>
        <td><a>GPS Tracker</a></td><td><img src="https://images.example/Checkmark.svg" alt="Yes"></td><td>1</td>
        <td>This item is provided by the quest giver via the in game Messenger</td></tr></table>
        <h3>Plant a GPS Tracker on a drug shipment</h3><p>Head to the Stash House (162, 161).</p>
        <img src="https://images.example/Stash_house.jpg" alt="Stash House">"""
        guide=parse_guide_html(html)
        self.assertEqual(len(guide["required_items"]),1)
        item=guide["required_items"][0]
        self.assertEqual(item["name"],"GPS Tracker")
        self.assertEqual(item["amount"],"1")
        self.assertEqual(item["provided"],"Yes")
        self.assertEqual(item["faction"],"All Factions")
        self.assertIn("Messenger",item["notes"])
        self.assertEqual(len(guide["images"]),1)
        self.assertNotIn("Required Items"," ".join(guide["steps"]))
        embeds=GrayZoneWarfare.quest_embeds(attach_guide(page("Controlled Delivery VI"),guide))
        field=next(field for field in embeds[0].fields if field.name=="Required Items")
        self.assertIn("1 × GPS Tracker",field.value)
        self.assertIn("Provided: Yes",field.value)
        self.assertEqual(embeds[0].thumbnail.url,"https://images.example/Tracker.png")
        self.assertEqual(embeds[0].image.url,"https://images.example/Stash_house.jpg")

    def test_required_item_key_art_is_kept_only_in_explicit_item_table(self):
        html="""<h3>Required Items</h3><table><tr><th>Item name</th><th>Icon</th><th>Amount</th></tr>
        <tr><td>Room Key</td><td><img src="https://images.example/Room_Key.png" alt="Key inventory icon"></td><td>2</td></tr>
        <tr><td>Sample</td><td><img src="https://images.example/Placeholder.png" alt="Placeholder"></td><td>1</td></tr></table>
        <h3>Location</h3><img src="https://images.example/Room_Key.png" alt="Key inventory icon">
        <p>Use the key.</p>"""
        guide=parse_guide_html(html)
        self.assertEqual(len(guide["required_items"]),2)
        self.assertEqual(len(guide["required_items"][0]["images"]),1)
        self.assertEqual(guide["required_items"][1]["images"],[])
        self.assertEqual(guide["images"],[])
        self.assertIn("Use the key.",guide["steps"])

    def test_cache_expires_and_evicts_oldest(self):
        now=[0.0];cache=TTLCache(ttl=10,max_entries=2,clock=lambda:now[0])
        cache.set("one",[1]);cache.set("two",[2]);self.assertEqual(cache.get("one"),[1])
        cache.set("three",[3]);self.assertIsNone(cache.get("two"))
        now[0]=9;cache.set("three",[3]);now[0]=11
        self.assertIsNone(cache.get("one"));self.assertEqual(cache.get("three"),[3])

    def test_normalization_handles_punctuation_and_accents(self):
        self.assertEqual(normalize_text("  Résumé: First-Recon! "),"resume first recon")

    def test_guide_parser_extracts_steps_and_real_images(self):
        html="""<div id="toc"><p>Contents noise</p></div><h2>Guide</h2><p>Go to the airfield.</p><h3>First truck</h3><p>Use the panel.</p><img src="data:image/gif;base64,x" data-src="https://images.example/map.png" alt="Truck map"><img data-src="https://images.example/map.png" alt="duplicate">"""
        guide=parse_guide_html(html)
        self.assertEqual(guide["steps"],["Go to the airfield.","**First truck**","Use the panel."])
        self.assertEqual(guide["images"],[{"url":"https://images.example/map.png","caption":"Truck map"}])
        self.assertEqual(attach_guide(page(),guide)["walkthrough"][0],"Go to the airfield.")


class FakeResponse:
    def __init__(self,status,payload):self.status=status;self.payload=payload
    async def __aenter__(self):return self
    async def __aexit__(self,*args):return None
    async def json(self,content_type=None):return self.payload


class FakeSession:
    def __init__(self,responses):self.responses=list(responses);self.calls=[]
    def get(self,*args,**kwargs):self.calls.append((args,kwargs));return self.responses.pop(0)


class CogTests(unittest.IsolatedAsyncioTestCase):
    def make_cog(self,responses):
        cog=GrayZoneWarfare.__new__(GrayZoneWarfare);cog.cache=TTLCache();cog.request_lock=asyncio.Lock();cog.last_request=0;cog.session=FakeSession(responses);return cog

    async def test_non_exact_results_require_selection_before_enrichment(self):
        for names in (["First Recon"],["First Recon","First Hit"]):
            cog=self.make_cog([])
            cog.search_quests=AsyncMock(return_value=[page(name) for name in names])
            cog.enrich_guide=AsyncMock()
            ctx=SimpleNamespace(author=SimpleNamespace(id=7),typing=MagicMock(),send=AsyncMock())
            ctx.typing.return_value.__aenter__=AsyncMock()
            ctx.typing.return_value.__aexit__=AsyncMock()
            await GrayZoneWarfare.quest.callback(cog,ctx,query="first")
            cog.enrich_guide.assert_not_awaited()
            self.assertNotIn("embeds",ctx.send.call_args.kwargs)
            self.assertIn("No exact quest title matched",ctx.send.call_args.args[0])
            self.assertIsInstance(ctx.send.call_args.kwargs["view"],QuestResultView)

    async def test_exact_result_opens_directly(self):
        cog=self.make_cog([]);result=page()
        cog.search_quests=AsyncMock(return_value=[result]);cog.enrich_guide=AsyncMock(return_value=result)
        ctx=SimpleNamespace(typing=MagicMock(),send=AsyncMock())
        ctx.typing.return_value.__aenter__=AsyncMock();ctx.typing.return_value.__aexit__=AsyncMock()
        await GrayZoneWarfare.quest.callback(cog,ctx,query="First Recon")
        cog.enrich_guide.assert_awaited_once_with(result)
        self.assertIn("embeds",ctx.send.call_args.kwargs)

    async def test_selection_defers_then_replaces_prompt(self):
        cog=self.make_cog([]);result=page();cog.enrich_guide=AsyncMock(return_value=result)
        view=QuestResultView(cog,7,[result]);select=view.children[0];select._values=["0"]
        interaction=SimpleNamespace(user=SimpleNamespace(id=7),response=SimpleNamespace(defer=AsyncMock()),edit_original_response=AsyncMock())
        await select.callback(interaction)
        interaction.response.defer.assert_awaited_once()
        self.assertIsNone(interaction.edit_original_response.call_args.kwargs["content"])
        self.assertIn("embeds",interaction.edit_original_response.call_args.kwargs)

    async def test_search_fetches_catalog_once_then_ranks_locally(self):
        payload={"data":[record("Little Bird Down"),record()],"dataVersion":"2026-11-03T21:05:01Z"};cog=self.make_cog([FakeResponse(200,payload),FakeResponse(200,{"data":[]}),FakeResponse(200,{"data":[]})])
        first=await cog.search_quests("First Recon");second=await cog.search_quests("frist recon")
        self.assertEqual(first[0]["title"],"First Recon");self.assertEqual(second[0]["title"],"First Recon");self.assertEqual(len(cog.session.calls),3)
        self.assertEqual(cog.session.calls[0][1]["params"],{"page":"1","per_page":"100"})

    async def test_search_collects_bounded_catalog_pages(self):
        first={"data":[record("Little Bird Down")],"dataVersion":"2026-11-03T21:05:01Z","totalPages":2}
        second={"data":[record("First Recon")],"dataVersion":"2026-11-03T21:05:01Z","totalPages":2}
        cog=self.make_cog([FakeResponse(200,first),FakeResponse(200,second),FakeResponse(200,{"data":[]}),FakeResponse(200,{"data":[]})]);pages=await cog.search_quests("First Recon")
        self.assertEqual(pages[0]["title"],"First Recon");self.assertEqual(cog.session.calls[1][1]["params"],{"page":"2","per_page":"100"})

    async def test_catalog_includes_contracts_and_guide_only_quests(self):
        cog=self.make_cog([
            FakeResponse(200,{"data":[record()]}),
            FakeResponse(200,{"data":[record("Fuel Shortage")]}),
            FakeResponse(200,{"data":[{"name":"Letter From Beyond","content":"[[File:raw markup]]"}]}),
        ])
        self.assertEqual((await cog.search_quests("letter from beyond"))[0]["title"],"Letter From Beyond")
        self.assertEqual((await cog.search_quests("fuel shortage"))[0]["title"],"Fuel Shortage")
        self.assertEqual([call[0][0].rsplit("/",1)[-1] for call in cog.session.calls],["tasks","contract","task_guides"])
        result=(await cog.search_quests("letter from beyond"))[0]
        self.assertEqual(result["guide"],"");self.assertEqual(result["walkthrough"],[])
        self.assertIn("without structured guidance",GrayZoneWarfare.quest_embed(result).description)

    async def test_catalog_deduplicates_titles_without_overwriting_structured_fields(self):
        cog=self.make_cog([
            FakeResponse(200,{"data":[record()],"dataVersion":"task-date"}),
            FakeResponse(200,{"data":[record("FIRST RECON",vendor="Other",location="",task_type="Contract")]}),
            FakeResponse(200,{"data":[{"name":"First Recon","content":"unparsed"}]}),
        ])
        results=await cog.search_quests("First Recon")
        self.assertEqual(len(results),1);self.assertEqual(results[0]["vendor"],"Handshake")
        self.assertEqual(results[0]["type"],"Contract");self.assertEqual(results[0]["updated"],"task-date")

    async def test_failed_supplement_does_not_cache_an_incomplete_catalog(self):
        cog=self.make_cog([FakeResponse(200,{"data":[record()]}),FakeResponse(503,{})])
        with self.assertRaises(WikiUnavailable):await cog.search_quests("First Recon")
        self.assertIsNone(cog.cache.get("__catalog__"))

    async def test_malformed_record_and_excess_pagination_fail_safely(self):
        for payload in ({"data":[None]},{"data":[],"totalPages":6}):
            with self.assertRaises(WikiUnavailable):
                await self.make_cog([FakeResponse(200,payload)]).search_quests("First Recon")

    async def test_enrich_guide_uses_section_api_and_caches_result(self):
        sections={"parse":{"sections":[{"line":"Guide","index":"5"}]}}
        detail={"parse":{"text":{"*":"<h2>Guide</h2><p>Head north.</p><img data-src=\"https://images.example/map.png\" alt=\"Map\">"}}}
        cog=self.make_cog([FakeResponse(200,sections),FakeResponse(200,detail)])
        first=await cog.enrich_guide(page("A Single Drop"));second=await cog.enrich_guide(page("A Single Drop"))
        self.assertEqual(first["walkthrough"],["Head north."]);self.assertEqual(len(first["guide_images"]),1)
        self.assertEqual(second["walkthrough"],["Head north."]);self.assertEqual(len(cog.session.calls),2)
        self.assertEqual(cog.session.calls[1][1]["params"]["section"],"5")

    async def test_guide_only_page_without_sections_fetches_article_images(self):
        cog=self.make_cog([FakeResponse(200,{"parse":{"sections":[]}}),FakeResponse(200,{"parse":{"text":{"*":'<p>Locate the body.</p><img src="https://images.example/map.png" alt="Body 189/163">'}}})])
        result=await cog.enrich_guide(record_page({"name":"Letter From Beyond","_guide_only":True}))
        self.assertEqual(result["walkthrough"],["Locate the body."])
        self.assertEqual(result["guide_images"][0]["caption"],"Body 189/163")
        self.assertNotIn("section",cog.session.calls[1][1]["params"])

    async def test_ordinary_page_without_guide_does_not_parse_entire_article(self):
        cog=self.make_cog([FakeResponse(200,{"parse":{"sections":[]}})])
        result=await cog.enrich_guide(page())
        self.assertEqual(result["walkthrough"],[]);self.assertEqual(len(cog.session.calls),1)

    def test_guide_images_use_up_to_ten_embeds_in_source_order(self):
        for count in (0,1,5,10,11):
            with self.subTest(count=count):
                result=attach_guide(page(),{"images":[{"url":f"https://images.example/{i}.png","caption":f"Location {i}"} for i in range(count)]})
                embeds=GrayZoneWarfare.quest_embeds(result)
                self.assertEqual(len(embeds),max(1,min(count,10)))
                self.assertEqual([embed.image.url for embed in embeds if embed.image.url],
                                 [f"https://images.example/{i}.png" for i in range(min(count,10))])
                self.assertEqual(embeds[0].title,result["title"])
                if count>1:self.assertEqual(embeds[1].title,"Location 1")

    def test_ten_images_keep_combined_embed_text_within_discord_limit(self):
        result=attach_guide(page("Q"*256,vendor="V"*1024,location="L"*1024,objectives="O"*1024),
                            {"steps":["S"*1024],"images":[{"url":f"https://images.example/{i}.jpg","caption":"C"*256} for i in range(10)]})
        embeds=GrayZoneWarfare.quest_embeds(result)
        self.assertEqual(len(embeds),10)
        self.assertLessEqual(sum(len(embed) for embed in embeds),6000)
        self.assertEqual(embeds[0].fields[-1].value,"S"*1024)
        self.assertEqual(embeds[-1].image.url,"https://images.example/9.jpg")

    async def test_search_reports_http_and_shape_failures(self):
        with self.assertRaises(WikiUnavailable):await self.make_cog([FakeResponse(503,{})]).search_quests("First Recon")
        with self.assertRaises(WikiUnavailable):await self.make_cog([FakeResponse(200,{"data":{}})]).search_quests("First Recon")

    def test_embed_is_linked_attributed_and_bounded(self):
        value=attach_guide(page(briefing="Detailed sourced briefing "*100,objectives="Objective detail "*100),{"steps":["Go north.","Use the panel."],"images":[{"url":"https://images.example/one.png","caption":"Map"},{"url":"https://images.example/two.png","caption":"Panel"}]})
        embeds=GrayZoneWarfare.quest_embeds(value);embed=embeds[0]
        self.assertEqual(embed.url,value["fullurl"]);self.assertIn("Source: GZW Data API + Gray Zone Warfare Wiki",embed.footer.text)
        self.assertEqual(embed.fields[2].name,"Mission check");self.assertEqual(embed.fields[3].name,"How to complete it")
        self.assertEqual(len(embeds),2);self.assertTrue(all(len(field.value)<=1024 for field in embed.fields))

    def test_disambiguation_is_requester_scoped_and_bounded(self):
        view=QuestResultView(SimpleNamespace(),7,[page(f"Quest {index}") for index in range(8)])
        self.assertEqual(len(view.children[0].options),5);self.assertEqual(view.children[0].author_id,7)
