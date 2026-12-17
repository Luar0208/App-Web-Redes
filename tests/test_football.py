import random
import unittest
from collections import Counter

import football


def make_players(count, goalkeeper_ids=()):
    return [
        {
            "id": i,
            "is_goalkeeper": 1 if i in goalkeeper_ids else 0,
            "number": i,
        }
        for i in range(1, count + 1)
    ]


def event(match_id, team_id, event_type, player_id, red_reason=None):
    return {
        "match_id": match_id,
        "team_id": team_id,
        "type": event_type,
        "player_id": player_id,
        "red_reason": red_reason,
    }


def finished_match(match_id, round_number, home=1, away=2, home_goals=None, away_goals=None):
    return {
        "id": match_id,
        "round_number": round_number,
        "match_order": 0,
        "home_team_id": home,
        "away_team_id": away,
        "status": "finished",
        "home_goals": home_goals,
        "away_goals": away_goals,
    }


def make_ranked_players(count, goalkeeper_ids=(), elo_by_id=None):
    elo_by_id = elo_by_id or {}
    return [
        {
            "id": i,
            "is_goalkeeper": 1 if i in goalkeeper_ids else 0,
            "number": i,
            "elo": elo_by_id.get(i, 1500),
        }
        for i in range(1, count + 1)
    ]


class ScheduleTests(unittest.TestCase):
    def test_double_round_robin_even_and_odd(self):
        for team_count in (2, 3, 4, 5, 6, 7):
            team_ids = list(range(1, team_count + 1))
            fixtures = football.generate_double_round_robin(
                team_ids, rng=random.Random(2026)
            )
            pairs = Counter(
                (f["home_team_id"], f["away_team_id"]) for f in fixtures
            )
            self.assertEqual(len(fixtures), team_count * (team_count - 1))
            self.assertEqual(len(pairs), team_count * (team_count - 1))
            self.assertTrue(all(count == 1 for count in pairs.values()))
            for home, away in pairs:
                self.assertIn((away, home), pairs)
                self.assertNotEqual(home, away)

            expected_rounds = (
                2 * team_count if team_count % 2 else 2 * (team_count - 1)
            )
            rounds = {f["round_number"] for f in fixtures}
            self.assertEqual(len(rounds), expected_rounds)
            per_round = Counter(f["round_number"] for f in fixtures)
            self.assertEqual(set(per_round.values()), {team_count // 2})

    def test_less_than_two_teams(self):
        self.assertEqual(football.generate_double_round_robin([]), [])
        self.assertEqual(football.generate_double_round_robin([1]), [])


class RandomEloTests(unittest.TestCase):
    def test_team_and_player_ranges_and_determinism(self):
        rng_a = random.Random(2026)
        rng_b = random.Random(2026)
        team_values = []
        player_values = []
        for _ in range(100):
            team_a = football.random_team_elo(rng_a)
            team_b = football.random_team_elo(rng_b)
            player_a = football.random_player_elo(rng_a)
            player_b = football.random_player_elo(rng_b)
            self.assertEqual(team_a, team_b)
            self.assertEqual(player_a, player_b)
            self.assertGreaterEqual(team_a, 1450.0)
            self.assertLessEqual(team_a, 1550.0)
            self.assertGreaterEqual(player_a, 1400.0)
            self.assertLessEqual(player_a, 1600.0)
            team_values.append(team_a)
            player_values.append(player_a)
        self.assertGreater(len(set(team_values)), 1)
        self.assertGreater(len(set(player_values)), 1)


class LineupTests(unittest.TestCase):
    def test_eleven_required_when_more_than_ten_available(self):
        players = make_players(13, goalkeeper_ids={1})
        ok, _ = football.lineup_validation(
            players, list(range(1, 12)), goalkeeper_id=1, captain_id=2
        )
        self.assertTrue(ok)

        ok, _ = football.lineup_validation(
            players, list(range(1, 13)), goalkeeper_id=1, captain_id=2
        )
        self.assertFalse(ok)

    def test_all_available_required_between_seven_and_ten(self):
        players = make_players(8, goalkeeper_ids={1})
        ok, _ = football.lineup_validation(
            players, list(range(1, 9)), goalkeeper_id=1, captain_id=2
        )
        self.assertTrue(ok)

        ok, _ = football.lineup_validation(
            players, list(range(1, 8)), goalkeeper_id=1, captain_id=2
        )
        self.assertFalse(ok)

    def test_less_than_seven_is_not_valid(self):
        players = make_players(6, goalkeeper_ids={1})
        ok, _ = football.lineup_validation(
            players, list(range(1, 7)), goalkeeper_id=1, captain_id=2
        )
        self.assertFalse(ok)

    def test_goalkeeper_designation_rules(self):
        players = make_players(9, goalkeeper_ids={1})
        ok, _ = football.lineup_validation(
            players, list(range(1, 10)), goalkeeper_id=2, captain_id=3
        )
        self.assertFalse(ok)

        field_only = make_players(8, goalkeeper_ids=set())
        ok, _ = football.lineup_validation(
            field_only, list(range(1, 9)), goalkeeper_id=2, captain_id=3
        )
        self.assertTrue(ok)

    def test_duplicates_unavailable_and_captain(self):
        players = make_players(10, goalkeeper_ids={1})
        ok, _ = football.lineup_validation(
            players, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10], 1, 2
        )
        self.assertFalse(ok)

        ok, _ = football.lineup_validation(
            players, list(range(1, 11)), 1, 11
        )
        self.assertFalse(ok)

        ok, _ = football.lineup_validation(
            players, list(range(1, 11)), 1, None
        )
        self.assertFalse(ok)


class AutoLineupTests(unittest.TestCase):
    def assert_valid(self, available, result):
        ok, error = football.lineup_validation(
            available,
            result["selected_ids"],
            result["goalkeeper_id"],
            result["captain_id"],
        )
        self.assertTrue(ok, error)

    def test_less_than_seven_returns_none(self):
        players = make_ranked_players(6, goalkeeper_ids={1})
        self.assertIsNone(football.auto_lineup(players))

    def test_seven_to_ten_selects_all_with_real_goalkeeper(self):
        players = make_ranked_players(
            9, goalkeeper_ids={1}, elo_by_id={1: 1200, 2: 1800, 3: 1700}
        )
        result = football.auto_lineup(players)
        self.assertEqual(sorted(result["selected_ids"]), list(range(1, 10)))
        self.assertEqual(result["goalkeeper_id"], 1)
        self.assertEqual(result["captain_id"], 2)
        self.assert_valid(players, result)

    def test_seven_to_ten_without_goalkeeper_designates_field_player(self):
        players = make_ranked_players(8, elo_by_id={8: 2000})
        result = football.auto_lineup(players)
        self.assertEqual(sorted(result["selected_ids"]), list(range(1, 9)))
        self.assertEqual(result["goalkeeper_id"], 8)
        self.assertEqual(result["captain_id"], 8)
        self.assert_valid(players, result)

    def test_eleven_plus_prioritizes_real_goalkeeper_and_top_field_elo(self):
        elo = {1: 1500}
        for player_id in range(2, 15):
            elo[player_id] = 1400 + player_id * 10
        players = make_ranked_players(14, goalkeeper_ids={1}, elo_by_id=elo)
        result = football.auto_lineup(players)
        expected = {1} | set(range(5, 15))
        self.assertEqual(len(result["selected_ids"]), 11)
        self.assertEqual(set(result["selected_ids"]), expected)
        self.assertEqual(result["goalkeeper_id"], 1)
        self.assertEqual(result["captain_id"], 14)
        self.assert_valid(players, result)

    def test_eleven_plus_without_goalkeeper_selects_top_eleven(self):
        elo = {player_id: 1400 + player_id * 10 for player_id in range(1, 13)}
        players = make_ranked_players(12, elo_by_id=elo)
        result = football.auto_lineup(players)
        self.assertEqual(len(result["selected_ids"]), 11)
        self.assertEqual(set(result["selected_ids"]), set(range(2, 13)))
        self.assertEqual(result["goalkeeper_id"], 12)
        self.assertEqual(result["captain_id"], 12)
        self.assert_valid(players, result)

    def test_extra_goalkeepers_fill_slots_if_field_players_are_short(self):
        elo = {1: 1800, 2: 1400, 3: 1300}
        for player_id in range(4, 13):
            elo[player_id] = 1500 + player_id
        players = make_ranked_players(
            12, goalkeeper_ids={1, 2, 3}, elo_by_id=elo
        )
        result = football.auto_lineup(players)
        self.assertEqual(len(result["selected_ids"]), 11)
        self.assertEqual(set(result["selected_ids"]), {1, 2} | set(range(4, 13)))
        self.assertEqual(result["goalkeeper_id"], 1)
        self.assertEqual(result["captain_id"], 1)
        self.assert_valid(players, result)

    def test_elo_ties_break_by_lowest_number(self):
        players = make_ranked_players(12)
        result = football.auto_lineup(players)
        self.assertEqual(set(result["selected_ids"]), set(range(1, 12)))
        self.assertEqual(result["goalkeeper_id"], 1)
        self.assertEqual(result["captain_id"], 1)
        self.assert_valid(players, result)


class TeamNameTests(unittest.TestCase):
    def test_generates_sequential_names(self):
        self.assertEqual(
            football.generate_team_names([], 3),
            ["Equipo 1", "Equipo 2", "Equipo 3"],
        )

    def test_skips_existing_names_case_and_space_insensitively(self):
        existing = ["Equipo 1", " equipo 3 ", "OTRO"]
        self.assertEqual(
            football.generate_team_names(existing, 3),
            ["Equipo 2", "Equipo 4", "Equipo 5"],
        )

    def test_zero_or_negative_count_generates_nothing(self):
        self.assertEqual(football.generate_team_names(["Equipo 1"], 0), [])
        self.assertEqual(football.generate_team_names(["Equipo 1"], -2), [])


class GeneratorTests(unittest.TestCase):
    def test_empty_squad_generates_23_field_and_2_goalkeepers(self):
        generated = football.generate_missing_players([])
        self.assertEqual(len(generated), 25)
        goalkeepers = [p for p in generated if p["is_goalkeeper"]]
        field_players = [p for p in generated if not p["is_goalkeeper"]]
        self.assertEqual(len(goalkeepers), 2)
        self.assertEqual(len(field_players), 23)
        numbers = {p["number"] for p in generated}
        self.assertEqual(len(numbers), 25)
        self.assertTrue(
            all(p["number"] in football.GOALKEEPER_NUMBERS for p in goalkeepers)
        )
        self.assertTrue(
            all(p["number"] in football.FIELD_NUMBERS for p in field_players)
        )

    def test_partial_squad_is_completed_without_duplicates(self):
        existing = [
            {"name": "Jugador generado 1", "number": 2, "is_goalkeeper": 0},
            {"name": "Uno", "number": 1, "is_goalkeeper": 1},
        ]
        generated = football.generate_missing_players(existing)
        self.assertEqual(len(generated), 23)
        numbers = {2, 1} | {p["number"] for p in generated}
        self.assertEqual(len(numbers), 25)
        self.assertEqual(
            sum(1 for p in generated if p["is_goalkeeper"]), 1
        )
        names = {"jugador generado 1", "uno"} | {
            p["name"].lower() for p in generated
        }
        self.assertEqual(len(names), 25)

    def test_full_squad_generates_nothing(self):
        existing = [
            {"name": f"P{i}", "number": i, "is_goalkeeper": 0}
            for i in range(1, 26)
        ]
        self.assertEqual(football.generate_missing_players(existing), [])


class DisciplineTests(unittest.TestCase):
    def test_five_yellows_give_one_ban_and_reset(self):
        matches = [finished_match(i, i) for i in range(1, 6)]
        events = {i: [event(i, 1, "yellow_card", 10)] for i in range(1, 6)}
        state = football.compute_discipline(
            matches, {}, events, [10], team_id=1
        )[10]
        self.assertEqual(state["yellow_count"], 0)
        self.assertEqual(state["remaining_ban"], 1)

    def test_ban_is_served_in_next_countable_match(self):
        matches = [finished_match(i, i) for i in range(1, 7)]
        events = {i: [event(i, 1, "yellow_card", 10)] for i in range(1, 6)}
        events[6] = []
        state = football.compute_discipline(
            matches, {}, events, [10], team_id=1
        )[10]
        self.assertEqual(state["remaining_ban"], 0)

    def test_double_yellow_is_one_ban_and_does_not_add_to_five(self):
        match = finished_match(1, 1)
        events = {
            1: [
                event(1, 1, "yellow_card", 10),
                event(1, 1, "yellow_card", 10),
            ]
        }
        state = football.compute_discipline(
            [match], {}, events, [10], team_id=1
        )[10]
        self.assertEqual(state["yellow_count"], 0)
        self.assertEqual(state["second_yellows"], 1)
        self.assertEqual(state["remaining_ban"], 1)

    def test_direct_red_is_one_ban(self):
        match = finished_match(1, 1)
        events = {1: [event(1, 1, "red_card", 10, "direct")]}
        state = football.compute_discipline(
            [match], {}, events, [10], team_id=1
        )[10]
        self.assertEqual(state["red_cards"], 1)
        self.assertEqual(state["remaining_ban"], 1)

    def test_red_plus_fifth_yellow_same_match_is_two_bans(self):
        matches = [finished_match(i, i) for i in range(1, 6)]
        events = {i: [event(i, 1, "yellow_card", 10)] for i in range(1, 5)}
        events[5] = [
            event(5, 1, "yellow_card", 10),
            event(5, 1, "red_card", 10, "direct"),
        ]
        state = football.compute_discipline(
            matches, {}, events, [10], team_id=1
        )[10]
        self.assertEqual(state["yellow_count"], 0)
        self.assertEqual(state["remaining_ban"], 2)

    def test_no_show_not_countable_but_under_min_is(self):
        no_show = {
            "id": 1,
            "round_number": 1,
            "match_order": 0,
            "home_team_id": 1,
            "away_team_id": 2,
            "status": "awarded",
            "award_reason": "no_show",
        }
        events = {1: [event(1, 1, "yellow_card", 10)]}
        state = football.compute_discipline(
            [no_show], {}, events, [10], team_id=1
        )[10]
        self.assertEqual(state["yellow_count"], 0)

        under_min = dict(no_show, award_reason="under_min")
        state = football.compute_discipline(
            [under_min], {}, events, [10], team_id=1
        )[10]
        self.assertEqual(state["yellow_count"], 1)


class EloTests(unittest.TestCase):
    def test_awarded_match_does_not_count(self):
        match = {
            "id": 1,
            "round_number": 1,
            "match_order": 0,
            "home_team_id": 1,
            "away_team_id": 2,
            "status": "awarded",
            "award_reason": "no_show",
            "home_goals": 3,
            "away_goals": 0,
        }
        lineups = {
            1: [
                {"team_id": 1, "player_id": 10},
                {"team_id": 2, "player_id": 20},
            ]
        }
        events = {
            1: [
                {
                    "type": "goal",
                    "player_id": 10,
                    "assist_player_id": None,
                }
            ]
        }
        team_elo, player_elo = football.calculate_elo(
            [match], lineups, events, [1, 2], [10, 20]
        )
        self.assertEqual(team_elo, {1: 1500.0, 2: 1500.0})
        self.assertEqual(player_elo, {10: 1500.0, 20: 1500.0})

    def test_finished_match_updates_team_and_player_elo(self):
        match = finished_match(1, 1, home_goals=2, away_goals=0)
        lineups = {
            1: [
                {"team_id": 1, "player_id": 10},
                {"team_id": 2, "player_id": 20},
            ]
        }
        events = {
            1: [
                {"type": "goal", "player_id": 10, "assist_player_id": None},
                {"type": "goal", "player_id": 10, "assist_player_id": None},
            ]
        }
        team_elo, player_elo = football.calculate_elo(
            [match], lineups, events, [1, 2], [10, 20]
        )
        self.assertGreater(team_elo[1], 1500)
        self.assertLess(team_elo[2], 1500)
        self.assertGreater(player_elo[10], 1500)
        self.assertLess(player_elo[20], 1500)

    def test_initial_elo_bases_are_preserved_and_used(self):
        team_base_elo, player_base_elo = football.calculate_elo(
            [],
            {},
            {},
            [1, 2],
            [10, 20],
            team_initial_elo={1: 1700, 2: 1400},
            player_initial_elo={10: 1600, 20: 1300},
        )
        self.assertEqual(team_base_elo, {1: 1700.0, 2: 1400.0})
        self.assertEqual(player_base_elo, {10: 1600.0, 20: 1300.0})

        match = finished_match(1, 1, home_goals=1, away_goals=0)
        lineups = {
            1: [
                {"team_id": 1, "player_id": 10},
                {"team_id": 2, "player_id": 20},
            ]
        }
        events = {
            1: [{"type": "goal", "player_id": 10, "assist_player_id": None}]
        }
        team_elo, player_elo = football.calculate_elo(
            [match],
            lineups,
            events,
            [1, 2],
            [10, 20],
            team_initial_elo={1: 1700, 2: 1400},
            player_initial_elo={10: 1600, 20: 1300},
        )
        self.assertGreater(team_elo[1], 1700)
        self.assertLess(team_elo[2], 1400)
        self.assertGreater(player_elo[10], 1600)
        self.assertLess(player_elo[20], 1300)


class StandingsTests(unittest.TestCase):
    def test_points_goal_difference_and_awarded_result(self):
        teams = [
            {"id": 1, "name": "Uno", "enrolled": 1},
            {"id": 2, "name": "Dos", "enrolled": 1},
            {"id": 3, "name": "Tres", "enrolled": 1},
        ]
        matches = [
            {
                "home_team_id": 1,
                "away_team_id": 2,
                "status": "finished",
                "home_goals": 2,
                "away_goals": 0,
            },
            {
                "home_team_id": 3,
                "away_team_id": 1,
                "status": "awarded",
                "home_goals": 0,
                "away_goals": 3,
            },
            {
                "home_team_id": 2,
                "away_team_id": 3,
                "status": "scheduled",
                "home_goals": None,
                "away_goals": None,
            },
        ]
        table = football.compute_standings(teams, matches)
        self.assertEqual(table[0]["team_id"], 1)
        self.assertEqual(table[0]["points"], 6)
        self.assertEqual(table[0]["goal_difference"], 5)
        self.assertEqual(table[1]["goal_difference"], -2)
        self.assertEqual(table[2]["goal_difference"], -3)


class PredictionTests(unittest.TestCase):
    def test_probabilities_sum_to_one_and_exclude_nothing_here(self):
        prediction = football.poisson_prediction(1500, 1500)
        total = (
            prediction["home_win"]
            + prediction["draw"]
            + prediction["away_win"]
        )
        self.assertAlmostEqual(total, 1.0, places=3)
        self.assertGreater(prediction["home_win"], prediction["away_win"])

    def test_prediction_uses_smaller_home_advantage(self):
        prediction = football.poisson_prediction(1500, 1500)
        expected_home_xg = round(1.35 * (10 ** (30.0 / 800.0)), 3)
        expected_away_xg = round(1.15 * (10 ** (-30.0 / 800.0)), 3)
        self.assertEqual(football.PREDICTION_HOME_ADVANTAGE, 30.0)
        self.assertEqual(football.HOME_ADVANTAGE, 60.0)
        self.assertEqual(prediction["home_xg"], expected_home_xg)
        self.assertEqual(prediction["away_xg"], expected_away_xg)
        self.assertGreater(prediction["home_win"], prediction["away_win"])

    def test_higher_elo_increases_win_probability(self):
        low = football.poisson_prediction(1500, 1500)
        high = football.poisson_prediction(1700, 1500)
        self.assertGreater(high["home_win"], low["home_win"])


def simulation_players(team_id, count=11):
    return [
        {
            "id": team_id * 100 + i,
            "team_id": team_id,
            "number": i,
            "is_goalkeeper": 1 if i == 1 else 0,
            "elo": 1500,
        }
        for i in range(1, count + 1)
    ]


def expelling_event_index(events):
    yellows = Counter()
    for index, item in enumerate(events):
        if item["type"] == "yellow_card":
            key = (item["team_id"], item["player_id"])
            yellows[key] += 1
            if yellows[key] >= 2:
                return index
        elif item["type"] == "red_card" and item.get("red_reason") != "second_yellow":
            return index
    return None


class SimulationTests(unittest.TestCase):
    def test_simulate_score_is_deterministic_and_reacts_to_elo(self):
        first = football.simulate_match_score(1600, 1450, random.Random(7))
        second = football.simulate_match_score(1600, 1450, random.Random(7))
        self.assertEqual(first, second)
        self.assertGreaterEqual(first["home_goals"], 0)
        self.assertGreaterEqual(first["away_goals"], 0)
        self.assertGreater(first["home_xg"], first["away_xg"])

        home_goals = away_goals = 0
        for seed in range(300):
            score = football.simulate_match_score(1700, 1400, random.Random(seed))
            home_goals += score["home_goals"]
            away_goals += score["away_goals"]
        self.assertGreater(home_goals, away_goals)

    def test_simulate_events_are_valid_and_respect_lineups(self):
        home = simulation_players(1)
        away = simulation_players(2)
        events = football.simulate_match_events(
            home, away, 1, 2, 3, 2, random.Random(42)
        )
        home_ids = {player["id"] for player in home}
        away_ids = {player["id"] for player in away}
        goals = {"home": 0, "away": 0}
        minutes = [item["minute"] for item in events]
        self.assertEqual(minutes, sorted(minutes))

        for item in events:
            valid_ids = home_ids if item["team_id"] == 1 else away_ids
            self.assertIn(item["player_id"], valid_ids)
            self.assertGreaterEqual(item["minute"], 1)
            self.assertLessEqual(item["minute"], 90)
            self.assertIn(item["type"], ("goal", "yellow_card", "red_card"))
            if item["assist_player_id"] is not None:
                self.assertEqual(item["type"], "goal")
                self.assertIn(item["assist_player_id"], valid_ids)
                self.assertNotEqual(item["assist_player_id"], item["player_id"])
            if item["type"] == "goal":
                goals["home" if item["team_id"] == 1 else "away"] += 1
            if item["type"] == "red_card":
                self.assertEqual(item["red_reason"], "direct")
        self.assertEqual(goals, {"home": 3, "away": 2})

    def test_events_stop_when_a_team_drops_below_seven(self):
        home = simulation_players(1, count=7)
        away = simulation_players(2, count=7)
        found = False
        for seed in range(500):
            events = football.simulate_match_events(
                home, away, 1, 2, 1, 1, random.Random(seed)
            )
            index = expelling_event_index(events)
            if index is not None:
                found = True
                self.assertEqual(index, len(events) - 1)
                break
        self.assertTrue(found)


if __name__ == "__main__":
    unittest.main()
