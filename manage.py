import os
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path

import click
from werkzeug.security import generate_password_hash

from __init__ import app
from db import _sqlite_path, get_db, init_db


def _db_env():
    from db import _env

    return {
        "DB_HOST": _env("DB_HOST"),
        "DB_PORT": os.environ.get("DB_PORT", "3306"),
        "DB_USER": _env("DB_USER"),
        "DB_PASSWORD": _env("DB_PASSWORD"),
        "DB_NAME": _env("DB_NAME"),
    }


@app.cli.command("init-db")
def init_db_command():
    """Crea o migra el esquema de forma idempotente."""
    if not init_db():
        raise click.ClickException("No se pudo revisar el esquema; revisa la conexión y los logs.")
    click.echo("Esquema revisado.")


@app.cli.command("create-admin")
@click.option("--username", prompt=True, help="Usuario administrador.")
@click.option(
    "--password",
    prompt=True,
    hide_input=True,
    confirmation_prompt=True,
    help="Contraseña del administrador.",
)
def create_admin(username, password):
    """Crea el primer admin o promociona/actualiza uno existente."""
    username = username.strip()
    if not username:
        raise click.ClickException("El usuario es obligatorio.")
    if len(username) > 50:
        raise click.ClickException("El usuario admite como máximo 50 caracteres.")
    if len(password) < 8:
        raise click.ClickException("La contraseña de admin debe tener al menos 8 caracteres.")

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            user = cur.fetchone()
            password_hash = generate_password_hash(password)
            if user:
                cur.execute(
                    "UPDATE users SET password_hash = %s, role = 'admin' WHERE id = %s",
                    (password_hash, user["id"]),
                )
                action = "actualizado como admin"
            else:
                cur.execute(
                    "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, 'admin')",
                    (username, password_hash),
                )
                action = "creado como admin"
        conn.commit()
    except Exception as exc:
        if conn:
            conn.rollback()
        raise click.ClickException(f"No se pudo crear el admin: {exc}")
    finally:
        if conn:
            conn.close()

    click.echo(f"Usuario '{username}' {action}.")


@app.cli.command("backup-db")
@click.option("--output-dir", default="backups", show_default=True)
def backup_db(output_dir):
    """Copia de seguridad previa a una migración (requiere mysqldump)."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    filename = target / f"app-web-redes-{datetime.now():%Y%m%d-%H%M%S}.sql"

    if os.environ.get("DB_ENGINE", "mysql").strip().lower() == "sqlite":
        sqlite_filename = filename.with_suffix(".sqlite3")
        source = sqlite3.connect(str(_sqlite_path()))
        destination = sqlite3.connect(str(sqlite_filename))
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        click.echo(f"Copia creada en {sqlite_filename}.")
        return

    env_data = _db_env()
    env = os.environ.copy()
    env["MYSQL_PWD"] = env_data["DB_PASSWORD"]
    cmd = [
        "mysqldump",
        "-h",
        env_data["DB_HOST"],
        "-P",
        env_data["DB_PORT"],
        "-u",
        env_data["DB_USER"],
        "--single-transaction",
        "--routines",
        "--triggers",
        env_data["DB_NAME"],
    ]
    try:
        with filename.open("wb") as handle:
            subprocess.run(cmd, stdout=handle, env=env, check=True)
    except FileNotFoundError as exc:
        raise click.ClickException(
            "No se encontró mysqldump. Instala el cliente de MySQL o haz la copia desde el panel."
        ) from exc
    except subprocess.CalledProcessError as exc:
        raise click.ClickException(f"mysqldump falló con código {exc.returncode}.") from exc
    click.echo(f"Copia creada en {filename}.")
