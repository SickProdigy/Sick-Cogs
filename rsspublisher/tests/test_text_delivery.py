import json
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import feedparser

from rsspublisher.delivery import EntryCandidate, RSSDeliveryMixin, select_unseen_entries
from rsspublisher.models import RECENT_ENTRY_LIMIT
from rsspublisher.renderer import FeedRenderer


class RSSTextDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def make_harness(self, *, embed=False, red_embeds=True, announcement=None, long=False):
        feed = {
            "url": "https://example.test/feed", "template": "$description",
            "embed": embed, "announcement": announcement, "mode": "latest",
        }
        entry = feedparser.FeedParserDict(
            id="entry-1", title="News", link="https://example.test/1",
            description=("Update details <@&123> @everyone\n" * 150 if long else "Update details"),
            _sick_entry_time=100, _sick_entry_id="id:entry-1",
        )

        @asynccontextmanager
        async def feeds():
            yield {"news": feed}

        harness = object.__new__(RSSDeliveryMixin)
        harness.config = SimpleNamespace(channel=lambda channel: SimpleNamespace(feeds=feeds))
        harness.bot = SimpleNamespace(embed_requested=AsyncMock(return_value=red_embeds), dispatch=Mock())
        harness._renderer = FeedRenderer()
        harness._fetch_feedparser_object = AsyncMock(return_value=SimpleNamespace(entries=[entry]))
        harness._sort_by_post_time = AsyncMock(side_effect=lambda entries: entries)
        harness._time_tag_validation = AsyncMock(return_value=100)
        harness._add_to_feedparser_object = AsyncMock(return_value=entry)
        harness._get_current_feed_embed = AsyncMock()
        channel = SimpleNamespace(id=1, name="updates", send=AsyncMock())
        return harness, channel, feed

    async def test_single_and_multiple_pages_with_explicit_text_and_red_fallback(self):
        for embed, red_embeds in ((False, True), (True, False)):
            for long in (False, True):
                with self.subTest(embed=embed, red_embeds=red_embeds, long=long):
                    harness, channel, feed = self.make_harness(embed=embed, red_embeds=red_embeds, long=long)
                    await harness.get_current_feed(channel, "news", feed)
                    self.assertEqual(channel.send.await_count > 1, long)
                    self.assertGreater(channel.send.await_count, 0)
                    for call in channel.send.await_args_list:
                        self.assertLessEqual(len(call.args[0]), 2000)
                        self.assertEqual(call.kwargs["allowed_mentions"].to_dict(), discord.AllowedMentions.none().to_dict())
                    harness._get_current_feed_embed.assert_not_awaited()
                    self.assertEqual(feed["last_entry_id"], "id:entry-1")
                    self.assertTrue(feed["last_success_at"])

    async def test_announcement_mentions_only_on_first_page(self):
        harness, channel, feed = self.make_harness(announcement="<@&123> New post", long=True)
        await harness.get_current_feed(channel, "news", feed)
        calls = channel.send.await_args_list
        self.assertGreater(len(calls), 1)
        self.assertTrue(calls[0].args[0].startswith("<@&123> New post\n"))
        self.assertEqual(calls[0].kwargs["allowed_mentions"].to_dict(), {"roles": [123], "parse": []})
        for call in calls[1:]:
            self.assertEqual(call.kwargs["allowed_mentions"].to_dict(), {"parse": []})

    async def test_forced_delivery_suppresses_mentions_and_preserves_marker(self):
        harness, channel, feed = self.make_harness(announcement="<@&123> New post", long=True)
        await harness.get_current_feed(channel, "news", feed, force=True)
        self.assertGreater(channel.send.await_count, 1)
        for call in channel.send.await_args_list:
            mentions = call.kwargs["allowed_mentions"].to_dict()
            self.assertEqual(mentions["parse"], [])
            self.assertFalse(mentions.get("roles"))
        self.assertNotIn("last_entry_id", feed)

    async def test_failed_send_retries_and_success_is_deduplicated(self):
        for fail_on in (1, 2):
            with self.subTest(fail_on=fail_on):
                harness, channel, feed = self.make_harness(long=True)
                channel.send.side_effect = [None] * (fail_on - 1) + [
                    discord.HTTPException(SimpleNamespace(status=503, reason="Unavailable"), "retry")
                ]
                with self.assertRaises(discord.HTTPException):
                    await harness.get_current_feed(channel, "news", feed)
                self.assertNotIn("last_entry_id", feed)
                self.assertNotIn("last_success_at", feed)
                harness.bot.dispatch.assert_not_called()
                channel.send.reset_mock(side_effect=True)
                await harness.get_current_feed(channel, "news", feed)
                self.assertGreater(channel.send.await_count, 1)
                self.assertEqual(feed["last_entry_id"], "id:entry-1")
                channel.send.reset_mock()
                await harness.get_current_feed(channel, "news", feed)
                channel.send.assert_not_awaited()


class RSSDuplicateSelectionTests(unittest.TestCase):
    def candidate(self, identity, link=None, timestamp=100):
        return EntryCandidate.from_entry(
            {"id": identity, "title": identity, "link": link or f"https://example.test/{identity}"},
            timestamp,
        )

    def test_reordered_previous_article_is_not_new_in_either_mode(self):
        for mode in ("latest", "catchup"):
            feed = {"mode": mode, "last_entry_id": "id:b", "last_link": "https://example.test/b",
                    "recent_entries": [{"id": "id:a", "link": "https://example.test/a"}]}
            result = select_unseen_entries([self.candidate("a"), self.candidate("c"), self.candidate("b")], feed)
            self.assertEqual([item.identity for item in result], ["id:c"])

    def test_changed_guid_for_same_link_is_not_new(self):
        feed = {"last_entry_id": "id:old-guid", "last_link": "https://example.test/thread-117769.html"}
        result = select_unseen_entries([
            self.candidate("new-guid", feed["last_link"], 200), self.candidate("new-article")
        ], feed)
        self.assertEqual([item.identity for item in result], ["id:new-article"])

    def test_catchup_deduplicates_response_and_preserves_delivery_order(self):
        feed = {"mode": "catchup", "last_entry_id": "id:old"}
        result = select_unseen_entries([
            self.candidate("c"), self.candidate("copy-c", "https://example.test/c"),
            self.candidate("b"), self.candidate("b"), self.candidate("old")
        ], feed)
        self.assertEqual([item.identity for item in result], ["id:b", "id:c"])

    def test_legacy_timestamp_boundary_is_preserved(self):
        feed = {"mode": "catchup", "last_time": 100, "last_title": "old", "last_link": "old"}
        result = select_unseen_entries([self.candidate("new", timestamp=200), self.candidate("older", timestamp=99)], feed)
        self.assertEqual([item.identity for item in result], ["id:new"])


class RSSPersistentHistoryTests(unittest.IsolatedAsyncioTestCase):
    make_harness = RSSTextDeliveryTests.make_harness
    async def test_history_survives_restart_and_changed_guid(self):
        harness, channel, feed = self.make_harness()
        await harness.get_current_feed(channel, "news", feed)
        await harness._update_last_scraped(channel, "news", "Other", "https://example.test/2", 200, "id:entry-2")
        restored_feed = json.loads(json.dumps(feed))
        entry = harness._fetch_feedparser_object.return_value.entries[0]
        entry["id"] = "replacement-guid"
        entry["_sick_entry_id"] = "id:replacement-guid"
        channel.send.reset_mock()
        await harness.get_current_feed(channel, "news", restored_feed)
        channel.send.assert_not_awaited()

    async def test_history_is_bounded_and_keeps_previous_marker(self):
        harness, channel, feed = self.make_harness()
        feed["last_entry_id"] = "id:previous"
        feed["last_link"] = "https://example.test/previous"
        feed["recent_entries"] = [{"id": f"id:{i}", "link": f"https://example.test/{i}"} for i in range(RECENT_ENTRY_LIMIT)]
        await harness._update_last_scraped(channel, "news", "News", "https://example.test/new", 200, "id:new")
        self.assertEqual(len(feed["recent_entries"]), RECENT_ENTRY_LIMIT)
        self.assertEqual([item["id"] for item in feed["recent_entries"][-2:]], ["id:previous", "id:new"])

    async def test_failed_send_does_not_record_history(self):
        harness, channel, feed = self.make_harness()
        channel.send.side_effect = RuntimeError("send failed")
        with self.assertRaises(RuntimeError):
            await harness.get_current_feed(channel, "news", feed)
        self.assertNotIn("recent_entries", feed)
