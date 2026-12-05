from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import playchl_site as site


NOW = datetime(2026, 12, 5, 3, tzinfo=timezone.utc)
OLD = "1" * 24
RECENT = "2" * 24
FUTURE = "3" * 24
FORFEIT = "4" * 24
COMPLETE = "5" * 24


def link(gid, stamp, status):
    return {"href": "/games/" + gid, "text": stamp + " SJS Away WSH Home " + status}


def entry(link):
    text, status, start = site.schedule_card_info(link["text"], NOW)
    return {"id": link["href"].split("/")[-1], "card": text, "status": status, "start": start}


class ScheduleCacheTests(unittest.TestCase):
    def test_only_explicit_future_scheduled_and_forfeits_skip(self):
        self.assertTrue(site.excluded_from_automatic_poll(entry(link(FUTURE, "Dec 5 8:00 PM UTC", "Sched")), NOW))
        self.assertTrue(site.excluded_from_automatic_poll(entry(link(FORFEIT, "Dec 4 8:00 PM UTC", "Forfeit")), NOW))
        for stamp, status in [
            ("Dec 5 1:00 AM UTC", "Sched"),
            ("Dec 5 8:00 PM", "Sched"),
            ("Dec 5 8:00 PM UTC", "Final"),
        ]:
            self.assertFalse(site.excluded_from_automatic_poll(entry(link(RECENT, stamp, status)), NOW))

    def test_expiry_mutability_and_source_status_change(self):
        cache = site.AutomaticPollCache()
        old = entry(link(OLD, "Nov 21 1:00 AM UTC", "Sched"))
        game = {"boxscore_complete": False, "players": [{"name": "Example"}]}
        cache.remember(old, game, NOW, 5, read_succeeded=True)
        hit, data = cache.get(old, 59)
        self.assertTrue(hit)
        data["players"][0]["name"] = "Not shared"
        self.assertEqual(cache.get(old, 60)[1]["players"][0]["name"], "Example")
        final = entry(link(OLD, "Nov 21 1:00 AM UTC", "Final"))
        self.assertFalse(cache.get(final, 61)[0])
        self.assertFalse(cache.get(old, 3605)[0])
        cache.prune(3605)
        self.assertFalse(cache._entries)

    def test_recent_partials_and_unreadable_failures_are_not_cached(self):
        cache = site.AutomaticPollCache()
        old = entry(link(OLD, "Nov 21 1:00 AM UTC", "Final"))
        recent = entry(link(RECENT, "Dec 5 1:00 AM UTC", "Final"))
        cache.remember(old, None, NOW, 5, read_succeeded=False)
        cache.remember(recent, {"boxscore_complete": False}, NOW, 5, read_succeeded=True)
        self.assertFalse(cache.get(old, 6)[0])
        self.assertFalse(cache.get(recent, 6)[0])


class PollIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_warm_poll_skips_history_and_keeps_checking_recent_games(self):
        class FixedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return NOW if tz is None else NOW.astimezone(tz)

        class BrowserContext:
            async def __aenter__(self):
                browser = SimpleNamespace(close=AsyncMock())
                return SimpleNamespace(chromium=SimpleNamespace(launch=AsyncMock(return_value=browser)))

            async def __aexit__(self, *exc):
                pass

        links = [link(OLD, "Nov 21 1:00 AM UTC", "Final"),
                 link(RECENT, "Dec 5 1:00 AM UTC", "Final"),
                 link(COMPLETE, "Nov 22 1:00 AM UTC", "Final"),
                 link(FUTURE, "Dec 5 8:00 PM UTC", "Sched"),
                 link(FORFEIT, "Nov 21 1:00 AM UTC", "Forfeit")]
        visited = []

        async def page(_, url, wait_for_games=False):
            if wait_for_games:
                return {"links": links}
            gid = url.split("/")[-1]
            visited.append(gid)
            return {"id": gid}

        def parse(_, gid):
            if gid in (FUTURE, FORFEIT):
                return None
            return {"id": gid, "home": {"name": "Washington Capitals"},
                    "away": {"name": "San Jose Sharks"}, "boxscore_complete": gid == COMPLETE}

        cache = site.AutomaticPollCache()
        with patch.object(site, "datetime", FixedDateTime), patch.object(site, "async_playwright", BrowserContext), \
             patch.object(site, "get_page", page), patch.object(site, "parse_snapshot", parse), \
             patch.object(site.asyncio, "sleep", AsyncMock()):
            first = await site.fetch_playchl_games(team_name="Washington Capitals", poll_cache=cache)
            self.assertCountEqual(visited, [OLD, OLD, RECENT, RECENT, COMPLETE])
            visited.clear()
            second = await site.fetch_playchl_games(team_name="Washington Capitals", poll_cache=cache)
            self.assertEqual(visited, [RECENT, RECENT])
            self.assertEqual([g["id"] for g in first], [RECENT, COMPLETE, OLD])
            self.assertEqual(first, second)
            visited.clear()
            await site.fetch_playchl_games(include_id=COMPLETE, team_name="Washington Capitals", poll_cache=cache)
            self.assertEqual(visited, [COMPLETE])
