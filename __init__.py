import os

import pymysql
from flask import Flask, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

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
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)
