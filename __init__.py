import os

import pymysql
from flask import Flask, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from db import get_db, init_db

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-cambiar")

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
