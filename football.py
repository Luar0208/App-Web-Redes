import math
import random
from collections import defaultdict

TEAM_ELO_START = 1500.0
PLAYER_ELO_START = 1500.0
TEAM_ELO_K = 24.0
PLAYER_ELO_K = 16.0
HOME_ADVANTAGE = 60.0
PREDICTION_HOME_ADVANTAGE = 30.0
TEAM_ELO_RANDOM_SPREAD = 50.0
PLAYER_ELO_RANDOM_SPREAD = 100.0
GOALKEEPER_NUMBERS = (1, 13, 25)
FIELD_NUMBERS = tuple(range(2, 26))


def random_team_elo(rng=None):
    rng = rng or random.Random()
    return round(
        TEAM_ELO_START + rng.uniform(-TEAM_ELO_RANDOM_SPREAD, TEAM_ELO_RANDOM_SPREAD),
        2,
    )


def random_player_elo(rng=None):
    rng = rng or random.Random()
    return round(
        PLAYER_ELO_START
        + rng.uniform(-PLAYER_ELO_RANDOM_SPREAD, PLAYER_ELO_RANDOM_SPREAD),
        2,
    )


def generate_double_round_robin(team_ids, rng=None):
    """Genera una doble vuelta con el método del círculo.

    La primera vuelta tiene localía aleatoria; la segunda invierte cada cruce.
    Si el número de equipos es impar, se añade un equipo ficticio (descanso).
    """
    teams = list(team_ids)
    if len(teams) < 2:
        return []

    rng = rng or random.Random()
    rng.shuffle(teams)
    if len(teams) % 2 == 1:
        teams.append(None)

    rounds_first_leg = len(teams) - 1
    order = list(teams)
    first_leg = []
    for round_index in range(rounds_first_leg):
        pairing_order = 0
        for i in range(len(order) // 2):
            a = order[i]
            b = order[len(order) - 1 - i]
            if a is None or b is None:
                continue
            if rng.random() < 0.5:
                a, b = b, a
            first_leg.append(
                {
                    "round_number": round_index + 1,
                    "match_order": pairing_order,
                    "home_team_id": a,
                    "away_team_id": b,
                }
            )
            pairing_order += 1
        order = [order[0]] + [order[-1]] + order[1:-1]

    fixtures = list(first_leg)
    for fixture in first_leg:
        fixtures.append(
            {
                "round_number": fixture["round_number"] + rounds_first_leg,
                "match_order": fixture["match_order"],
                "home_team_id": fixture["away_team_id"],
                "away_team_id": fixture["home_team_id"],
            }
        )
    fixtures.sort(key=lambda f: (f["round_number"], f["match_order"]))
    return fixtures


def _poisson_pmf(k, lam):
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def _prediction_xg(home_elo, away_elo):
    diff = (float(home_elo) + PREDICTION_HOME_ADVANTAGE) - float(away_elo)
    home_xg = 1.35 * (10 ** (diff / 800.0))
    away_xg = 1.15 * (10 ** (-diff / 800.0))
    return max(0.2, min(4.0, home_xg)), max(0.2, min(4.0, away_xg))


def poisson_prediction(home_elo, away_elo, max_goals=6):
    """Predicción local Elo + Poisson (sin guardar snapshots)."""
    home_xg, away_xg = _prediction_xg(home_elo, away_elo)

    matrix = []
    total = 0.0
    for i in range(max_goals + 1):
        row = []
        for j in range(max_goals + 1):
            prob = _poisson_pmf(i, home_xg) * _poisson_pmf(j, away_xg)
            row.append(prob)
            total += prob
        matrix.append(row)

    home_win = draw = away_win = 0.0
    best = (0, 0)
    best_prob = -1.0
    for i in range(max_goals + 1):
        for j in range(max_goals + 1):
            prob = matrix[i][j] / total if total else 0.0
            if i > j:
                home_win += prob
            elif i == j:
                draw += prob
            else:
                away_win += prob
            if prob > best_prob:
                best_prob = prob
                best = (i, j)

    return {
        "home_xg": round(home_xg, 3),
        "away_xg": round(away_xg, 3),
        "home_win": round(home_win, 4),
        "draw": round(draw, 4),
        "away_win": round(away_win, 4),
        "likely_score": best,
        "likely_probability": round(best_prob, 4),
    }


def _sample_poisson(lam, rng):
    limit = math.exp(-lam)
    goals = 0
    product = 1.0
    while True:
        goals += 1
        product *= rng.random()
        if product <= limit:
            return goals - 1


def simulate_match_score(home_elo, away_elo, rng=None):
    rng = rng or random.Random()
    home_xg, away_xg = _prediction_xg(home_elo, away_elo)
    return {
        "home_goals": _sample_poisson(home_xg, rng),
        "away_goals": _sample_poisson(away_xg, rng),
        "home_xg": round(home_xg, 3),
        "away_xg": round(away_xg, 3),
    }


def _weighted_player_choice(player_ids, players_by_id, rng):
    ids = list(player_ids)
    weights = []
    for pid in ids:
        player = players_by_id.get(pid, {})
        try:
            elo = float(player.get("elo", 1500) or 1500)
        except (TypeError, ValueError):
            elo = 1500.0
        weight = max(0.5, 5.0 + (elo - 1400.0) / 20.0)
        if int(player.get("is_goalkeeper") or 0) == 1:
            weight *= 0.08
        weights.append(weight)
    total = sum(weights)
    threshold = rng.random() * total
    cumulative = 0.0
    for pid, weight in zip(ids, weights):
        cumulative += weight
        if threshold <= cumulative:
            return pid
    return ids[-1]


def simulate_match_events(
    home_players,
    away_players,
    home_team_id,
    away_team_id,
    home_goals,
    away_goals,
    rng=None,
):
    """Genera eventos cronológicos; se detiene si un equipo baja de 7."""
    rng = rng or random.Random()
    home_team_id = int(home_team_id)
    away_team_id = int(away_team_id)
    players_by_team = {
        home_team_id: {int(p["id"]): p for p in home_players},
        away_team_id: {int(p["id"]): p for p in away_players},
    }
    on_field = {
        home_team_id: set(players_by_team[home_team_id]),
        away_team_id: set(players_by_team[away_team_id]),
    }

    slots = []
    for team_id, goals in ((home_team_id, home_goals), (away_team_id, away_goals)):
        for _ in range(int(goals)):
            slots.append(
                {"kind": "goal", "team_id": team_id, "minute": rng.randint(1, 90)}
            )

    for team_id in (home_team_id, away_team_id):
        yellow_count = min(5, _sample_poisson(0.7, rng))
        for _ in range(yellow_count):
            slots.append(
                {
                    "kind": "yellow_card",
                    "team_id": team_id,
                    "minute": rng.randint(1, 90),
                }
            )
        if rng.random() < 0.04:
            slots.append(
                {
                    "kind": "red_card",
                    "team_id": team_id,
                    "minute": rng.randint(1, 90),
                }
            )

    rng.shuffle(slots)
    slots.sort(key=lambda slot: slot["minute"])

    yellow_counts = defaultdict(int)
    events = []
    for slot in slots:
        team_id = slot["team_id"]
        active_ids = on_field[team_id]
        if not active_ids:
            break
        players = players_by_team[team_id]

        if slot["kind"] == "goal":
            scorer_id = _weighted_player_choice(active_ids, players, rng)
            assist_id = None
            candidates = [pid for pid in active_ids if pid != scorer_id]
            if candidates and rng.random() < 0.7:
                assist_id = _weighted_player_choice(candidates, players, rng)
            events.append(
                {
                    "team_id": team_id,
                    "player_id": scorer_id,
                    "assist_player_id": assist_id,
                    "type": "goal",
                    "red_reason": None,
                    "minute": slot["minute"],
                }
            )
        elif slot["kind"] == "yellow_card":
            eligible = [
                pid
                for pid in active_ids
                if yellow_counts[(team_id, pid)] < 2
            ]
            if not eligible:
                continue
            player_id = _weighted_player_choice(eligible, players, rng)
            events.append(
                {
                    "team_id": team_id,
                    "player_id": player_id,
                    "assist_player_id": None,
                    "type": "yellow_card",
                    "red_reason": None,
                    "minute": slot["minute"],
                }
            )
            yellow_counts[(team_id, player_id)] += 1
            if yellow_counts[(team_id, player_id)] >= 2:
                active_ids.remove(player_id)
                if len(active_ids) < 7:
                    break
        else:
            player_id = _weighted_player_choice(active_ids, players, rng)
            events.append(
                {
                    "team_id": team_id,
                    "player_id": player_id,
                    "assist_player_id": None,
                    "type": "red_card",
                    "red_reason": "direct",
                    "minute": slot["minute"],
                }
            )
            active_ids.remove(player_id)
            if len(active_ids) < 7:
                break

    return events


def match_sort_key(match):
    return (
        int(match.get("round_number") or 0),
        int(match.get("match_order") or 0),
        int(match.get("id") or 0),
    )


def lineup_validation(available_players, selected_ids, goalkeeper_id, captain_id):
    """Valida la alineación según la regla de 11 / 7-10 disponibles."""
    available = {int(p["id"]): p for p in available_players}
    selected = [int(x) for x in selected_ids]
    selected_set = set(selected)
    available_count = len(available)

    if available_count < 7:
        return False, "Hay menos de 7 jugadores disponibles: el partido debe resolverse por incomparecencia."

    expected = 11 if available_count >= 11 else available_count
    if len(selected) != len(selected_set):
        return False, "La alineación contiene jugadores duplicados."
    if not selected_set.issubset(available.keys()):
        return False, "Hay jugadores no disponibles o sancionados en la alineación."
    if len(selected_set) != expected:
        if available_count >= 11:
            return False, "Debes alinear exactamente 11 jugadores (10 de campo + 1 portero)."
        return False, f"Con {available_count} disponibles debes alinear a todos."

    if goalkeeper_id is None:
        return False, "Debes designar un portero."
    goalkeeper_id = int(goalkeeper_id)
    if goalkeeper_id not in selected_set:
        return False, "El portero designado debe estar en la alineación."

    has_real_gk = any(int(p.get("is_goalkeeper") or 0) == 1 for p in available.values())
    if has_real_gk and int(available[goalkeeper_id].get("is_goalkeeper") or 0) != 1:
        return False, "Hay porteros disponibles: el portero designado debe ser uno de ellos."

    if captain_id is None:
        return False, "Debes designar un capitán."
    captain_id = int(captain_id)
    if captain_id not in selected_set:
        return False, "El capitán debe estar en la alineación."

    return True, None


def auto_lineup(available_players):
    """Genera una alineación válida priorizando Elo, portero real y capitán."""
    available = list(available_players)
    if len(available) < 7:
        return None

    def rank(player):
        try:
            elo = float(player.get("elo", 0) or 0)
        except (TypeError, ValueError):
            elo = 0.0
        number = player.get("number")
        number_key = int(number) if number is not None else 10**9
        return (-elo, number_key, int(player["id"]))

    ranked = sorted(available, key=rank)
    goalkeepers = [
        p for p in ranked if int(p.get("is_goalkeeper") or 0) == 1
    ]
    field_players = [
        p for p in ranked if int(p.get("is_goalkeeper") or 0) != 1
    ]

    if len(available) < 11:
        selected = ranked
        designated = goalkeepers[0] if goalkeepers else ranked[0]
    elif goalkeepers:
        selected = [goalkeepers[0]] + field_players[:10]
        missing = 11 - len(selected)
        if missing > 0:
            selected.extend(goalkeepers[1:1 + missing])
        designated = goalkeepers[0]
    else:
        selected = field_players[:11]
        designated = selected[0]

    captain = min(selected, key=rank)
    return {
        "selected_ids": [int(p["id"]) for p in selected],
        "goalkeeper_id": int(designated["id"]),
        "captain_id": int(captain["id"]),
    }


def generate_team_names(existing_names, count, prefix="Equipo"):
    """Genera nombres 'Equipo N' libres sin distinguir mayúsculas."""
    used = {
        str(name).strip().lower()
        for name in existing_names
        if str(name).strip()
    }
    names = []
    number = 1
    while len(names) < max(0, int(count)):
        candidate = f"{prefix} {number}"
        number += 1
        if candidate.lower() in used:
            continue
        used.add(candidate.lower())
        names.append(candidate)
    return names


def generate_missing_players(existing_players):
    """Completa una plantilla hasta 25 jugadores, con 2 porteros si es posible."""
    existing = list(existing_players)
    if len(existing) >= 25:
        return []

    used_numbers = {int(p["number"]) for p in existing}
    used_names = {
        str(p.get("name", "")).strip().lower()
        for p in existing
        if str(p.get("name", "")).strip()
    }
    goalkeeper_count = sum(
        1 for p in existing if int(p.get("is_goalkeeper") or 0) == 1
    )
    generated = []

    def next_name(prefix):
        index = 1
        while True:
            candidate = f"{prefix} {index}"
            index += 1
            key = candidate.lower()
            if key not in used_names:
                used_names.add(key)
                return candidate

    capacity = 25 - len(existing)
    goalkeeper_slots = min(max(0, 2 - goalkeeper_count), capacity)
    for number in GOALKEEPER_NUMBERS:
        if goalkeeper_slots <= 0:
            break
        if number in used_numbers:
            continue
        generated.append(
            {
                "name": next_name("Portero generado"),
                "number": number,
                "is_goalkeeper": 1,
            }
        )
        used_numbers.add(number)
        goalkeeper_slots -= 1

    for number in FIELD_NUMBERS:
        if len(existing) + len(generated) >= 25:
            break
        if number in used_numbers:
            continue
        generated.append(
            {
                "name": next_name("Jugador generado"),
                "number": number,
                "is_goalkeeper": 0,
            }
        )
        used_numbers.add(number)

    return generated


def compute_discipline(
    matches,
    lineups_by_match,
    events_by_match,
    player_ids,
    team_id=None,
    before_match_key=None,
):
    """Calcula amarillas acumuladas y sanciones pendientes.

    Solo cuentan partidos terminados o abandonados por <7 (awarded/under_min).
    Un partido no presentado (awarded/no_show) no sirve para cumplir sanción.
    """
    state = {
        int(pid): {
            "yellow_count": 0,
            "remaining_ban": 0,
            "red_cards": 0,
            "second_yellows": 0,
            "bans_total": 0,
        }
        for pid in player_ids
    }

    ordered = sorted(matches, key=match_sort_key)
    for match in ordered:
        key = match_sort_key(match)
        if before_match_key is not None and key >= before_match_key:
            break

        status = match.get("status")
        reason = match.get("award_reason")
        countable = status == "finished" or (
            status == "awarded" and reason == "under_min"
        )
        if not countable:
            continue

        if team_id is not None:
            if int(match["home_team_id"]) != int(team_id) and int(
                match["away_team_id"]
            ) != int(team_id):
                continue

        for st in state.values():
            if st["remaining_ban"] > 0:
                st["remaining_ban"] -= 1

        match_id = match.get("id")
        yellows = defaultdict(int)
        reds = defaultdict(int)
        for event in events_by_match.get(match_id, []):
            if team_id is not None and int(event["team_id"]) != int(team_id):
                continue
            pid = int(event["player_id"])
            if pid not in state:
                state[pid] = {
                    "yellow_count": 0,
                    "remaining_ban": 0,
                    "red_cards": 0,
                    "second_yellows": 0,
                    "bans_total": 0,
                }
            event_type = event.get("type")
            if event_type == "yellow_card":
                yellows[pid] += 1
            elif event_type == "red_card":
                if event.get("red_reason") == "second_yellow":
                    continue
                reds[pid] += 1

        for pid in set(yellows) | set(reds):
            st = state[pid]
            y = yellows[pid]
            r = reds[pid]
            ban_added = 0
            if y >= 2:
                ban_added += 1
                st["second_yellows"] += 1
            elif y == 1:
                st["yellow_count"] += 1
                if st["yellow_count"] >= 5:
                    st["yellow_count"] = 0
                    ban_added += 1
            if r > 0:
                ban_added += r
                st["red_cards"] += r
            if ban_added:
                st["remaining_ban"] += ban_added
                st["bans_total"] += ban_added

    return state


def calculate_elo(
    matches,
    lineups_by_match,
    events_by_match,
    team_ids,
    player_ids,
    team_initial_elo=None,
    player_initial_elo=None,
):
    """Recalcula Elo de equipo y jugador desde sus valores iniciales."""
    team_bases = {
        int(tid): float(elo)
        for tid, elo in (team_initial_elo or {}).items()
        if elo is not None
    }
    player_bases = {
        int(pid): float(elo)
        for pid, elo in (player_initial_elo or {}).items()
        if elo is not None
    }
    team_elo = {
        int(tid): team_bases.get(int(tid), TEAM_ELO_START) for tid in team_ids
    }
    player_elo = {
        int(pid): player_bases.get(int(pid), PLAYER_ELO_START) for pid in player_ids
    }

    for match in sorted(matches, key=match_sort_key):
        if match.get("status") != "finished":
            continue
        home_goals = match.get("home_goals")
        away_goals = match.get("away_goals")
        if home_goals is None or away_goals is None:
            continue

        home_id = int(match["home_team_id"])
        away_id = int(match["away_team_id"])
        home_goals = int(home_goals)
        away_goals = int(away_goals)

        home_before = team_elo.get(home_id, team_bases.get(home_id, TEAM_ELO_START))
        away_before = team_elo.get(away_id, team_bases.get(away_id, TEAM_ELO_START))
        expected_home = 1.0 / (
            1.0 + 10 ** (-(((home_before + HOME_ADVANTAGE) - away_before) / 400.0))
        )
        if home_goals > away_goals:
            actual_home = 1.0
        elif home_goals == away_goals:
            actual_home = 0.5
        else:
            actual_home = 0.0
        delta_home = TEAM_ELO_K * (actual_home - expected_home)
        team_elo[home_id] = round(home_before + delta_home, 2)
        team_elo[away_id] = round(away_before - delta_home, 2)

        match_id = match.get("id")
        home_lineup = [
            int(l["player_id"])
            for l in lineups_by_match.get(match_id, [])
            if int(l["team_id"]) == home_id
        ]
        away_lineup = [
            int(l["player_id"])
            for l in lineups_by_match.get(match_id, [])
            if int(l["team_id"]) == away_id
        ]
        if not home_lineup or not away_lineup:
            continue

        home_avg = sum(
            player_elo.get(pid, player_bases.get(pid, PLAYER_ELO_START))
            for pid in home_lineup
        ) / len(home_lineup)
        away_avg = sum(
            player_elo.get(pid, player_bases.get(pid, PLAYER_ELO_START))
            for pid in away_lineup
        ) / len(away_lineup)

        goals = defaultdict(int)
        assists = defaultdict(int)
        for event in events_by_match.get(match_id, []):
            if event.get("type") == "goal":
                pid = int(event["player_id"])
                goals[pid] += 1
                if event.get("assist_player_id") is not None:
                    assists[int(event["assist_player_id"])] += 1

        if home_goals > away_goals:
            home_actual = 1.0
            away_actual = 0.0
        elif home_goals == away_goals:
            home_actual = away_actual = 0.5
        else:
            home_actual = 0.0
            away_actual = 1.0

        for pid in home_lineup:
            own = player_elo.get(pid, player_bases.get(pid, PLAYER_ELO_START))
            expected = 1.0 / (1.0 + 10 ** (-((own - away_avg) / 400.0)))
            actual = home_actual + 0.15 * goals[pid] + 0.08 * assists[pid]
            actual = max(0.0, min(1.0, actual))
            player_elo[pid] = round(own + PLAYER_ELO_K * (actual - expected), 2)

        for pid in away_lineup:
            own = player_elo.get(pid, player_bases.get(pid, PLAYER_ELO_START))
            expected = 1.0 / (1.0 + 10 ** (-((own - home_avg) / 400.0)))
            actual = away_actual + 0.15 * goals[pid] + 0.08 * assists[pid]
            actual = max(0.0, min(1.0, actual))
            player_elo[pid] = round(own + PLAYER_ELO_K * (actual - expected), 2)

    return team_elo, player_elo


def compute_standings(teams, matches):
    table = {
        int(team["id"]): {
            "team_id": int(team["id"]),
            "name": team["name"],
            "played": 0,
            "won": 0,
            "drawn": 0,
            "lost": 0,
            "goals_for": 0,
            "goals_against": 0,
            "goal_difference": 0,
            "points": 0,
        }
        for team in teams
        if int(team.get("enrolled", 1)) == 1
    }

    for match in matches:
        if match.get("status") not in ("finished", "awarded"):
            continue
        if match.get("home_goals") is None or match.get("away_goals") is None:
            continue
        home = int(match["home_team_id"])
        away = int(match["away_team_id"])
        if home not in table or away not in table:
            continue
        hg = int(match["home_goals"])
        ag = int(match["away_goals"])
        table[home]["played"] += 1
        table[away]["played"] += 1
        table[home]["goals_for"] += hg
        table[home]["goals_against"] += ag
        table[away]["goals_for"] += ag
        table[away]["goals_against"] += hg
        if hg > ag:
            table[home]["won"] += 1
            table[home]["points"] += 3
            table[away]["lost"] += 1
        elif hg < ag:
            table[away]["won"] += 1
            table[away]["points"] += 3
            table[home]["lost"] += 1
        else:
            table[home]["drawn"] += 1
            table[away]["drawn"] += 1
            table[home]["points"] += 1
            table[away]["points"] += 1

    rows = list(table.values())
    for row in rows:
        row["goal_difference"] = row["goals_for"] - row["goals_against"]
    rows.sort(
        key=lambda r: (-r["points"], -r["goal_difference"], -r["goals_for"], r["name"].lower())
    )
    return rows
