import os
from functools import wraps

import pymysql
from flask import Flask, flash, redirect, render_template, request, session, url_for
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
    return render_template("panel.html", username=session.get("username"))


if __name__ == "__main__":
    app.run(debug=True)
