import unittest

from playchl_site import parse_snapshot


class TeamStatSidesTests(unittest.TestCase):
    header = "San Jose Sharks\n36-15-5\n8\nFINAL\n6\nWashington Capitals\n29-24-3\n"

    def parse(self, match_table, text=None):
        return parse_snapshot({
            "text": text or self.header, "tables": [], "match_tables": [match_table],
        }, "6ac2d75810075eafa0821002")

    def test_published_home_first_table_matches_teams_not_scoreboard_order(self):
        game = self.parse([
            ["WSH", "", "SJS"], ["6", "Goals", "8"], ["22", "Shots", "12"],
            ["7", "Hits", "20"], ["10:48", "TOA", "6:07"],
        ])
        self.assertEqual(game["home"]["name"], "Washington Capitals")
        self.assertEqual(game["team_stats"]["home"], {
            "goals": "6", "shots": "22", "hits": "7", "time_on_attack": "10:48",
        })
        self.assertEqual(game["team_stats"]["away"]["shots"], "12")
        self.assertEqual(game["team_stats"]["away"]["hits"], "20")

    def test_away_first_table_also_matches_correctly(self):
        game = self.parse([
            ["San Jose Sharks", "", "Washington Capitals"], ["8", "Goals", "6"],
            ["12", "Shots", "22"],
        ])
        self.assertEqual(game["team_stats"]["away"]["shots"], "12")
        self.assertEqual(game["team_stats"]["home"]["shots"], "22")

    def test_unverified_or_contradictory_columns_have_no_team_stats(self):
        for header, goals in [(["WSH", "", "MIN"], ["6", "Goals", "8"]),
                              (["WSH", "", "SJS"], ["8", "Goals", "6"])]:
            with self.subTest(header=header, goals=goals):
                game = self.parse([header, goals, ["22", "Shots", "12"]])
                self.assertEqual(game["team_stats"], {"home": {}, "away": {}})
                self.assertFalse(game["boxscore_complete"])

    def test_missing_match_table_does_not_use_unrelated_page_labels(self):
        game = self.parse([], self.header + "\n22 Shots 12")
        self.assertEqual(game["team_stats"], {"home": {}, "away": {}})

    def test_forfeits_still_excluded(self):
        self.assertIsNone(self.parse([], self.header + "\nForfeit"))
