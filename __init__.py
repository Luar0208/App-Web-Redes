import os
from functools import wraps

import pymysql
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db, init_db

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


@app.get("/")
def index():
    if "user_id" in session:
        return redirect(url_for("leagues"))
    return render_template("index.html")


@app.get("/ligas")
def leagues():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT l.id, l.name, l.created_at,
                       COUNT(t.id) AS team_count
                FROM leagues l
                LEFT JOIN teams t ON t.league_id = l.id
                GROUP BY l.id, l.name, l.created_at
                ORDER BY l.created_at DESC, l.id DESC
                """
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return render_template("leagues.html", leagues=rows)


@app.route("/ligas/nueva", methods=["GET", "POST"])
@login_required
def league_new():
    if request.method == "POST":
        name = request.form.get("name", "").strip()

        if not name:
            flash("El nombre de la liga es obligatorio.", "error")
            return redirect(url_for("league_new"))
        if len(name) > 100:
            flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
            return redirect(url_for("league_new"))

        conn = None
        try:
            conn = get_db()
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO leagues (name, created_by) VALUES (%s, %s)",
                    (name, session["user_id"]),
                )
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
        return redirect(url_for("leagues"))

    return render_template("league_form.html")


@app.get("/ligas/<int:league_id>")
def league_detail(league_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM leagues WHERE id = %s", (league_id,))
            league = cur.fetchone()
            if not league:
                abort(404)

            cur.execute(
                """
                SELECT t.id, t.name, t.user_id, u.username
                FROM teams t
                JOIN users u ON u.id = t.user_id
                WHERE t.league_id = %s
                ORDER BY t.name
                """,
                (league_id,),
            )
            teams = cur.fetchall()
    finally:
        conn.close()

    user_id = session.get("user_id")
    my_team = next((team for team in teams if team["user_id"] == user_id), None)
    return render_template(
        "league_detail.html", league=league, teams=teams, my_team=my_team
    )


@app.route("/ligas/<int:league_id>/equipo/nuevo", methods=["GET", "POST"])
@login_required
def team_new(league_id):
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM leagues WHERE id = %s", (league_id,))
            league = cur.fetchone()
        if not league:
            abort(404)

        if request.method == "POST":
            name = request.form.get("name", "").strip()

            if not name:
                flash("El nombre del equipo es obligatorio.", "error")
                return redirect(url_for("team_new", league_id=league_id))
            if len(name) > 100:
                flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
                return redirect(url_for("team_new", league_id=league_id))

            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO teams (league_id, user_id, name) VALUES (%s, %s, %s)",
                        (league_id, session["user_id"], name),
                    )
                    team_id = cur.lastrowid
                conn.commit()
            except pymysql.err.IntegrityError:
                conn.rollback()
                flash(
                    "Ya tienes un equipo en esta liga o ese nombre está en uso.",
                    "error",
                )
                return redirect(url_for("team_new", league_id=league_id))

            flash(f"Equipo '{name}' creado correctamente.", "success")
            return redirect(url_for("team_detail", team_id=team_id))

        return render_template("team_form.html", league=league)
    finally:
        if conn:
            conn.close()


@app.get("/equipos/<int:team_id>")
def team_detail(team_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.id, t.name, t.user_id, t.created_at,
                       l.id AS league_id, l.name AS league_name,
                       u.username
                FROM teams t
                JOIN leagues l ON l.id = t.league_id
                JOIN users u ON u.id = t.user_id
                WHERE t.id = %s
                """,
                (team_id,),
            )
            team = cur.fetchone()
            if not team:
                abort(404)

            cur.execute(
                "SELECT id, name, number FROM players WHERE team_id = %s ORDER BY number",
                (team_id,),
            )
            players = cur.fetchall()
    finally:
        conn.close()

    is_owner = session.get("user_id") == team["user_id"]
    return render_template(
        "team_detail.html", team=team, players=players, is_owner=is_owner
    )


@app.post("/equipos/<int:team_id>/jugadores")
@login_required
def player_add(team_id):
    name = request.form.get("name", "").strip()
    number_raw = request.form.get("number", "").strip()

    if not name or not number_raw:
        flash("El nombre y el dorsal son obligatorios.", "error")
        return redirect(url_for("team_detail", team_id=team_id))
    if len(name) > 100:
        flash("El nombre es demasiado largo (máximo 100 caracteres).", "error")
        return redirect(url_for("team_detail", team_id=team_id))
    if not number_raw.isdigit() or not (1 <= int(number_raw) <= 99):
        flash("El dorsal debe ser un número entre 1 y 99.", "error")
        return redirect(url_for("team_detail", team_id=team_id))

    number = int(number_raw)

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id FROM teams WHERE id = %s", (team_id,))
            team = cur.fetchone()
            if not team:
                abort(404)
            if team["user_id"] != session.get("user_id"):
                flash("No puedes modificar este equipo.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

            try:
                cur.execute(
                    "INSERT INTO players (team_id, name, number) VALUES (%s, %s, %s)",
                    (team_id, name, number),
                )
                conn.commit()
            except pymysql.err.IntegrityError:
                conn.rollback()
                flash("Ese dorsal ya está en uso en este equipo.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

        flash(f"Jugador '{name}' añadido correctamente.", "success")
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
            cur.execute("SELECT id, user_id FROM teams WHERE id = %s", (team_id,))
            team = cur.fetchone()
            if not team:
                abort(404)
            if team["user_id"] != session.get("user_id"):
                flash("No puedes modificar este equipo.", "error")
                return redirect(url_for("team_detail", team_id=team_id))

            cur.execute(
                "DELETE FROM players WHERE id = %s AND team_id = %s",
                (player_id, team_id),
            )
            deleted = cur.rowcount
            conn.commit()

        if deleted:
            flash("Jugador eliminado.", "success")
        else:
            flash("Jugador no encontrado.", "error")
    finally:
        if conn:
            conn.close()

    return redirect(url_for("team_detail", team_id=team_id))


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
                "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                (username, generate_password_hash(password)),
            )
        conn.commit()
    except pymysql.err.IntegrityError:
        if conn:
            conn.rollback()
        flash("Ese nombre de usuario ya existe.", "error")
        return redirect(url_for("index"))
    except Exception as exc:
        if conn:
            conn.rollback()
        flash(f"Error al guardar en la base de datos: {exc}", "error")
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
                    "SELECT id, username, password_hash FROM users WHERE username = %s",
                    (username,),
                )
                user = cur.fetchone()
        except Exception as exc:
            flash(f"Error de base de datos: {exc}", "error")
            return redirect(url_for("login"))
        finally:
            if conn:
                conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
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
                SELECT t.id, t.name,
                       l.id AS league_id, l.name AS league_name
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


if __name__ == "__main__":
    app.run(debug=True)
