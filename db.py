import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import pymysql
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))


def _db_engine():
    return os.environ.get("DB_ENGINE", "mysql").strip().lower()


class SQLiteCursor:
    """Cursor adapter for the small subset of PyMySQL used by the app."""

    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self._cursor.close()
        return False

    def execute(self, query, args=None):
        query = re.sub(r"\s+FOR\s+UPDATE\s*$", "", query, flags=re.IGNORECASE)
        query = query.replace("%s", "?")
        self._cursor.execute(query, args or ())
        return self

    def executemany(self, query, args):
        query = query.replace("%s", "?")
        self._cursor.executemany(query, args)
        return self

    def fetchone(self):
        row = self._cursor.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(row) for row in self._cursor.fetchall()]

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def lastrowid(self):
        return self._cursor.lastrowid


class SQLiteConnection:
    def __init__(self, connection):
        self._connection = connection

    def cursor(self):
        return SQLiteCursor(self._connection.cursor())

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()


def _sqlite_path():
    value = os.environ.get("SQLITE_PATH", "instance/app.sqlite3")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _env(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"Falta la variable de entorno {name}. "
            "Defínela en .env o en las variables de entorno del hosting."
        )
    return value


def get_db():
    if _db_engine() == "sqlite":
        conn = sqlite3.connect(str(_sqlite_path()), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.create_function(
            "NOW",
            0,
            lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        return SQLiteConnection(conn)
    if _db_engine() != "mysql":
        raise RuntimeError("DB_ENGINE debe ser 'mysql' o 'sqlite'.")
    return pymysql.connect(
        host=_env("DB_HOST"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=_env("DB_USER"),
        password=_env("DB_PASSWORD"),
        database=_env("DB_NAME"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )


def _init_sqlite_db():
    statements = [
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS leagues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_by INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            team_target INTEGER,
            started_at TEXT,
            finished_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS teams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            league_id INTEGER NOT NULL,
            user_id INTEGER,
            name TEXT NOT NULL,
            elo REAL NOT NULL DEFAULT 1500.00,
            initial_elo REAL NOT NULL DEFAULT 1500.00,
            enrolled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (league_id, name),
            UNIQUE (league_id, user_id),
            FOREIGN KEY (league_id) REFERENCES leagues(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS players (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            team_id INTEGER,
            name TEXT NOT NULL,
            number INTEGER NOT NULL,
            elo REAL NOT NULL DEFAULT 1500.00,
            initial_elo REAL NOT NULL DEFAULT 1500.00,
            is_goalkeeper INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            left_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (team_id, number),
            FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            league_id INTEGER NOT NULL,
            round_number INTEGER NOT NULL,
            match_order INTEGER NOT NULL DEFAULT 0,
            home_team_id INTEGER NOT NULL,
            away_team_id INTEGER NOT NULL,
            home_goals INTEGER,
            away_goals INTEGER,
            status TEXT NOT NULL DEFAULT 'scheduled',
            award_reason TEXT,
            started_at TEXT,
            played_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (league_id, round_number, home_team_id, away_team_id),
            FOREIGN KEY (league_id) REFERENCES leagues(id) ON DELETE CASCADE,
            FOREIGN KEY (home_team_id) REFERENCES teams(id) ON DELETE RESTRICT,
            FOREIGN KEY (away_team_id) REFERENCES teams(id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS match_lineups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id INTEGER NOT NULL,
            team_id INTEGER NOT NULL,
            player_id INTEGER NOT NULL,
            is_goalkeeper INTEGER NOT NULL DEFAULT 0,
            is_captain INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (match_id, player_id),
            FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
            FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE RESTRICT,
            FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS match_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id INTEGER NOT NULL,
            team_id INTEGER NOT NULL,
            player_id INTEGER NOT NULL,
            assist_player_id INTEGER,
            type TEXT NOT NULL,
            red_reason TEXT,
            minute INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
            FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE RESTRICT,
            FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE RESTRICT,
            FOREIGN KEY (assist_player_id) REFERENCES players(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS season_archives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_league_id INTEGER,
            league_name TEXT NOT NULL,
            champion_name TEXT,
            team_count INTEGER NOT NULL DEFAULT 0,
            archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            snapshot TEXT NOT NULL,
            FOREIGN KEY (source_league_id) REFERENCES leagues(id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_team_league_enrolled ON teams (league_id, enrolled)",
        "CREATE INDEX IF NOT EXISTS idx_player_team_active ON players (team_id, active)",
        "CREATE INDEX IF NOT EXISTS idx_match_league_round ON matches (league_id, round_number, match_order)",
        "CREATE INDEX IF NOT EXISTS idx_lineup_match_team ON match_lineups (match_id, team_id)",
        "CREATE INDEX IF NOT EXISTS idx_event_match ON match_events (match_id, id)",
        "CREATE INDEX IF NOT EXISTS idx_event_player ON match_events (player_id, type)",
        "CREATE INDEX IF NOT EXISTS idx_archive_source_league ON season_archives (source_league_id)",
        "CREATE INDEX IF NOT EXISTS idx_archive_date ON season_archives (archived_at)",
    ]
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            for statement in statements:
                cur.execute(statement)
        conn.commit()
        return True
    except Exception as exc:
        if conn:
            conn.rollback()
        print(f"[db] No se pudo inicializar SQLite: {exc}", flush=True)
        return False
    finally:
        if conn:
            conn.close()


def _column_exists(cur, table, column):
    cur.execute(
        """
        SELECT 1
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND COLUMN_NAME = %s
        """,
        (table, column),
    )
    return cur.fetchone() is not None


def _ensure_column(cur, table, column, definition):
    if not _column_exists(cur, table, column):
        cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{column}` {definition}")
        return True
    return False


def _fk_delete_rule(cur, table, name):
    cur.execute(
        """
        SELECT DELETE_RULE AS delete_rule
        FROM information_schema.REFERENTIAL_CONSTRAINTS
        WHERE CONSTRAINT_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND CONSTRAINT_NAME = %s
        """,
        (table, name),
    )
    row = cur.fetchone()
    return row["delete_rule"] if row else None


def _ensure_fk(cur, table, name, sql, delete_rule):
    current = _fk_delete_rule(cur, table, name)
    if current == delete_rule:
        return
    if current is not None:
        cur.execute(f"ALTER TABLE `{table}` DROP FOREIGN KEY `{name}`")
    cur.execute(f"ALTER TABLE `{table}` ADD CONSTRAINT `{name}` {sql}")


def init_db():
    if _db_engine() == "sqlite":
        return _init_sqlite_db()

    statements = [
        """
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(50) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL,
            role ENUM('user', 'admin') NOT NULL DEFAULT 'user',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS leagues (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            created_by INT NOT NULL,
            status ENUM('draft', 'active', 'finished') NOT NULL DEFAULT 'draft',
            team_target SMALLINT UNSIGNED NULL,
            started_at DATETIME NULL,
            finished_at DATETIME NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_league_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS teams (
            id INT AUTO_INCREMENT PRIMARY KEY,
            league_id INT NOT NULL,
            user_id INT NULL,
            name VARCHAR(100) NOT NULL,
            elo DECIMAL(8, 2) NOT NULL DEFAULT 1500.00,
            initial_elo DECIMAL(8, 2) NOT NULL DEFAULT 1500.00,
            enrolled TINYINT(1) NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_team_league_name (league_id, name),
            UNIQUE KEY uq_team_league_user (league_id, user_id),
            KEY idx_team_league_enrolled (league_id, enrolled),
            CONSTRAINT fk_team_league FOREIGN KEY (league_id) REFERENCES leagues(id) ON DELETE CASCADE,
            CONSTRAINT fk_team_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS players (
            id INT AUTO_INCREMENT PRIMARY KEY,
            team_id INT NULL,
            name VARCHAR(100) NOT NULL,
            number TINYINT NOT NULL,
            elo DECIMAL(8, 2) NOT NULL DEFAULT 1500.00,
            initial_elo DECIMAL(8, 2) NOT NULL DEFAULT 1500.00,
            is_goalkeeper TINYINT(1) NOT NULL DEFAULT 0,
            active TINYINT(1) NOT NULL DEFAULT 1,
            left_at DATETIME NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_player_team_number (team_id, number),
            KEY idx_player_team_active (team_id, active),
            CONSTRAINT fk_player_team FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS matches (
            id INT AUTO_INCREMENT PRIMARY KEY,
            league_id INT NOT NULL,
            round_number SMALLINT NOT NULL,
            match_order SMALLINT NOT NULL DEFAULT 0,
            home_team_id INT NOT NULL,
            away_team_id INT NOT NULL,
            home_goals TINYINT UNSIGNED NULL,
            away_goals TINYINT UNSIGNED NULL,
            status ENUM('scheduled', 'live', 'finished', 'awarded') NOT NULL DEFAULT 'scheduled',
            award_reason ENUM('no_show', 'under_min') NULL,
            started_at DATETIME NULL,
            played_at DATETIME NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_match_round_teams (league_id, round_number, home_team_id, away_team_id),
            KEY idx_match_league_round (league_id, round_number, match_order),
            CONSTRAINT fk_match_league FOREIGN KEY (league_id) REFERENCES leagues(id) ON DELETE CASCADE,
            CONSTRAINT fk_match_home FOREIGN KEY (home_team_id) REFERENCES teams(id) ON DELETE RESTRICT,
            CONSTRAINT fk_match_away FOREIGN KEY (away_team_id) REFERENCES teams(id) ON DELETE RESTRICT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS match_lineups (
            id INT AUTO_INCREMENT PRIMARY KEY,
            match_id INT NOT NULL,
            team_id INT NOT NULL,
            player_id INT NOT NULL,
            is_goalkeeper TINYINT(1) NOT NULL DEFAULT 0,
            is_captain TINYINT(1) NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_lineup_match_player (match_id, player_id),
            KEY idx_lineup_match_team (match_id, team_id),
            CONSTRAINT fk_lineup_match FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
            CONSTRAINT fk_lineup_team FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE RESTRICT,
            CONSTRAINT fk_lineup_player FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE RESTRICT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS match_events (
            id INT AUTO_INCREMENT PRIMARY KEY,
            match_id INT NOT NULL,
            team_id INT NOT NULL,
            player_id INT NOT NULL,
            assist_player_id INT NULL,
            type ENUM('goal', 'yellow_card', 'red_card') NOT NULL,
            red_reason ENUM('direct', 'second_yellow') NULL DEFAULT NULL,
            minute SMALLINT UNSIGNED NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            KEY idx_event_match (match_id, id),
            KEY idx_event_player (player_id, type),
            CONSTRAINT fk_event_match FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
            CONSTRAINT fk_event_team FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE RESTRICT,
            CONSTRAINT fk_event_player FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE RESTRICT,
            CONSTRAINT fk_event_assist FOREIGN KEY (assist_player_id) REFERENCES players(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS season_archives (
            id INT AUTO_INCREMENT PRIMARY KEY,
            source_league_id INT NULL,
            league_name VARCHAR(100) NOT NULL,
            champion_name VARCHAR(100) NULL,
            team_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
            archived_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            snapshot LONGTEXT NOT NULL,
            KEY idx_archive_source_league (source_league_id),
            KEY idx_archive_date (archived_at),
            CONSTRAINT fk_archive_league FOREIGN KEY (source_league_id) REFERENCES leagues(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
    ]

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            for statement in statements:
                cur.execute(statement)

            _ensure_column(cur, "users", "role", "ENUM('user', 'admin') NOT NULL DEFAULT 'user'")
            _ensure_column(cur, "leagues", "status", "ENUM('draft', 'active', 'finished') NOT NULL DEFAULT 'draft'")
            _ensure_column(cur, "leagues", "team_target", "SMALLINT UNSIGNED NULL")
            _ensure_column(cur, "leagues", "started_at", "DATETIME NULL")
            _ensure_column(cur, "leagues", "finished_at", "DATETIME NULL")
            _ensure_column(cur, "teams", "elo", "DECIMAL(8, 2) NOT NULL DEFAULT 1500.00")
            if _ensure_column(
                cur,
                "teams",
                "initial_elo",
                "DECIMAL(8, 2) NOT NULL DEFAULT 1500.00",
            ):
                cur.execute("UPDATE teams SET initial_elo = elo")
            _ensure_column(cur, "teams", "enrolled", "TINYINT(1) NOT NULL DEFAULT 1")
            _ensure_column(cur, "players", "elo", "DECIMAL(8, 2) NOT NULL DEFAULT 1500.00")
            if _ensure_column(
                cur,
                "players",
                "initial_elo",
                "DECIMAL(8, 2) NOT NULL DEFAULT 1500.00",
            ):
                cur.execute("UPDATE players SET initial_elo = elo")
            _ensure_column(cur, "players", "is_goalkeeper", "TINYINT(1) NOT NULL DEFAULT 0")
            _ensure_column(cur, "players", "active", "TINYINT(1) NOT NULL DEFAULT 1")
            _ensure_column(cur, "players", "left_at", "DATETIME NULL")

            cur.execute(
                """
                SELECT IS_NULLABLE AS is_nullable
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'players'
                  AND COLUMN_NAME = 'team_id'
                """
            )
            row = cur.fetchone()
            if row and row["is_nullable"] == "NO":
                if _fk_delete_rule(cur, "players", "fk_player_team") is not None:
                    cur.execute("ALTER TABLE players DROP FOREIGN KEY fk_player_team")
                cur.execute("ALTER TABLE players MODIFY COLUMN team_id INT NULL")

            cur.execute(
                """
                SELECT IS_NULLABLE AS is_nullable
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'teams'
                  AND COLUMN_NAME = 'user_id'
                """
            )
            row = cur.fetchone()
            if row and row["is_nullable"] == "NO":
                if _fk_delete_rule(cur, "teams", "fk_team_user") is not None:
                    cur.execute("ALTER TABLE teams DROP FOREIGN KEY fk_team_user")
                cur.execute("ALTER TABLE teams MODIFY COLUMN user_id INT NULL")

            _ensure_fk(
                cur,
                "leagues",
                "fk_league_user",
                "FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE",
                "CASCADE",
            )
            _ensure_fk(
                cur,
                "teams",
                "fk_team_user",
                "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL",
                "SET NULL",
            )
            _ensure_fk(
                cur,
                "players",
                "fk_player_team",
                "FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE SET NULL",
                "SET NULL",
            )
        conn.commit()
        return True
    except Exception as exc:
        if conn:
            conn.rollback()
        print(f"[db] No se pudo inicializar la base de datos: {exc}", flush=True)
        return False
    finally:
        if conn:
            conn.close()
