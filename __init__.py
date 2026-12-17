import hmac
import json
import os
import random
import secrets
import sqlite3
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from functools import wraps

import pymysql
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db, init_db
from football import (
    FIELD_NUMBERS,
    GOALKEEPER_NUMBERS,
    auto_lineup,
    calculate_elo,
    compute_discipline,
    compute_standings,
    generate_double_round_robin,
    generate_missing_players,
    generate_team_names,
    lineup_validation,
    match_sort_key,
    poisson_prediction,
    random_player_elo,
    random_team_elo,
    simulate_match_events,
    simulate_match_score,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-cambiar")


class PrefixMiddleware:
    def __init__(self, wsgi_app, prefix):
        self.wsgi_app = wsgi_app
        self.prefix = prefix.rstrip("/")

    def __call__(self, environ, start_response):
        if self.prefix:
            path = environ.get("PATH_INFO", "")
            if path == self.prefix or path.startswith(self.prefix + "/"):
                environ["PATH_INFO"] = path[len(self.prefix):] or "/"
            environ["SCRIPT_NAME"] = self.prefix
        return self.wsgi_app(environ, start_response)


URL_PREFIX = os.environ.get("URL_PREFIX", "/raul")
app.wsgi_app = PrefixMiddleware(app.wsgi_app, URL_PREFIX)

init_db()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Inicia sesión para continuar.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.get("user"):
            flash("Inicia sesión para continuar.", "error")
            return redirect(url_for("login"))
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


@app.before_request
def load_user_and_csrf():
    if request.endpoint == "static":
        return
    g.user = None
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)

    if "user_id" in session:
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, role FROM users WHERE id = %s",
                    (session["user_id"],),
                )
                user = cur.fetchone()
        finally:
            conn.close()
        if user:
            g.user = user
            session["username"] = user["username"]
            session["role"] = user["role"]
        else:
            session.clear()
            session["_csrf_token"] = secrets.token_urlsafe(32)

    if request.method == "POST" and app.config.get("CSRF_ENABLED", True):
        token = session.get("_csrf_token")
        posted = request.form.get("_csrf_token")
        if not token or not posted or not hmac.compare_digest(token, posted):
            abort(400, description="Token CSRF inválido o ausente.")


@app.context_processor
def inject_globals():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return {
        "csrf_token": token,
        "current_user": g.get("user"),
        "is_admin": bool(g.get("user") and g.user["role"] == "admin"),
    }


def _league_or_404(cur, league_id):
    cur.execute(
        """
        SELECT l.*, u.username AS creator
        FROM leagues l
        JOIN users u ON u.id = l.created_by
        WHERE l.id = %s
        """,
        (league_id,),
    )
    league = cur.fetchone()
    if not league:
        abort(404)
    return league


def _team_or_404(cur, team_id):
    cur.execute(
        """
        SELECT t.*, l.name AS league_name, l.status AS league_status,
               u.username
        FROM teams t
        JOIN leagues l ON l.id = t.league_id
        LEFT JOIN users u ON u.id = t.user_id
        WHERE t.id = %s
        """,
        (team_id,),
    )
    team = cur.fetchone()
    if not team:
        abort(404)
    return team


def _match_or_404(cur, match_id):
    cur.execute(
        """
        SELECT m.*, l.name AS league_name, l.status AS league_status,
               ht.name AS home_name, away_t.name AS away_name,
               ht.user_id AS home_user_id, away_t.user_id AS away_user_id,
               ht.elo AS home_elo, away_t.elo AS away_elo
        FROM matches m
        JOIN leagues l ON l.id = m.league_id
        JOIN teams ht ON ht.id = m.home_team_id
        JOIN teams away_t ON away_t.id = m.away_team_id
        WHERE m.id = %s
        """,
        (match_id,),
    )
    match = cur.fetchone()
    if not match:
        abort(404)
    return match


def _fetch_league_teams(cur, league_id):
    cur.execute(
        """
        SELECT t.id, t.name, t.user_id, t.elo, t.initial_elo, t.enrolled,
               t.created_at, u.username
        FROM teams t
        LEFT JOIN users u ON u.id = t.user_id
        WHERE t.league_id = %s
        ORDER BY t.name
        """,
        (league_id,),
    )
    return cur.fetchall()


def _fetch_matches(cur, league_id):
    cur.execute(
        """
        SELECT m.*, ht.name AS home_name, away_t.name AS away_name,
               ht.elo AS home_elo, away_t.elo AS away_elo
        FROM matches m
        JOIN teams ht ON ht.id = m.home_team_id
        JOIN teams away_t ON away_t.id = m.away_team_id
        WHERE m.league_id = %s
        ORDER BY m.round_number, m.match_order, m.id
        """,
        (league_id,),
    )
    return cur.fetchall()


def _fetch_lineups_for_league(cur, league_id):
    cur.execute(
        """
        SELECT ml.*, p.name AS player_name, p.number AS player_number,
               p.is_goalkeeper AS profile_goalkeeper
        FROM match_lineups ml
        JOIN matches m ON m.id = ml.match_id
        JOIN players p ON p.id = ml.player_id
        WHERE m.league_id = %s
        ORDER BY ml.match_id, ml.team_id, ml.is_goalkeeper DESC, p.number
        """,
        (league_id,),
    )
    return cur.fetchall()


def _fetch_events_for_league(cur, league_id):
    cur.execute(
        """
        SELECT me.*, p.name AS player_name, a.name AS assist_name
        FROM match_events me
        JOIN matches m ON m.id = me.match_id
        JOIN players p ON p.id = me.player_id
        LEFT JOIN players a ON a.id = me.assist_player_id
        WHERE m.league_id = %s
        ORDER BY me.match_id, me.minute, me.id
        """,
        (league_id,),
    )
    return cur.fetchall()


def _group_by_match(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["match_id"]].append(row)
    return dict(grouped)


def _load_discipline_context(conn, league_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, name, elo, enrolled FROM teams WHERE league_id = %s ORDER BY name",
            (league_id,),
        )
        teams = cur.fetchall()
        cur.execute(
            """
            SELECT p.id, p.team_id, p.name, p.number, p.is_goalkeeper, p.elo, p.active
            FROM players p
            JOIN teams t ON t.id = p.team_id
            WHERE t.league_id = %s AND p.active = 1
            ORDER BY p.team_id, p.number
            """,
            (league_id,),
        )
        players = cur.fetchall()
        matches = _fetch_matches(cur, league_id)
        lineups = _group_by_match(_fetch_lineups_for_league(cur, league_id))
        events = _group_by_match(_fetch_events_for_league(cur, league_id))
    return {
        "teams": teams,
        "players": players,
        "matches": matches,
        "lineups": lineups,
        "events": events,
    }


def _team_availability(conn, match, team_id):
    data = _load_discipline_context(conn, match["league_id"])
    team_id = int(team_id)
    players = [p for p in data["players"] if int(p["team_id"]) == team_id]
    state = compute_discipline(
        data["matches"],
        data["lineups"],
        data["events"],
        [p["id"] for p in players],
        team_id=team_id,
        before_match_key=match_sort_key(match),
    )
    for player in players:
        st = state[int(player["id"])]
        player["remaining_ban"] = st["remaining_ban"]
        player["yellow_count"] = st["yellow_count"]
        player["available"] = st["remaining_ban"] <= 0
    players.sort(
        key=lambda p: (
            not p["available"],
            -int(p["is_goalkeeper"]),
            int(p["number"]),
        )
    )
    return players


def _lineup_rows(conn, match_id, team_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT ml.*, p.name AS player_name, p.number AS player_number,
                   p.is_goalkeeper AS profile_goalkeeper
            FROM match_lineups ml
            JOIN players p ON p.id = ml.player_id
            WHERE ml.match_id = %s AND ml.team_id = %s
            ORDER BY ml.is_goalkeeper DESC, p.number
            """,
            (match_id, team_id),
        )
        return cur.fetchall()


def _on_field_info(conn, match_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT team_id, player_id FROM match_lineups WHERE match_id = %s",
            (match_id,),
        )
        lineups = defaultdict(list)
        for row in cur.fetchall():
            lineups[int(row["team_id"])].append(int(row["player_id"]))

        cur.execute(
            """
            SELECT team_id, player_id, type, red_reason
            FROM match_events
            WHERE match_id = %s
            """,
            (match_id,),
        )
        events = cur.fetchall()

    yellow_counts = defaultdict(lambda: defaultdict(int))
    direct_reds = defaultdict(set)
    for event in events:
        tid = int(event["team_id"])
        pid = int(event["player_id"])
        if event["type"] == "yellow_card":
            yellow_counts[tid][pid] += 1
        elif event["type"] == "red_card" and event.get("red_reason") != "second_yellow":
            direct_reds[tid].add(pid)

    info = {}
    for tid, player_ids in lineups.items():
        double_yellow = {
            pid for pid, count in yellow_counts.get(tid, {}).items() if count >= 2
        }
        sent_off_ids = (direct_reds.get(tid, set()) | double_yellow) & set(player_ids)
        info[tid] = {
            "total": len(player_ids),
            "sent_off": len(sent_off_ids),
            "on_field": len(player_ids) - len(sent_off_ids),
            "sent_off_ids": sent_off_ids,
            "double_yellow_ids": double_yellow,
            "direct_red_ids": direct_reds.get(tid, set()),
        }
    return info


def _goal_counts(conn, match_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT team_id, COUNT(*) AS goals
            FROM match_events
            WHERE match_id = %s AND type = 'goal'
            GROUP BY team_id
            """,
            (match_id,),
        )
        return {int(row["team_id"]): int(row["goals"]) for row in cur.fetchall()}


def _refresh_score(conn, match_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT home_team_id, away_team_id, status FROM matches WHERE id = %s",
            (match_id,),
        )
        match = cur.fetchone()
        if not match or match["status"] not in ("live", "finished"):
            return
        counts = _goal_counts(conn, match_id)
        home_id = int(match["home_team_id"])
        away_id = int(match["away_team_id"])
        cur.execute(
            "UPDATE matches SET home_goals = %s, away_goals = %s WHERE id = %s",
            (counts.get(home_id, 0), counts.get(away_id, 0), match_id),
        )


def _award_no_show(conn, match, winner_team_id):
    home_id = int(match["home_team_id"])
    away_id = int(match["away_team_id"])
    if winner_team_id == home_id:
        home_goals, away_goals = 3, 0
    elif winner_team_id == away_id:
        home_goals, away_goals = 0, 3
    else:
        home_goals, away_goals = 0, 0
    with conn.cursor() as cur:
        cur.execute("DELETE FROM match_lineups WHERE match_id = %s", (match["id"],))
        cur.execute("DELETE FROM match_events WHERE match_id = %s", (match["id"],))
        cur.execute(
            """
            UPDATE matches
            SET home_goals = %s, away_goals = %s, status = 'awarded',
                award_reason = 'no_show', played_at = NOW()
            WHERE id = %s
            """,
            (home_goals, away_goals, match["id"]),
        )


def _set_under_min_award(conn, match, winner_team_id):
    home_id = int(match["home_team_id"])
    away_id = int(match["away_team_id"])
    if winner_team_id == home_id:
        home_goals, away_goals = 3, 0
    elif winner_team_id == away_id:
        home_goals, away_goals = 0, 3
    else:
        home_goals, away_goals = 0, 0
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE matches
            SET home_goals = %s, away_goals = %s, status = 'awarded',
                award_reason = 'under_min', played_at = NOW()
            WHERE id = %s
            """,
            (home_goals, away_goals, match["id"]),
        )


def _reevaluate_under_min(conn, match_id):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM matches WHERE id = %s", (match_id,))
        match = cur.fetchone()
        if not match:
            return None
        if match["status"] in ("scheduled", "finished"):
            return match
        if match["status"] == "awarded" and match["award_reason"] != "under_min":
            return match

        info = _on_field_info(conn, match_id)
        home_id = int(match["home_team_id"])
        away_id = int(match["away_team_id"])
        home_on = info.get(home_id, {}).get("on_field", 0)
        away_on = info.get(away_id, {}).get("on_field", 0)

        if home_on < 7 or away_on < 7:
            if home_on < 7 and away_on < 7:
                winner = None
            elif home_on < 7:
                winner = away_id
            else:
                winner = home_id
            _set_under_min_award(conn, match, winner)
        else:
            if match["status"] == "awarded" and match["award_reason"] == "under_min":
                cur.execute(
                    "UPDATE matches SET status = 'live', award_reason = NULL, played_at = NULL WHERE id = %s",
                    (match_id,),
                )
            _refresh_score(conn, match_id)

        cur.execute(
            "SELECT status, award_reason FROM matches WHERE id = %s", (match_id,)
        )
        return cur.fetchone()


def _recalculate_elo(conn, league_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, initial_elo FROM teams WHERE league_id = %s", (league_id,)
        )
        team_rows = cur.fetchall()
        team_ids = [int(row["id"]) for row in team_rows]
        team_initial_elo = {
            int(row["id"]): row["initial_elo"]
            for row in team_rows
            if row["initial_elo"] is not None
        }
        cur.execute(
            """
            SELECT p.id, p.initial_elo
            FROM players p
            WHERE p.team_id IN (SELECT id FROM teams WHERE league_id = %s)
            UNION
            SELECT p.id, p.initial_elo
            FROM match_lineups ml
            JOIN matches m ON m.id = ml.match_id
            JOIN players p ON p.id = ml.player_id
            WHERE m.league_id = %s
            UNION
            SELECT p.id, p.initial_elo
            FROM match_events me
            JOIN matches m ON m.id = me.match_id
            JOIN players p ON p.id = me.player_id
            WHERE m.league_id = %s
            UNION
            SELECT p.id, p.initial_elo
            FROM match_events me
            JOIN matches m ON m.id = me.match_id
            JOIN players p ON p.id = me.assist_player_id
            WHERE m.league_id = %s
            """,
            (league_id, league_id, league_id, league_id),
        )
        player_rows = cur.fetchall()
        player_ids = [int(row["id"]) for row in player_rows]
        player_initial_elo = {
            int(row["id"]): row["initial_elo"]
            for row in player_rows
            if row["initial_elo"] is not None
        }
        matches = _fetch_matches(cur, league_id)
        lineups = _group_by_match(_fetch_lineups_for_league(cur, league_id))
        events = _group_by_match(_fetch_events_for_league(cur, league_id))

    team_elo, player_elo = calculate_elo(
        matches,
        lineups,
        events,
        team_ids,
        player_ids,
        team_initial_elo=team_initial_elo,
        player_initial_elo=player_initial_elo,
    )
    with conn.cursor() as cur:
        for tid, value in team_elo.items():
            cur.execute("UPDATE teams SET elo = %s WHERE id = %s", (value, tid))
        for pid, value in player_elo.items():
            cur.execute("UPDATE players SET elo = %s WHERE id = %s", (value, pid))


def _archive_json_default(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ")
    return str(value)


def _archive_league(conn, league_id):
    with conn.cursor() as cur:
        league = _league_or_404(cur, league_id)
        teams = _fetch_league_teams(cur, league_id)
        matches = _fetch_matches(cur, league_id)
        standings = compute_standings(teams, matches)
        lineups_by_match = _group_by_match(_fetch_lineups_for_league(cur, league_id))
        events_by_match = _group_by_match(_fetch_events_for_league(cur, league_id))

        cur.execute(
            """
            SELECT p.id
            FROM players p
            WHERE p.team_id IN (SELECT id FROM teams WHERE league_id = %s)
            UNION
            SELECT ml.player_id
            FROM match_lineups ml
            JOIN matches m ON m.id = ml.match_id
            WHERE m.league_id = %s
            UNION
            SELECT me.player_id
            FROM match_events me
            JOIN matches m ON m.id = me.match_id
            WHERE m.league_id = %s
            UNION
            SELECT me.assist_player_id
            FROM match_events me
            JOIN matches m ON m.id = me.match_id
            WHERE m.league_id = %s AND me.assist_player_id IS NOT NULL
            """,
            (league_id, league_id, league_id, league_id),
        )
        player_ids = [int(row["id"]) for row in cur.fetchall()]
        directory = []
        if player_ids:
            placeholders = ", ".join(["%s"] * len(player_ids))
            cur.execute(
                f"""
                SELECT p.id, p.name, p.number, p.elo, p.initial_elo,
                       p.is_goalkeeper, p.active, p.left_at, p.team_id,
                       t.name AS team_name
                FROM players p
                LEFT JOIN teams t ON t.id = p.team_id
                WHERE p.id IN ({placeholders})
                ORDER BY t.name IS NULL, t.name, p.number, p.id
                """,
                tuple(player_ids),
            )
            directory = cur.fetchall()

        discipline_context = _load_discipline_context(conn, league_id)
        discipline = []
        for team in discipline_context["teams"]:
            team_players = [
                player
                for player in discipline_context["players"]
                if int(player["team_id"]) == int(team["id"])
            ]
            state = compute_discipline(
                discipline_context["matches"],
                discipline_context["lineups"],
                discipline_context["events"],
                [int(player["id"]) for player in team_players],
                team_id=team["id"],
            )
            for player in team_players:
                st = state[int(player["id"])]
                discipline.append(
                    {
                        "team_name": team["name"],
                        "player_id": player["id"],
                        "player_name": player["name"],
                        "number": player["number"],
                        "yellow_count": st["yellow_count"],
                        "remaining_ban": st["remaining_ban"],
                        "red_cards": st["red_cards"],
                        "second_yellows": st["second_yellows"],
                        "bans_total": st["bans_total"],
                    }
                )
        discipline.sort(
            key=lambda row: (
                row["team_name"].lower(),
                -row["remaining_ban"],
                -row["yellow_count"],
                row["number"],
            )
        )

        rounds = []
        round_numbers = sorted({int(match["round_number"]) for match in matches})
        for round_number in round_numbers:
            round_matches = []
            playing = set()
            for match in matches:
                if int(match["round_number"]) != round_number:
                    continue
                item = dict(match)
                playing.add(int(match["home_team_id"]))
                playing.add(int(match["away_team_id"]))
                lineup_rows = [
                    dict(row) for row in lineups_by_match.get(match["id"], [])
                ]
                item["events"] = [
                    dict(row) for row in events_by_match.get(match["id"], [])
                ]
                item["lineups"] = lineup_rows
                item["home_lineups"] = [
                    row
                    for row in lineup_rows
                    if int(row["team_id"]) == int(match["home_team_id"])
                ]
                item["away_lineups"] = [
                    row
                    for row in lineup_rows
                    if int(row["team_id"]) == int(match["away_team_id"])
                ]
                round_matches.append(item)
            byes = [
                team["name"]
                for team in teams
                if int(team["enrolled"]) == 1 and int(team["id"]) not in playing
            ]
            rounds.append(
                {
                    "round_number": round_number,
                    "matches": round_matches,
                    "byes": byes,
                }
            )

        snapshot = {
            "version": 1,
            "league": dict(league),
            "standings": [dict(row) for row in standings],
            "teams": [dict(row) for row in teams],
            "players": [dict(row) for row in directory],
            "discipline": discipline,
            "rounds": rounds,
        }
        champion_name = standings[0]["name"] if standings else None
        cur.execute(
            """
            INSERT INTO season_archives
                (source_league_id, league_name, champion_name, team_count,
                 archived_at, snapshot)
            VALUES (%s, %s, %s, %s, NOW(), %s)
            """,
            (
                league_id,
                league["name"],
                champion_name,
                len(standings),
                json.dumps(snapshot, ensure_ascii=False, default=_archive_json_default),
            ),
        )
        return cur.lastrowid


def _simulation_lineup(conn, match, team_id, available, ignore_saved):
    if not ignore_saved:
        ok, _ = _validate_saved_lineup(conn, match, team_id, available)
        if ok:
            rows = _lineup_rows(conn, match["id"], team_id)
            goalkeeper_id = next(
                (
                    int(row["player_id"])
                    for row in rows
                    if int(row["is_goalkeeper"]) == 1
                ),
                None,
            )
            captain_id = next(
                (
                    int(row["player_id"])
                    for row in rows
                    if int(row["is_captain"]) == 1
                ),
                None,
            )
            return {
                "selected_ids": [int(row["player_id"]) for row in rows],
                "goalkeeper_id": goalkeeper_id,
                "captain_id": captain_id,
            }
    generated = auto_lineup(available)
    if not generated:
        raise ValueError("No se pudo generar una alineación para la simulación.")
    return generated


def _simulation_summary(conn, match_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT status, award_reason, home_goals, away_goals
            FROM matches WHERE id = %s
            """,
            (match_id,),
        )
        return dict(cur.fetchone())


def _simulate_match_in_transaction(conn, match, rng):
    match_id = int(match["id"])
    home_id = int(match["home_team_id"])
    away_id = int(match["away_team_id"])
    reset_from_zero = match["status"] == "live"

    with conn.cursor() as cur:
        if reset_from_zero:
            cur.execute("DELETE FROM match_lineups WHERE match_id = %s", (match_id,))
            cur.execute("DELETE FROM match_events WHERE match_id = %s", (match_id,))
        cur.execute(
            """
            UPDATE matches
            SET status = 'live', started_at = NOW(), played_at = NULL,
                award_reason = NULL, home_goals = 0, away_goals = 0
            WHERE id = %s
            """,
            (match_id,),
        )

    home_players = _team_availability(conn, match, home_id)
    away_players = _team_availability(conn, match, away_id)
    home_available = [player for player in home_players if player["available"]]
    away_available = [player for player in away_players if player["available"]]

    if len(home_available) < 7 or len(away_available) < 7:
        if len(home_available) < 7 and len(away_available) < 7:
            winner_id = None
        elif len(home_available) < 7:
            winner_id = away_id
        else:
            winner_id = home_id
        _award_no_show(conn, match, winner_id)
        return _simulation_summary(conn, match_id)

    home_selection = _simulation_lineup(
        conn, match, home_id, home_available, ignore_saved=reset_from_zero
    )
    away_selection = _simulation_lineup(
        conn, match, away_id, away_available, ignore_saved=reset_from_zero
    )

    with conn.cursor() as cur:
        cur.execute("DELETE FROM match_lineups WHERE match_id = %s", (match_id,))
        for team_id, selection in (
            (home_id, home_selection),
            (away_id, away_selection),
        ):
            for player_id in selection["selected_ids"]:
                cur.execute(
                    """
                    INSERT INTO match_lineups
                        (match_id, team_id, player_id, is_goalkeeper, is_captain)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        match_id,
                        team_id,
                        player_id,
                        1 if player_id == selection["goalkeeper_id"] else 0,
                        1 if player_id == selection["captain_id"] else 0,
                    ),
                )

    home_by_id = {int(player["id"]): player for player in home_available}
    away_by_id = {int(player["id"]): player for player in away_available}
    home_lineup_players = [
        home_by_id[int(pid)] for pid in home_selection["selected_ids"]
    ]
    away_lineup_players = [
        away_by_id[int(pid)] for pid in away_selection["selected_ids"]
    ]

    score = simulate_match_score(match["home_elo"], match["away_elo"], rng)
    events = simulate_match_events(
        home_lineup_players,
        away_lineup_players,
        home_id,
        away_id,
        score["home_goals"],
        score["away_goals"],
        rng,
    )
    with conn.cursor() as cur:
        for event in events:
            cur.execute(
                """
                INSERT INTO match_events
                    (match_id, team_id, player_id, assist_player_id, type,
                     red_reason, minute)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    match_id,
                    event["team_id"],
                    event["player_id"],
                    event["assist_player_id"],
                    event["type"],
                    event["red_reason"],
                    event["minute"],
                ),
            )

    info = _on_field_info(conn, match_id)
    home_on = info.get(home_id, {}).get("on_field", 0)
    away_on = info.get(away_id, {}).get("on_field", 0)
    if home_on < 7 or away_on < 7:
        if home_on < 7 and away_on < 7:
            winner_id = None
        elif home_on < 7:
            winner_id = away_id
        else:
            winner_id = home_id
        _set_under_min_award(conn, match, winner_id)
    else:
        _refresh_score(conn, match_id)
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE matches
                SET status = 'finished', award_reason = NULL, played_at = NOW()
                WHERE id = %s
                """,
                (match_id,),
            )
    return _simulation_summary(conn, match_id)


def _simulation_message(result):
    if result["status"] == "finished":
        return (
            f"Partido simulado: {result['home_goals']}-{result['away_goals']}. "
            "Elo y clasificación actualizados."
        )
    if result.get("award_reason") == "under_min":
        return "Partido simulado y adjudicado 3-0 por bajar de 7 jugadores."
    return "Partido simulado y adjudicado 3-0 por incomparecencia."


def _validate_saved_lineup(conn, match, team_id, available):
    lineup = _lineup_rows(conn, match["id"], team_id)
    if not lineup:
        return False, "Falta guardar la alineación de un equipo."
    selected = [int(row["player_id"]) for row in lineup]
    gk_rows = [row for row in lineup if int(row["is_goalkeeper"]) == 1]
    captain_rows = [row for row in lineup if int(row["is_captain"]) == 1]
    if len(gk_rows) != 1:
        return False, "La alineación debe tener exactamente un portero designado."
    if len(captain_rows) != 1:
        return False, "La alineación debe tener exactamente un capitán."
    return lineup_validation(
        available,
        selected,
        int(gk_rows[0]["player_id"]),
        int(captain_rows[0]["player_id"]),
    )


def _can_manage_team(team):
    user = g.get("user")
    if not user:
        return False
    if user["role"] == "admin":
        return True
    if team["user_id"] is None:
        return False
    return int(user["id"]) == int(team["user_id"])


def _require_team_manager(team):
    if not _can_manage_team(team):
        abort(403)


def _parse_int(value, field_name):
    raw = (value or "").strip()
    if not raw or not raw.isdigit():
        return None, f"{field_name} debe ser un número entero."
    return int(raw), None


def _parse_team_target(value):
    raw = (value or "").strip()
    if not raw:
        return None, None
    target, error = _parse_int(raw, "El objetivo de equipos")
    if error:
        return None, error
    if not 2 <= target <= 64:
        return None, "El objetivo de equipos debe estar entre 2 y 64."
    return target, None


def _fetch_player_stats(conn, player_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT p.id, p.name, p.number, p.elo, p.is_goalkeeper, p.active,
                   p.left_at, p.created_at,
                   t.id AS team_id, t.name AS team_name, t.elo AS team_elo,
                   l.id AS league_id, l.name AS league_name
            FROM players p
            LEFT JOIN teams t ON t.id = p.team_id
            LEFT JOIN leagues l ON l.id = t.league_id
            WHERE p.id = %s
            """,
            (player_id,),
        )
        player = cur.fetchone()
        if not player:
            return None, None

        countable = (
            "(m.status = 'finished' OR "
            "(m.status = 'awarded' AND m.award_reason = 'under_min'))"
        )
        cur.execute(
            f"""
            SELECT COUNT(*) AS matches_played
            FROM match_lineups ml
            JOIN matches m ON m.id = ml.match_id
            WHERE ml.player_id = %s AND {countable}
            """,
            (player_id,),
        )
        matches_played = int((cur.fetchone() or {}).get("matches_played") or 0)

        cur.execute(
            f"""
            SELECT
              COALESCE(SUM(CASE WHEN e.type = 'goal' AND e.player_id = %s THEN 1 ELSE 0 END), 0) AS goals,
              COALESCE(SUM(CASE WHEN e.type = 'goal' AND e.assist_player_id = %s THEN 1 ELSE 0 END), 0) AS assists,
              COALESCE(SUM(CASE WHEN e.type = 'yellow_card' AND e.player_id = %s THEN 1 ELSE 0 END), 0) AS yellow_cards,
              COALESCE(SUM(CASE WHEN e.type = 'red_card' AND e.player_id = %s
                                AND COALESCE(e.red_reason, 'direct') <> 'second_yellow' THEN 1 ELSE 0 END), 0) AS direct_reds
            FROM match_events e
            JOIN matches m ON m.id = e.match_id
            WHERE {countable}
              AND (e.player_id = %s OR e.assist_player_id = %s)
            """,
            (player_id, player_id, player_id, player_id, player_id, player_id),
        )
        event_row = cur.fetchone() or {}

        cur.execute(
            f"""
            SELECT COUNT(*) AS second_yellows FROM (
              SELECT e.match_id
              FROM match_events e
              JOIN matches m ON m.id = e.match_id
              WHERE e.player_id = %s AND e.type = 'yellow_card' AND {countable}
              GROUP BY e.match_id
              HAVING COUNT(*) >= 2
            ) AS x
            """,
            (player_id,),
        )
        second_yellows = int((cur.fetchone() or {}).get("second_yellows") or 0)

        gk_stats = None
        if int(player["is_goalkeeper"]) == 1:
            cur.execute(
                f"""
                SELECT ml.team_id, m.home_team_id, m.away_team_id,
                       m.home_goals, m.away_goals
                FROM match_lineups ml
                JOIN matches m ON m.id = ml.match_id
                WHERE ml.player_id = %s AND ml.is_goalkeeper = 1 AND {countable}
                """,
                (player_id,),
            )
            gk_rows = cur.fetchall()
            conceded = 0
            clean_sheets = 0
            for row in gk_rows:
                if int(row["team_id"]) == int(row["home_team_id"]):
                    opponent_goals = row["away_goals"]
                else:
                    opponent_goals = row["home_goals"]
                if opponent_goals is not None:
                    conceded += int(opponent_goals)
                    if int(opponent_goals) == 0:
                        clean_sheets += 1
            gk_stats = {
                "matches_as_gk": len(gk_rows),
                "goals_conceded": conceded,
                "clean_sheets": clean_sheets,
            }

        discipline = None
        if player["team_id"] and player["league_id"]:
            data = _load_discipline_context(conn, player["league_id"])
            state = compute_discipline(
                data["matches"],
                data["lineups"],
                data["events"],
                [player["id"]],
                team_id=player["team_id"],
            )
            discipline = state[int(player["id"])]

    direct_reds = int(event_row.get("direct_reds") or 0)
    stats = {
        "matches_played": matches_played,
        "goals": int(event_row.get("goals") or 0),
        "assists": int(event_row.get("assists") or 0),
        "yellow_cards": int(event_row.get("yellow_cards") or 0),
        "direct_reds": direct_reds,
        "second_yellows": second_yellows,
        "red_cards": direct_reds + second_yellows,
        "gk": gk_stats,
        "discipline": discipline,
    }
    return player, stats


def _league_calendar_rounds(teams, matches):
    team_map = {int(team["id"]): team for team in teams}
    enrolled_ids = [int(team["id"]) for team in teams if int(team["enrolled"]) == 1]
    round_numbers = sorted({int(match["round_number"]) for match in matches})
    rounds = []
    for round_number in round_numbers:
        round_matches = [
            match for match in matches if int(match["round_number"]) == round_number
        ]
        playing = set()
        for match in round_matches:
            home_id = int(match["home_team_id"])
            away_id = int(match["away_team_id"])
            playing.add(home_id)
            playing.add(away_id)
            if match["status"] == "scheduled":
                home = team_map.get(home_id)
                away = team_map.get(away_id)
                if home and away:
                    match["prediction"] = poisson_prediction(home["elo"], away["elo"])
        byes = [team_map[tid] for tid in enrolled_ids if tid not in playing]
        rounds.append(
            {
                "round_number": round_number,
                "matches": round_matches,
                "byes": byes,
            }
        )
    return rounds


@app.get("/")
def index():
    if "user_id" in session:
        return redirect(url_for("leagues"))
    return render_template("index.html")


@app.post("/registro")
def registro():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    if not username or not password:
        flash("Usuario y contraseña son obligatorios.", "error")
        return redirect(url_for("index"))
    if len(password) < 6:
        flash("La contraseña debe tener al menos 6 caracteres.", "error")
        return redirect(url_for("index"))

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, 'user')",
                (username, generate_password_hash(password)),
            )
        conn.commit()
    except (pymysql.err.IntegrityError, sqlite3.IntegrityError):
        if conn:
            conn.rollback()
        flash("Ese nombre de usuario ya existe.", "error")
        return redirect(url_for("index"))
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo guardar el usuario.", "error")
        return redirect(url_for("index"))
    finally:
        if conn:
            conn.close()

    flash(f"Usuario '{username}' registrado correctamente.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Usuario y contraseña son obligatorios.", "error")
            return redirect(url_for("login"))

        conn = None
        try:
            conn = get_db()
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, password_hash, role FROM users WHERE username = %s",
                    (username,),
                )
                user = cur.fetchone()
        except Exception:
            flash("Error de conexión con la base de datos.", "error")
            return redirect(url_for("login"))
        finally:
            if conn:
                conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            session["_csrf_token"] = secrets.token_urlsafe(32)
            flash(f"Bienvenido, {user['username']}.", "success")
            return redirect(url_for("panel"))

        flash("Usuario o contraseña incorrectos.", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.get("/logout")
def logout():
    session.clear()
    flash("Sesión cerrada.", "success")
    return redirect(url_for("index"))


@app.get("/panel")
@login_required
def panel():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.id, t.name, t.elo, t.enrolled,
                       l.id AS league_id, l.name AS league_name, l.status AS league_status
                FROM teams t
                JOIN leagues l ON l.id = t.league_id
                WHERE t.user_id = %s
                ORDER BY l.name, t.name
                """,
                (session["user_id"],),
            )
            teams = cur.fetchall()
    finally:
        conn.close()

    return render_template(
        "panel.html", username=session.get("username"), teams=teams
    )


@app.get("/ligas")
def leagues():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT l.id, l.name, l.status, l.team_target, l.created_at, l.started_at,
                       (SELECT COUNT(*) FROM teams t WHERE t.league_id = l.id) AS team_count,
                       (SELECT COUNT(*) FROM teams t WHERE t.league_id = l.id AND t.enrolled = 1) AS enrolled_count
                FROM leagues l
                ORDER BY l.created_at DESC, l.id DESC
                """
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return render_template("leagues.html", leagues=rows)


@app.route("/ligas/nueva", methods=["GET", "POST"])
@admin_required
def league_new():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("El nombre de la liga es obligatorio.", "error")
            return redirect(url_for("league_new"))
        if len(name) > 100:
            flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
            return redirect(url_for("league_new"))
        team_target, error = _parse_team_target(request.form.get("team_target", ""))
        if error:
            flash(error, "error")
            return redirect(url_for("league_new"))

        conn = None
        try:
            conn = get_db()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO leagues (name, created_by, status, team_target)
                    VALUES (%s, %s, 'draft', %s)
                    """,
                    (name, g.user["id"], team_target),
                )
                league_id = cur.lastrowid
            conn.commit()
        except Exception:
            if conn:
                conn.rollback()
            flash("No se pudo crear la liga.", "error")
            return redirect(url_for("league_new"))
        finally:
            if conn:
                conn.close()

        flash(f"Liga '{name}' creada correctamente.", "success")
        return redirect(url_for("league_detail", league_id=league_id))

    return render_template("league_form.html", league=None)


@app.get("/ligas/<int:league_id>")
def league_detail(league_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            league = _league_or_404(cur, league_id)
            teams = _fetch_league_teams(cur, league_id)
            matches = _fetch_matches(cur, league_id)
    finally:
        conn.close()

    rounds = _league_calendar_rounds(teams, matches)
    standings = compute_standings(teams, matches)
    pending_matches = sum(
        1 for match in matches if match["status"] in ("scheduled", "live")
    )
    target = league.get("team_target")
    missing_teams = max(0, int(target) - len(teams)) if target is not None else 0
    my_team = None
    if g.get("user"):
        my_team = next(
            (
                team
                for team in teams
                if team["user_id"] is not None
                and int(team["user_id"]) == int(g.user["id"])
            ),
            None,
        )
    return render_template(
        "league_detail.html",
        league=league,
        teams=teams,
        rounds=rounds,
        standings=standings,
        missing_teams=missing_teams,
        my_team=my_team,
        pending_matches=pending_matches,
    )


@app.route("/ligas/<int:league_id>/editar", methods=["GET", "POST"])
@admin_required
def league_edit(league_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            league = _league_or_404(cur, league_id)
            if request.method == "POST":
                name = request.form.get("name", "").strip()
                if not name:
                    flash("El nombre de la liga es obligatorio.", "error")
                    return redirect(url_for("league_edit", league_id=league_id))
                if len(name) > 100:
                    flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
                    return redirect(url_for("league_edit", league_id=league_id))
                if league["status"] == "draft":
                    team_target, error = _parse_team_target(
                        request.form.get("team_target", "")
                    )
                    if error:
                        flash(error, "error")
                        return redirect(url_for("league_edit", league_id=league_id))
                    if team_target is not None:
                        cur.execute(
                            "SELECT COUNT(*) AS total FROM teams WHERE league_id = %s",
                            (league_id,),
                        )
                        team_count = int(cur.fetchone()["total"])
                        if team_target < team_count:
                            flash(
                                f"El objetivo no puede ser menor que los {team_count} equipos actuales.",
                                "error",
                            )
                            return redirect(url_for("league_edit", league_id=league_id))
                    cur.execute(
                        "UPDATE leagues SET name = %s, team_target = %s WHERE id = %s",
                        (name, team_target, league_id),
                    )
                else:
                    cur.execute(
                        "UPDATE leagues SET name = %s WHERE id = %s",
                        (name, league_id),
                    )
                conn.commit()
                flash("Liga actualizada.", "success")
                return redirect(url_for("league_detail", league_id=league_id))
    finally:
        conn.close()
    return render_template("league_form.html", league=league)


@app.post("/ligas/<int:league_id>/eliminar")
@admin_required
def league_delete(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            _league_or_404(cur, league_id)
            cur.execute(
                """
                UPDATE players
                SET team_id = NULL, active = 0, left_at = NOW()
                WHERE team_id IN (
                    SELECT id FROM teams WHERE league_id = %s
                )
                """,
                (league_id,),
            )
            cur.execute("DELETE FROM matches WHERE league_id = %s", (league_id,))
            cur.execute("DELETE FROM teams WHERE league_id = %s", (league_id,))
            cur.execute("DELETE FROM leagues WHERE id = %s", (league_id,))
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo eliminar la liga.", "error")
        return redirect(url_for("league_detail", league_id=league_id))
    finally:
        if conn:
            conn.close()

    flash("Liga eliminada.", "success")
    return redirect(url_for("leagues"))


@app.post("/ligas/<int:league_id>/completar")
@admin_required
def league_complete(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            _league_or_404(cur, league_id)
            cur.execute(
                "SELECT status, team_target FROM leagues WHERE id = %s FOR UPDATE",
                (league_id,),
            )
            league = cur.fetchone()
            if league["status"] != "draft":
                flash("Solo se puede completar una liga en borrador.", "error")
                return redirect(url_for("league_detail", league_id=league_id))
            target = league["team_target"]
            if target is None:
                flash(
                    "Define primero un objetivo de equipos en la edición de la liga.",
                    "error",
                )
                return redirect(url_for("league_detail", league_id=league_id))

            cur.execute(
                "SELECT name FROM teams WHERE league_id = %s ORDER BY id",
                (league_id,),
            )
            existing_names = [row["name"] for row in cur.fetchall()]
            missing = int(target) - len(existing_names)
            if missing <= 0:
                flash(
                    f"La liga ya alcanzó el objetivo de {target} equipos.",
                    "success",
                )
                return redirect(url_for("league_detail", league_id=league_id))

            team_names = generate_team_names(existing_names, missing)
            for team_name in team_names:
                team_elo = random_team_elo()
                cur.execute(
                    """
                    INSERT INTO teams
                        (league_id, user_id, name, elo, initial_elo, enrolled)
                    VALUES (%s, NULL, %s, %s, %s, 1)
                    """,
                    (league_id, team_name, team_elo, team_elo),
                )
                team_id = cur.lastrowid
                for player in generate_missing_players([]):
                    player_elo = random_player_elo()
                    cur.execute(
                        """
                        INSERT INTO players
                            (team_id, name, number, is_goalkeeper, active, elo, initial_elo)
                        VALUES (%s, %s, %s, %s, 1, %s, %s)
                        """,
                        (
                            team_id,
                            player["name"],
                            player["number"],
                            player["is_goalkeeper"],
                            player_elo,
                            player_elo,
                        ),
                    )
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo completar la liga.", "error")
        return redirect(url_for("league_detail", league_id=league_id))
    finally:
        if conn:
            conn.close()

    flash(
        f"Liga completada: {len(team_names)} equipo(s) sin dueño con plantilla de 25 jugadores.",
        "success",
    )
    return redirect(url_for("league_detail", league_id=league_id))


@app.post("/ligas/<int:league_id>/iniciar")
@admin_required
def league_start(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            league = _league_or_404(cur, league_id)
            if league["status"] != "draft":
                flash("La liga ya está iniciada o finalizada.", "error")
                return redirect(url_for("league_detail", league_id=league_id))

            teams = _fetch_league_teams(cur, league_id)
            if not teams:
                flash("La liga no tiene equipos.", "error")
                return redirect(url_for("league_detail", league_id=league_id))

            eligible_ids = []
            excluded_names = []
            for team in teams:
                cur.execute(
                    """
                    SELECT COUNT(*) AS total,
                           COALESCE(SUM(is_goalkeeper), 0) AS goalkeepers
                    FROM players
                    WHERE team_id = %s AND active = 1
                    """,
                    (team["id"],),
                )
                counts = cur.fetchone()
                total = int(counts["total"])
                goalkeepers = int(counts["goalkeepers"])
                eligible = 13 <= total <= 25 and 1 <= goalkeepers <= 3
                cur.execute(
                    "UPDATE teams SET enrolled = %s WHERE id = %s",
                    (1 if eligible else 0, team["id"]),
                )
                if eligible:
                    eligible_ids.append(int(team["id"]))
                else:
                    excluded_names.append(team["name"])

            if len(eligible_ids) < 2:
                conn.rollback()
                flash(
                    "Se necesitan al menos 2 equipos elegibles "
                    "(13-25 jugadores activos y 1-3 porteros).",
                    "error",
                )
                return redirect(url_for("league_detail", league_id=league_id))

            cur.execute("DELETE FROM matches WHERE league_id = %s", (league_id,))
            fixtures = generate_double_round_robin(eligible_ids)
            for fixture in fixtures:
                cur.execute(
                    """
                    INSERT INTO matches
                        (league_id, round_number, match_order, home_team_id,
                         away_team_id, status)
                    VALUES (%s, %s, %s, %s, %s, 'scheduled')
                    """,
                    (
                        league_id,
                        fixture["round_number"],
                        fixture["match_order"],
                        fixture["home_team_id"],
                        fixture["away_team_id"],
                    ),
                )
            cur.execute(
                """
                UPDATE leagues
                SET status = 'active', started_at = NOW(), finished_at = NULL
                WHERE id = %s
                """,
                (league_id,),
            )
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo iniciar la liga.", "error")
        return redirect(url_for("league_detail", league_id=league_id))
    finally:
        if conn:
            conn.close()

    message = "Liga iniciada y calendario generado."
    if excluded_names:
        message += " Equipos excluidos: " + ", ".join(excluded_names) + "."
    flash(message, "success")
    return redirect(url_for("league_detail", league_id=league_id))


@app.post("/ligas/<int:league_id>/reiniciar")
@admin_required
def league_reset(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            _league_or_404(cur, league_id)
            cur.execute("DELETE FROM matches WHERE league_id = %s", (league_id,))
            cur.execute(
                "UPDATE teams SET enrolled = 1 WHERE league_id = %s",
                (league_id,),
            )
            cur.execute(
                """
                UPDATE leagues
                SET status = 'draft', started_at = NULL, finished_at = NULL
                WHERE id = %s
                """,
                (league_id,),
            )
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo reiniciar la liga.", "error")
        return redirect(url_for("league_detail", league_id=league_id))
    finally:
        if conn:
            conn.close()

    flash(
        "Liga reiniciada: calendario eliminado y Elo inicial conservado. Los equipos excluidos vuelven a estar disponibles.",
        "success",
    )
    return redirect(url_for("league_detail", league_id=league_id))


@app.post("/ligas/<int:league_id>/finalizar")
@admin_required
def league_finish(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            league = _league_or_404(cur, league_id)
            if league["status"] != "active":
                flash("Solo se puede finalizar una liga activa.", "error")
                return redirect(url_for("league_detail", league_id=league_id))
            cur.execute(
                """
                SELECT COUNT(*) AS pending
                FROM matches
                WHERE league_id = %s AND status NOT IN ('finished', 'awarded')
                """,
                (league_id,),
            )
            pending = int((cur.fetchone() or {}).get("pending") or 0)
            if pending:
                flash(
                    f"Quedan {pending} partido(s) sin finalizar. Termínalos o resuélvelos antes de cerrar la liga.",
                    "error",
                )
                return redirect(url_for("league_detail", league_id=league_id))
            cur.execute(
                "UPDATE leagues SET status = 'finished', finished_at = NOW() WHERE id = %s",
                (league_id,),
            )
        archive_id = _archive_league(conn, league_id)
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo finalizar la liga.", "error")
        return redirect(url_for("league_detail", league_id=league_id))
    finally:
        if conn:
            conn.close()

    flash(
        f"Liga finalizada y guardada en el historial (#{archive_id}).",
        "success",
    )
    return redirect(url_for("league_detail", league_id=league_id))


@app.post("/ligas/<int:league_id>/aleatorizar-elo")
@admin_required
def league_randomize_elo(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            _league_or_404(cur, league_id)
            cur.execute(
                "SELECT status FROM leagues WHERE id = %s FOR UPDATE", (league_id,)
            )
            league = cur.fetchone()
            if league["status"] != "draft":
                flash(
                    "Solo se puede aleatorizar el Elo en una liga en borrador.",
                    "error",
                )
                return redirect(url_for("league_detail", league_id=league_id))

            cur.execute("SELECT id FROM teams WHERE league_id = %s", (league_id,))
            team_ids = [int(row["id"]) for row in cur.fetchall()]
            for team_id in team_ids:
                elo_value = random_team_elo()
                cur.execute(
                    """
                    UPDATE teams
                    SET elo = %s, initial_elo = %s
                    WHERE id = %s
                    """,
                    (elo_value, elo_value, team_id),
                )

            cur.execute(
                """
                SELECT p.id
                FROM players p
                JOIN teams t ON t.id = p.team_id
                WHERE t.league_id = %s AND p.active = 1
                """,
                (league_id,),
            )
            player_ids = [int(row["id"]) for row in cur.fetchall()]
            for player_id in player_ids:
                elo_value = random_player_elo()
                cur.execute(
                    """
                    UPDATE players
                    SET elo = %s, initial_elo = %s
                    WHERE id = %s
                    """,
                    (elo_value, elo_value, player_id),
                )
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo aleatorizar el Elo.", "error")
        return redirect(url_for("league_detail", league_id=league_id))
    finally:
        if conn:
            conn.close()

    flash(
        f"Elo aleatorizado: {len(team_ids)} equipo(s) y {len(player_ids)} jugador(es) activo(s).",
        "success",
    )
    return redirect(url_for("league_detail", league_id=league_id))


@app.post("/ligas/<int:league_id>/simular")
@admin_required
def league_simulate(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            _league_or_404(cur, league_id)
            cur.execute(
                "SELECT status FROM leagues WHERE id = %s FOR UPDATE", (league_id,)
            )
            league = cur.fetchone()
            if league["status"] != "active":
                flash("Solo se puede simular una liga activa.", "error")
                return redirect(url_for("league_detail", league_id=league_id))
            cur.execute(
                """
                SELECT id FROM matches
                WHERE league_id = %s AND status IN ('scheduled', 'live')
                ORDER BY round_number, match_order, id
                """,
                (league_id,),
            )
            match_ids = [int(row["id"]) for row in cur.fetchall()]

        if not match_ids:
            flash("No hay partidos pendientes por simular.", "error")
            return redirect(url_for("league_detail", league_id=league_id))

        rng = random.Random()
        awarded_count = 0
        for match_id in match_ids:
            with conn.cursor() as cur:
                match = _match_or_404(cur, match_id)
            result = _simulate_match_in_transaction(conn, match, rng)
            if result["status"] == "awarded":
                awarded_count += 1

        _recalculate_elo(conn, league_id)
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE leagues SET status = 'finished', finished_at = NOW() WHERE id = %s",
                (league_id,),
            )
        archive_id = _archive_league(conn, league_id)
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo simular la temporada.", "error")
        return redirect(url_for("league_detail", league_id=league_id))
    finally:
        if conn:
            conn.close()

    flash(
        f"Temporada simulada: {len(match_ids)} partido(s), "
        f"{awarded_count} adjudicado(s). Liga finalizada y guardada en el historial "
        f"(#{archive_id}).",
        "success",
    )
    return redirect(url_for("history_detail", archive_id=archive_id))


@app.post("/partidos/<int:match_id>/simular")
@admin_required
def match_simulate(match_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            match = _match_or_404(cur, match_id)
            cur.execute(
                "SELECT status FROM leagues WHERE id = %s FOR UPDATE",
                (match["league_id"],),
            )
            league = cur.fetchone()
            if not league or league["status"] != "active":
                flash("La liga no está activa.", "error")
                return redirect(url_for("match_detail", match_id=match_id))
            if match["status"] not in ("scheduled", "live"):
                flash("Solo se puede simular un partido pendiente o en juego.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

        result = _simulate_match_in_transaction(conn, match, random.Random())
        _recalculate_elo(conn, match["league_id"])
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo simular el partido.", "error")
        return redirect(url_for("match_detail", match_id=match_id))
    finally:
        if conn:
            conn.close()

    flash(_simulation_message(result), "success")
    return redirect(url_for("match_detail", match_id=match_id))


@app.get("/historial")
def history_list():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, source_league_id, league_name, champion_name,
                       team_count, archived_at
                FROM season_archives
                ORDER BY archived_at DESC, id DESC
                """
            )
            archives = cur.fetchall()
    finally:
        conn.close()
    return render_template("history_list.html", archives=archives)


@app.get("/historial/<int:archive_id>")
def history_detail(archive_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM season_archives WHERE id = %s", (archive_id,))
            archive = cur.fetchone()
    finally:
        conn.close()
    if not archive:
        abort(404)
    snapshot = json.loads(archive["snapshot"])
    return render_template(
        "history_detail.html", archive=archive, snapshot=snapshot
    )


@app.get("/ligas/<int:league_id>/sanciones")
def league_discipline(league_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            league = _league_or_404(cur, league_id)
        data = _load_discipline_context(conn, league_id)
    finally:
        conn.close()

    rows = []
    for team in data["teams"]:
        team_players = [
            p for p in data["players"] if int(p["team_id"]) == int(team["id"])
        ]
        state = compute_discipline(
            data["matches"],
            data["lineups"],
            data["events"],
            [p["id"] for p in team_players],
            team_id=team["id"],
        )
        for player in team_players:
            st = state[int(player["id"])]
            rows.append(
                {
                    "team_name": team["name"],
                    "player_id": player["id"],
                    "player_name": player["name"],
                    "number": player["number"],
                    "is_goalkeeper": player["is_goalkeeper"],
                    "yellow_count": st["yellow_count"],
                    "remaining_ban": st["remaining_ban"],
                    "red_cards": st["red_cards"],
                    "second_yellows": st["second_yellows"],
                    "bans_total": st["bans_total"],
                    "suspended": st["remaining_ban"] > 0,
                }
            )
    rows.sort(
        key=lambda row: (
            row["team_name"].lower(),
            -row["remaining_ban"],
            -row["yellow_count"],
            row["number"],
        )
    )
    return render_template(
        "league_discipline.html", league=league, rows=rows
    )


@app.route("/ligas/<int:league_id>/equipo/nuevo", methods=["GET", "POST"])
@admin_required
def team_new(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            league = _league_or_404(cur, league_id)
            if league["status"] != "draft":
                flash(
                    "Solo se pueden crear equipos antes de iniciar la liga. Reinicia la liga para inscribir nuevos equipos.",
                    "error",
                )
                return redirect(url_for("league_detail", league_id=league_id))

            target = league.get("team_target")
            if target is not None:
                cur.execute(
                    "SELECT COUNT(*) AS total FROM teams WHERE league_id = %s",
                    (league_id,),
                )
                team_count = int(cur.fetchone()["total"])
                if team_count >= int(target):
                    flash(
                        f"La liga ya alcanzó el objetivo de {target} equipos. "
                        "Amplía el objetivo para crear más.",
                        "error",
                    )
                    return redirect(url_for("league_detail", league_id=league_id))

            cur.execute("SELECT id, username FROM users ORDER BY username")
            users = cur.fetchall()

            if request.method == "POST":
                name = request.form.get("name", "").strip()
                coach_raw = request.form.get("user_id", "").strip()
                if not name:
                    flash("El nombre del equipo es obligatorio.", "error")
                    return redirect(url_for("team_new", league_id=league_id))
                if len(name) > 100:
                    flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
                    return redirect(url_for("team_new", league_id=league_id))
                coach_id = None
                if coach_raw:
                    coach_id, error = _parse_int(coach_raw, "El entrenador")
                    if error:
                        flash(error, "error")
                        return redirect(url_for("team_new", league_id=league_id))
                    cur.execute("SELECT id FROM users WHERE id = %s", (coach_id,))
                    if not cur.fetchone():
                        flash("El entrenador seleccionado no existe.", "error")
                        return redirect(url_for("team_new", league_id=league_id))
                try:
                    team_elo = random_team_elo()
                    cur.execute(
                        """
                        INSERT INTO teams
                            (league_id, user_id, name, elo, initial_elo, enrolled)
                        VALUES (%s, %s, %s, %s, %s, 1)
                        """,
                        (league_id, coach_id, name, team_elo, team_elo),
                    )
                    team_id = cur.lastrowid
                except (pymysql.err.IntegrityError, sqlite3.IntegrityError):
                    conn.rollback()
                    if coach_id is None:
                        message = "El nombre del equipo ya está en uso en esta liga."
                    else:
                        message = (
                            "Ese entrenador ya tiene un equipo en esta liga o el nombre está en uso."
                        )
                    flash(message, "error")
                    return redirect(url_for("team_new", league_id=league_id))
                conn.commit()
                flash(f"Equipo '{name}' creado correctamente.", "success")
                return redirect(url_for("team_detail", team_id=team_id))
    finally:
        if conn:
            conn.close()

    return render_template(
        "team_form.html", league=league, team=None, users=users
    )


@app.route("/admin/equipos/<int:team_id>/editar", methods=["GET", "POST"])
@admin_required
def team_edit(team_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            team = _team_or_404(cur, team_id)
            cur.execute("SELECT id, username FROM users ORDER BY username")
            users = cur.fetchall()

            if request.method == "POST":
                name = request.form.get("name", "").strip()
                coach_raw = request.form.get("user_id", "").strip()
                if not name:
                    flash("El nombre del equipo es obligatorio.", "error")
                    return redirect(url_for("team_edit", team_id=team_id))
                if len(name) > 100:
                    flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
                    return redirect(url_for("team_edit", team_id=team_id))
                coach_id = None
                if coach_raw:
                    coach_id, error = _parse_int(coach_raw, "El entrenador")
                    if error:
                        flash(error, "error")
                        return redirect(url_for("team_edit", team_id=team_id))
                    cur.execute("SELECT id FROM users WHERE id = %s", (coach_id,))
                    if not cur.fetchone():
                        flash("El entrenador seleccionado no existe.", "error")
                        return redirect(url_for("team_edit", team_id=team_id))
                try:
                    cur.execute(
                        "UPDATE teams SET name = %s, user_id = %s WHERE id = %s",
                        (name, coach_id, team_id),
                    )
                    conn.commit()
                except (pymysql.err.IntegrityError, sqlite3.IntegrityError):
                    conn.rollback()
                    flash(
                        "Ese entrenador ya tiene un equipo en esta liga o el nombre está en uso.",
                        "error",
                    )
                    return redirect(url_for("team_edit", team_id=team_id))
                flash("Equipo actualizado.", "success")
                return redirect(url_for("team_detail", team_id=team_id))
    finally:
        if conn:
            conn.close()

    return render_template(
        "team_form.html", league=None, team=team, users=users
    )


@app.post("/admin/equipos/<int:team_id>/eliminar")
@admin_required
def team_delete(team_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            team = _team_or_404(cur, team_id)
            cur.execute(
                "SELECT COUNT(*) AS total FROM matches WHERE home_team_id = %s OR away_team_id = %s",
                (team_id, team_id),
            )
            total = int((cur.fetchone() or {}).get("total") or 0)
            if total:
                flash(
                    "No se puede eliminar un equipo con partidos. Reinicia la liga o elimina la liga completa.",
                    "error",
                )
                return redirect(url_for("team_detail", team_id=team_id))
            cur.execute(
                "UPDATE players SET team_id = NULL, active = 0, left_at = NOW() WHERE team_id = %s",
                (team_id,),
            )
            cur.execute("DELETE FROM teams WHERE id = %s", (team_id,))
            league_id = team["league_id"]
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo eliminar el equipo.", "error")
        return redirect(url_for("team_detail", team_id=team_id))
    finally:
        if conn:
            conn.close()

    flash("Equipo eliminado.", "success")
    return redirect(url_for("league_detail", league_id=league_id))


@app.get("/equipos/<int:team_id>")
def team_detail(team_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            team = _team_or_404(cur, team_id)
            cur.execute(
                """
                SELECT id, name, number, is_goalkeeper, elo, active, created_at
                FROM players
                WHERE team_id = %s AND active = 1
                ORDER BY number
                """,
                (team_id,),
            )
            players = cur.fetchall()
    finally:
        conn.close()

    goalkeeper_count = sum(1 for p in players if int(p["is_goalkeeper"]) == 1)
    can_edit = _can_manage_team(team)
    return render_template(
        "team_detail.html",
        team=team,
        players=players,
        goalkeeper_count=goalkeeper_count,
        can_edit=can_edit,
    )


@app.post("/equipos/<int:team_id>/jugadores")
@login_required
def player_add(team_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            team = _team_or_404(cur, team_id)
            _require_team_manager(team)

            name = request.form.get("name", "").strip()
            number_raw = request.form.get("number", "").strip()
            is_goalkeeper = request.form.get("is_goalkeeper") == "1"
            if not name or not number_raw:
                flash("El nombre y el dorsal son obligatorios.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if len(name) > 100:
                flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            number, error = _parse_int(number_raw, "El dorsal")
            if error:
                flash(error, "error")
                return redirect(url_for("team_detail", team_id=team_id))

            cur.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(is_goalkeeper), 0) AS goalkeepers
                FROM players
                WHERE team_id = %s AND active = 1
                """,
                (team_id,),
            )
            counts = cur.fetchone()
            total = int(counts["total"])
            goalkeepers = int(counts["goalkeepers"])
            if total >= 25:
                flash("La plantilla ya tiene el máximo de 25 jugadores.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if is_goalkeeper and goalkeepers >= 3:
                flash("El equipo ya tiene el máximo de 3 porteros.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if is_goalkeeper and number not in GOALKEEPER_NUMBERS:
                flash("Un portero debe llevar el dorsal 1, 13 o 25.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if not is_goalkeeper and number not in FIELD_NUMBERS:
                flash("Un jugador de campo debe llevar un dorsal entre 2 y 25.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

            cur.execute(
                "SELECT id FROM players WHERE team_id = %s AND number = %s",
                (team_id, number),
            )
            if cur.fetchone():
                flash("Ese dorsal ya está en uso en este equipo.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

            try:
                player_elo = random_player_elo()
                cur.execute(
                    """
                    INSERT INTO players
                        (team_id, name, number, is_goalkeeper, active, elo, initial_elo)
                    VALUES (%s, %s, %s, %s, 1, %s, %s)
                    """,
                    (
                        team_id,
                        name,
                        number,
                        1 if is_goalkeeper else 0,
                        player_elo,
                        player_elo,
                    ),
                )
                conn.commit()
            except (pymysql.err.IntegrityError, sqlite3.IntegrityError):
                conn.rollback()
                flash("Ese dorsal ya está en uso en este equipo.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

        flash(f"Jugador '{name}' añadido correctamente.", "success")
    finally:
        if conn:
            conn.close()

    return redirect(url_for("team_detail", team_id=team_id))


@app.post("/equipos/<int:team_id>/jugadores/<int:player_id>/editar")
@login_required
def player_edit(team_id, player_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            team = _team_or_404(cur, team_id)
            _require_team_manager(team)
            cur.execute(
                "SELECT * FROM players WHERE id = %s AND team_id = %s AND active = 1",
                (player_id, team_id),
            )
            player = cur.fetchone()
            if not player:
                abort(404)

            name = request.form.get("name", "").strip()
            number_raw = request.form.get("number", "").strip()
            is_goalkeeper = request.form.get("is_goalkeeper") == "1"
            if not name or not number_raw:
                flash("El nombre y el dorsal son obligatorios.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if len(name) > 100:
                flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            number, error = _parse_int(number_raw, "El dorsal")
            if error:
                flash(error, "error")
                return redirect(url_for("team_detail", team_id=team_id))

            cur.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(is_goalkeeper), 0) AS goalkeepers
                FROM players
                WHERE team_id = %s AND active = 1 AND id <> %s
                """,
                (team_id, player_id),
            )
            counts = cur.fetchone()
            total = int(counts["total"])
            goalkeepers = int(counts["goalkeepers"])
            if total + 1 > 25:
                flash("La plantilla ya tiene el máximo de 25 jugadores.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if is_goalkeeper and goalkeepers >= 3:
                flash("El equipo ya tiene el máximo de 3 porteros.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if is_goalkeeper and number not in GOALKEEPER_NUMBERS:
                flash("Un portero debe llevar el dorsal 1, 13 o 25.", "error")
                return redirect(url_for("team_detail", team_id=team_id))
            if not is_goalkeeper and number not in FIELD_NUMBERS:
                flash("Un jugador de campo debe llevar un dorsal entre 2 y 25.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

            cur.execute(
                "SELECT id FROM players WHERE team_id = %s AND number = %s AND id <> %s",
                (team_id, number, player_id),
            )
            if cur.fetchone():
                flash("Ese dorsal ya está en uso en este equipo.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

            try:
                cur.execute(
                    """
                    UPDATE players
                    SET name = %s, number = %s, is_goalkeeper = %s
                    WHERE id = %s AND team_id = %s
                    """,
                    (name, number, 1 if is_goalkeeper else 0, player_id, team_id),
                )
                conn.commit()
            except (pymysql.err.IntegrityError, sqlite3.IntegrityError):
                conn.rollback()
                flash("Ese dorsal ya está en uso en este equipo.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

        flash("Jugador actualizado.", "success")
    finally:
        if conn:
            conn.close()

    return redirect(url_for("team_detail", team_id=team_id))


@app.post("/equipos/<int:team_id>/jugadores/<int:player_id>/eliminar")
@login_required
def player_delete(team_id, player_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            team = _team_or_404(cur, team_id)
            _require_team_manager(team)
            cur.execute(
                """
                UPDATE players
                SET team_id = NULL, active = 0, left_at = NOW()
                WHERE id = %s AND team_id = %s
                """,
                (player_id, team_id),
            )
            removed = cur.rowcount
            conn.commit()
    finally:
        if conn:
            conn.close()

    if removed:
        flash("Jugador dado de baja: se conservan su historial y su Elo.", "success")
    else:
        flash("Jugador no encontrado.", "error")
    return redirect(url_for("team_detail", team_id=team_id))


@app.post("/equipos/<int:team_id>/jugadores/generar")
@login_required
def team_generate(team_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            team = _team_or_404(cur, team_id)
            _require_team_manager(team)
            cur.execute(
                """
                SELECT id, name, number, is_goalkeeper
                FROM players
                WHERE team_id = %s AND active = 1
                """,
                (team_id,),
            )
            existing = cur.fetchall()
            new_players = generate_missing_players(existing)
            if not new_players:
                flash(
                    "La plantilla ya está completa o no quedan dorsales disponibles.",
                    "error",
                )
                return redirect(url_for("team_detail", team_id=team_id))
            for player in new_players:
                player_elo = random_player_elo()
                cur.execute(
                    """
                    INSERT INTO players
                        (team_id, name, number, is_goalkeeper, active, elo, initial_elo)
                    VALUES (%s, %s, %s, %s, 1, %s, %s)
                    """,
                    (
                        team_id,
                        player["name"],
                        player["number"],
                        player["is_goalkeeper"],
                        player_elo,
                        player_elo,
                    ),
                )
        conn.commit()
    except (pymysql.err.IntegrityError, sqlite3.IntegrityError):
        if conn:
            conn.rollback()
        flash("No se pudo generar la plantilla: hay dorsales duplicados.", "error")
        return redirect(url_for("team_detail", team_id=team_id))
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo generar la plantilla.", "error")
        return redirect(url_for("team_detail", team_id=team_id))
    finally:
        if conn:
            conn.close()

    flash(
        f"Plantilla generada: {len(new_players)} jugador(es) añadido(s).",
        "success",
    )
    return redirect(url_for("team_detail", team_id=team_id))


@app.get("/jugadores/<int:player_id>")
def player_detail(player_id):
    conn = get_db()
    try:
        player, stats = _fetch_player_stats(conn, player_id)
    finally:
        conn.close()
    if not player:
        abort(404)
    return render_template("player_detail.html", player=player, stats=stats)


@app.get("/admin")
@admin_required
def admin_dashboard():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                  (SELECT COUNT(*) FROM users) AS users,
                  (SELECT COUNT(*) FROM leagues) AS leagues,
                  (SELECT COUNT(*) FROM teams) AS teams,
                  (SELECT COUNT(*) FROM matches) AS matches,
                  (SELECT COUNT(*) FROM users WHERE role = 'admin') AS admins
                """
            )
            counts = cur.fetchone()
    finally:
        conn.close()
    return render_template("admin_dashboard.html", counts=counts)


@app.get("/admin/usuarios")
@admin_required
def admin_users():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.username, u.role, u.created_at,
                       (SELECT COUNT(*) FROM teams t WHERE t.user_id = u.id) AS team_count,
                       (SELECT COUNT(*) FROM leagues l WHERE l.created_by = u.id) AS league_count
                FROM users u
                ORDER BY u.role DESC, u.username
                """
            )
            users = cur.fetchall()
    finally:
        conn.close()
    return render_template("admin_users.html", users=users)


@app.post("/admin/usuarios/<int:user_id>/rol")
@admin_required
def admin_user_role(user_id):
    role = request.form.get("role", "").strip()
    if role not in ("user", "admin"):
        flash("Rol no válido.", "error")
        return redirect(url_for("admin_users"))
    if int(user_id) == int(g.user["id"]):
        flash("No puedes cambiar tu propio rol.", "error")
        return redirect(url_for("admin_users"))

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, role FROM users WHERE id = %s", (user_id,))
            target = cur.fetchone()
            if not target:
                abort(404)
            if target["role"] == "admin" and role == "user":
                cur.execute("SELECT COUNT(*) AS total FROM users WHERE role = 'admin'")
                if int(cur.fetchone()["total"]) <= 1:
                    flash("Debe quedar al menos un administrador.", "error")
                    return redirect(url_for("admin_users"))
            cur.execute("UPDATE users SET role = %s WHERE id = %s", (role, user_id))
        conn.commit()
    finally:
        if conn:
            conn.close()

    flash(f"Rol de '{target['username']}' actualizado a {role}.", "success")
    return redirect(url_for("admin_users"))


@app.post("/admin/usuarios/<int:user_id>/eliminar")
@admin_required
def admin_user_delete(user_id):
    if int(user_id) == int(g.user["id"]):
        flash("No puedes eliminar tu propia cuenta.", "error")
        return redirect(url_for("admin_users"))

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, role FROM users WHERE id = %s", (user_id,))
            target = cur.fetchone()
            if not target:
                abort(404)
            if target["role"] == "admin":
                cur.execute("SELECT COUNT(*) AS total FROM users WHERE role = 'admin'")
                if int(cur.fetchone()["total"]) <= 1:
                    flash("Debe quedar al menos un administrador.", "error")
                    return redirect(url_for("admin_users"))

            cur.execute(
                "UPDATE teams SET user_id = NULL WHERE user_id = %s", (user_id,)
            )
            cur.execute(
                "UPDATE leagues SET created_by = %s WHERE created_by = %s",
                (g.user["id"], user_id),
            )
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        flash("No se pudo eliminar el usuario.", "error")
        return redirect(url_for("admin_users"))
    finally:
        if conn:
            conn.close()

    flash(f"Usuario '{target['username']}' eliminado.", "success")
    return redirect(url_for("admin_users"))


@app.get("/partidos/<int:match_id>")
def match_detail(match_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            match = _match_or_404(cur, match_id)
            cur.execute(
                """
                SELECT ml.*, p.name AS player_name, p.number AS player_number,
                       p.is_goalkeeper AS profile_goalkeeper
                FROM match_lineups ml
                JOIN players p ON p.id = ml.player_id
                WHERE ml.match_id = %s
                ORDER BY ml.team_id, ml.is_goalkeeper DESC, p.number
                """,
                (match_id,),
            )
            lineups = cur.fetchall()
            cur.execute(
                """
                SELECT me.*, p.name AS player_name, a.name AS assist_name
                FROM match_events me
                JOIN players p ON p.id = me.player_id
                LEFT JOIN players a ON a.id = me.assist_player_id
                WHERE me.match_id = %s
                ORDER BY me.minute IS NULL, me.minute, me.id
                """,
                (match_id,),
            )
            events = cur.fetchall()
        on_field = _on_field_info(conn, match_id)
    finally:
        conn.close()

    home_id = int(match["home_team_id"])
    away_id = int(match["away_team_id"])
    home_lineup = [row for row in lineups if int(row["team_id"]) == home_id]
    away_lineup = [row for row in lineups if int(row["team_id"]) == away_id]
    home_on_field = on_field.get(home_id, {}).get("on_field", 0)
    away_on_field = on_field.get(away_id, {}).get("on_field", 0)
    prediction = None
    if match["status"] == "scheduled":
        prediction = poisson_prediction(match["home_elo"], match["away_elo"])

    events_allowed = False
    if g.get("user") and g.user["role"] == "admin":
        if match["status"] in ("live", "finished"):
            events_allowed = True
        elif match["status"] == "awarded" and match["award_reason"] == "under_min":
            events_allowed = True

    return render_template(
        "match_detail.html",
        match=match,
        home_lineup=home_lineup,
        away_lineup=away_lineup,
        home_on_field=home_on_field,
        away_on_field=away_on_field,
        events=events,
        prediction=prediction,
        events_allowed=events_allowed,
    )


@app.route(
    "/partidos/<int:match_id>/equipo/<int:team_id>/alineacion",
    methods=["GET", "POST"],
)
@admin_required
def match_lineup(match_id, team_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            match = _match_or_404(cur, match_id)
            home_id = int(match["home_team_id"])
            away_id = int(match["away_team_id"])
            if team_id not in (home_id, away_id):
                abort(404)
            if match["league_status"] != "active":
                flash("La liga debe estar activa para gestionar alineaciones.", "error")
                return redirect(url_for("match_detail", match_id=match_id))
            if match["status"] != "scheduled":
                flash("La alineación ya no se puede editar una vez iniciado el partido.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            players = _team_availability(conn, match, team_id)
            available = [p for p in players if p["available"]]
            lineup = _lineup_rows(conn, match_id, team_id)
            selected_ids = [int(row["player_id"]) for row in lineup]

            if request.method == "POST":
                if len(available) < 7:
                    flash(
                        "Hay menos de 7 jugadores disponibles: el partido se resolverá por incomparecencia.",
                        "error",
                    )
                    return redirect(url_for("match_detail", match_id=match_id))
                is_auto = request.form.get("action") == "auto"
                if is_auto:
                    generated = auto_lineup(available)
                    if not generated:
                        flash("No se pudo autocompletar la alineación.", "error")
                        return redirect(
                            url_for(
                                "match_lineup",
                                match_id=match_id,
                                team_id=team_id,
                            )
                        )
                    selected = generated["selected_ids"]
                    goalkeeper_id = generated["goalkeeper_id"]
                    captain_id = generated["captain_id"]
                else:
                    selected_raw = request.form.getlist("player_id")
                    selected = []
                    for raw in selected_raw:
                        if raw.strip().isdigit():
                            selected.append(int(raw))
                    gk_raw = request.form.get("goalkeeper_id", "").strip()
                    captain_raw = request.form.get("captain_id", "").strip()
                    goalkeeper_id = int(gk_raw) if gk_raw.isdigit() else None
                    captain_id = int(captain_raw) if captain_raw.isdigit() else None

                ok, error = lineup_validation(
                    available, selected, goalkeeper_id, captain_id
                )
                if not ok:
                    flash(error, "error")
                    return redirect(
                        url_for(
                            "match_lineup",
                            match_id=match_id,
                            team_id=team_id,
                        )
                    )

                try:
                    with conn.cursor() as cur2:
                        cur2.execute(
                            "DELETE FROM match_lineups WHERE match_id = %s AND team_id = %s",
                            (match_id, team_id),
                        )
                        for pid in selected:
                            cur2.execute(
                                """
                                INSERT INTO match_lineups
                                    (match_id, team_id, player_id, is_goalkeeper, is_captain)
                                VALUES (%s, %s, %s, %s, %s)
                                """,
                                (
                                    match_id,
                                    team_id,
                                    pid,
                                    1 if pid == goalkeeper_id else 0,
                                    1 if pid == captain_id else 0,
                                ),
                            )
                    conn.commit()
                except Exception:
                    conn.rollback()
                    flash("No se pudo guardar la alineación.", "error")
                    return redirect(
                        url_for(
                            "match_lineup",
                            match_id=match_id,
                            team_id=team_id,
                        )
                    )

                if is_auto:
                    flash("Alineación autocompletada y guardada.", "success")
                else:
                    flash("Alineación guardada.", "success")
                return redirect(url_for("match_detail", match_id=match_id))

            if lineup:
                preselected = selected_ids
                gk_id = next(
                    (
                        int(row["player_id"])
                        for row in lineup
                        if int(row["is_goalkeeper"]) == 1
                    ),
                    None,
                )
                captain_id = next(
                    (
                        int(row["player_id"])
                        for row in lineup
                        if int(row["is_captain"]) == 1
                    ),
                    None,
                )
            else:
                preselected = []
                gk_id = None
                captain_id = None
                if 7 <= len(available) <= 10:
                    preselected = [int(p["id"]) for p in available]
                if preselected:
                    real_gk = [
                        p
                        for p in available
                        if int(p["is_goalkeeper"]) == 1
                        and int(p["id"]) in preselected
                    ]
                    gk_id = int(real_gk[0]["id"]) if real_gk else int(preselected[0])
                    captain_id = int(preselected[0])
            team_name = match["home_name"] if team_id == home_id else match["away_name"]
            opponent_name = match["away_name"] if team_id == home_id else match["home_name"]

        return render_template(
            "match_lineup.html",
            match=match,
            team_id=team_id,
            team_name=team_name,
            opponent_name=opponent_name,
            players=players,
            available=available,
            preselected=set(preselected),
            preselected_gk=gk_id,
            preselected_captain=captain_id,
        )
    finally:
        if conn:
            conn.close()


@app.post("/partidos/<int:match_id>/iniciar")
@admin_required
def match_start(match_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            match = _match_or_404(cur, match_id)
            if match["league_status"] != "active":
                flash("La liga no está activa.", "error")
                return redirect(url_for("match_detail", match_id=match_id))
            if match["status"] != "scheduled":
                flash("El partido ya fue iniciado o finalizado.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            home_id = int(match["home_team_id"])
            away_id = int(match["away_team_id"])
            home_players = _team_availability(conn, match, home_id)
            away_players = _team_availability(conn, match, away_id)
            home_available = [p for p in home_players if p["available"]]
            away_available = [p for p in away_players if p["available"]]

            if len(home_available) < 7 or len(away_available) < 7:
                if len(home_available) < 7 and len(away_available) < 7:
                    winner_id = None
                    message = "Ambos equipos tienen menos de 7 disponibles: partido adjudicado 0-0."
                elif len(home_available) < 7:
                    winner_id = away_id
                    message = f"3-0 para {match['away_name']} por incomparecencia."
                else:
                    winner_id = home_id
                    message = f"3-0 para {match['home_name']} por incomparecencia."
                _award_no_show(conn, match, winner_id)
                conn.commit()
                flash(message, "success")
                return redirect(url_for("match_detail", match_id=match_id))

            ok_home, error_home = _validate_saved_lineup(
                conn, match, home_id, home_available
            )
            if not ok_home:
                flash(f"No se puede iniciar: {match['home_name']}: {error_home}", "error")
                return redirect(url_for("match_detail", match_id=match_id))
            ok_away, error_away = _validate_saved_lineup(
                conn, match, away_id, away_available
            )
            if not ok_away:
                flash(f"No se puede iniciar: {match['away_name']}: {error_away}", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            with conn.cursor() as cur2:
                cur2.execute(
                    """
                    UPDATE matches
                    SET status = 'live', started_at = NOW(), played_at = NULL,
                        award_reason = NULL, home_goals = 0, away_goals = 0
                    WHERE id = %s
                    """,
                    (match_id,),
                )
            conn.commit()
    finally:
        if conn:
            conn.close()

    flash("Partido iniciado. Ya se pueden registrar eventos.", "success")
    return redirect(url_for("match_detail", match_id=match_id))


@app.post("/partidos/<int:match_id>/finalizar")
@admin_required
def match_finish(match_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            match = _match_or_404(cur, match_id)
            if match["status"] != "live":
                flash("Solo se puede finalizar un partido en juego.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            home_id = int(match["home_team_id"])
            away_id = int(match["away_team_id"])
            info = _on_field_info(conn, match_id)
            home_on = info.get(home_id, {}).get("on_field", 0)
            away_on = info.get(away_id, {}).get("on_field", 0)
            if home_on < 7 or away_on < 7:
                if home_on < 7 and away_on < 7:
                    winner_id = None
                    message = "Ambos equipos bajaron de 7: partido adjudicado 0-0."
                elif home_on < 7:
                    winner_id = away_id
                    message = f"3-0 para {match['away_name']} por bajar de 7 jugadores."
                else:
                    winner_id = home_id
                    message = f"3-0 para {match['home_name']} por bajar de 7 jugadores."
                _set_under_min_award(conn, match, winner_id)
                conn.commit()
                flash(message, "success")
                return redirect(url_for("match_detail", match_id=match_id))

            _refresh_score(conn, match_id)
            with conn.cursor() as cur2:
                cur2.execute(
                    """
                    UPDATE matches
                    SET status = 'finished', award_reason = NULL, played_at = NOW()
                    WHERE id = %s
                    """,
                    (match_id,),
                )
            _recalculate_elo(conn, match["league_id"])
            conn.commit()
    finally:
        if conn:
            conn.close()

    flash("Partido finalizado. Elo y clasificación actualizados.", "success")
    return redirect(url_for("match_detail", match_id=match_id))


@app.post("/partidos/<int:match_id>/eventos")
@admin_required
def match_event_add(match_id):
    conn = None
    extra_message = ""
    try:
        conn = get_db()
        with conn.cursor() as cur:
            match = _match_or_404(cur, match_id)
            if match["status"] == "scheduled":
                flash("El partido aún no ha comenzado.", "error")
                return redirect(url_for("match_detail", match_id=match_id))
            if match["status"] == "awarded" and match["award_reason"] == "no_show":
                flash("En una incomparecencia no se registran eventos.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            home_id = int(match["home_team_id"])
            away_id = int(match["away_team_id"])
            team_id, error = _parse_int(request.form.get("team_id", ""), "El equipo")
            if error or team_id not in (home_id, away_id):
                flash("Equipo no válido para este partido.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            event_type = request.form.get("type", "").strip()
            if event_type not in ("goal", "yellow_card", "red_card"):
                flash("Tipo de evento no válido.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            player_id, error = _parse_int(request.form.get("player_id", ""), "El jugador")
            if error:
                flash(error, "error")
                return redirect(url_for("match_detail", match_id=match_id))
            cur.execute(
                """
                SELECT 1 FROM match_lineups
                WHERE match_id = %s AND team_id = %s AND player_id = %s
                """,
                (match_id, team_id, player_id),
            )
            if not cur.fetchone():
                flash("El jugador debe estar en la alineación de ese equipo.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            minute, error = _parse_int(request.form.get("minute", ""), "El minuto")
            if error or not (1 <= minute <= 130):
                flash("El minuto debe ser un número entre 1 y 130.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            assist_id = None
            if event_type == "goal":
                assist_raw = request.form.get("assist_player_id", "").strip()
                if assist_raw:
                    assist_id, error = _parse_int(assist_raw, "El asistente")
                    if error:
                        flash(error, "error")
                        return redirect(url_for("match_detail", match_id=match_id))
                    if assist_id == player_id:
                        flash("El asistente no puede ser el mismo que el goleador.", "error")
                        return redirect(url_for("match_detail", match_id=match_id))
                    cur.execute(
                        """
                        SELECT 1 FROM match_lineups
                        WHERE match_id = %s AND team_id = %s AND player_id = %s
                        """,
                        (match_id, team_id, assist_id),
                    )
                    if not cur.fetchone():
                        flash("El asistente debe estar en la alineación de ese equipo.", "error")
                        return redirect(url_for("match_detail", match_id=match_id))

            if event_type in ("yellow_card", "red_card"):
                cur.execute(
                    """
                    SELECT type, COALESCE(red_reason, 'direct') AS red_reason
                    FROM match_events
                    WHERE match_id = %s AND player_id = %s
                      AND type IN ('yellow_card', 'red_card')
                    """,
                    (match_id, player_id),
                )
                card_rows = cur.fetchall()
                yellows = sum(1 for row in card_rows if row["type"] == "yellow_card")
                already_red = any(
                    row["type"] == "red_card" and row["red_reason"] != "second_yellow"
                    for row in card_rows
                )
                if already_red or yellows >= 2:
                    flash("El jugador ya está expulsado en este partido.", "error")
                    return redirect(url_for("match_detail", match_id=match_id))

            red_reason = "direct" if event_type == "red_card" else None
            cur.execute(
                """
                INSERT INTO match_events
                    (match_id, team_id, player_id, assist_player_id, type, red_reason, minute)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (match_id, team_id, player_id, assist_id, event_type, red_reason, minute),
            )

            current_status = match["status"]
            if current_status == "live":
                state = _reevaluate_under_min(conn, match_id)
                if state and state["status"] == "awarded":
                    extra_message = " El partido quedó adjudicado 3-0 por bajar de 7 jugadores."
            elif current_status == "finished":
                _refresh_score(conn, match_id)
                _recalculate_elo(conn, match["league_id"])
            conn.commit()
    finally:
        if conn:
            conn.close()

    flash("Evento registrado." + extra_message, "success")
    return redirect(url_for("match_detail", match_id=match_id))


@app.post("/partidos/<int:match_id>/eventos/<int:event_id>/eliminar")
@admin_required
def match_event_delete(match_id, event_id):
    conn = None
    extra_message = ""
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT me.*, m.league_id, m.status, m.award_reason
                FROM match_events me
                JOIN matches m ON m.id = me.match_id
                WHERE me.id = %s AND me.match_id = %s
                """,
                (event_id, match_id),
            )
            event = cur.fetchone()
            if not event:
                abort(404)
            current_status = event["status"]
            if current_status == "scheduled" or (
                current_status == "awarded" and event["award_reason"] == "no_show"
            ):
                flash("No se puede eliminar un evento de este partido.", "error")
                return redirect(url_for("match_detail", match_id=match_id))

            cur.execute("DELETE FROM match_events WHERE id = %s", (event_id,))

            if current_status == "live":
                _reevaluate_under_min(conn, match_id)
            elif current_status == "awarded" and event["award_reason"] == "under_min":
                state = _reevaluate_under_min(conn, match_id)
                if state and state["status"] == "live":
                    extra_message = " El partido vuelve a estar en juego porque ya hay 7 jugadores."
            elif current_status == "finished":
                _refresh_score(conn, match_id)
                _recalculate_elo(conn, event["league_id"])
            conn.commit()
    finally:
        if conn:
            conn.close()

    flash("Evento eliminado." + extra_message, "success")
    return redirect(url_for("match_detail", match_id=match_id))


if __name__ == "__main__":
    app.run(debug=True)
