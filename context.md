# Contexto del proyecto — App-Web-Redes

Documento de continuidad: estado actual, decisiones y despliegue. Para instrucciones
de uso/instalación ver `README.md`; para el historial ver `CHANGELOG.md`.

> No incluir secretos (contraseñas, `SECRET_KEY`, credenciales de BD) en este archivo.

## Resumen

Aplicación web educativa hecha con **Flask** para **crear ligas de fútbol**. Un
usuario se registra e inicia sesión, puede crear una liga, crear un equipo para
participar en ella y, como capitán, añadir o quitar jugadores de su equipo. Los
datos se guardan en **MySQL de Alwaysdata**. La app se sirve bajo el prefijo de URL
`/raul` mediante un middleware WSGI propio.

## Stack

- **Lenguaje:** Python 3
- **Framework:** Flask >= 3.0
- **Base de datos:** MySQL (MariaDB) vía PyMySQL >= 1.1
- **Configuración:** python-dotenv >= 1.0
- **Sesiones:** sesiones firmadas de Flask (`SECRET_KEY`)
- **Hashing de contraseñas:** `werkzeug.security` (scrypt/pbkdf2)

## Estructura del repositorio

```
App-Web-Redes/
├── __init__.py          # Flask, rutas, PrefixMiddleware, login_required
├── db.py                # Conexión MySQL (get_db) e init_db (esquema)
├── requirements.txt
├── .env.example
├── templates/
│   ├── base.html
│   ├── index.html        # Registro
│   ├── login.html
│   ├── panel.html        # Mis equipos
│   ├── leagues.html      # Listado de ligas
│   ├── league_form.html  # Crear liga
│   ├── league_detail.html# Detalle de liga y sus equipos
│   ├── team_form.html    # Crear equipo
│   └── team_detail.html  # Equipo y gestión de jugadores
└── static/
    └── style.css
```

## Modelo de datos (MySQL)

- `users(id, username UNIQUE, password_hash, created_at)`
- `leagues(id, name, created_by → users.id, created_at)`
- `teams(id, league_id → leagues.id, user_id → users.id, name, created_at)`
  - `UNIQUE(league_id, name)` → nombre de equipo único por liga.
  - `UNIQUE(league_id, user_id)` → un equipo por usuario y liga.
- `players(id, team_id → teams.id, name, number, created_at)`
  - `number` obligatorio, entre 1 y 99.
  - `UNIQUE(team_id, number)` → dorsal único dentro del equipo.
  - Borrado en cascada: liga → equipos → jugadores.

Las tablas se crean con `CREATE TABLE IF NOT EXISTS` en `init_db()` al arrancar.

## Rutas

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Sin sesión: registro · Con sesión: redirige a `/ligas` |
| POST | `/registro` | Alta de usuario |
| GET/POST | `/login` | Inicio de sesión |
| GET | `/logout` | Cierre de sesión |
| GET | `/ligas` | Listado de ligas con nº de equipos |
| GET/POST | `/ligas/nueva` | Crear liga (login requerido) |
| GET | `/ligas/<id>` | Detalle de la liga y sus equipos |
| GET/POST | `/ligas/<id>/equipo/nuevo` | Crear equipo en la liga (login requerido) |
| GET | `/equipos/<id>` | Detalle del equipo y sus jugadores |
| POST | `/equipos/<id>/jugadores` | Añadir jugador (solo capitán) |
| POST | `/equipos/<id>/jugadores/<pid>/eliminar` | Quitar jugador (solo capitán) |
| GET | `/panel` | "Mis equipos" del usuario |

Con el prefijo activo, todas cuelgan de `/raul` (p. ej. `/raul/ligas`).

## Variables de entorno

| Variable | Uso |
|----------|-----|
| `DB_HOST` | Host MySQL |
| `DB_PORT` | Puerto MySQL (por defecto 3306) |
| `DB_USER` | Usuario MySQL |
| `DB_PASSWORD` | Contraseña MySQL (**secreto**) |
| `DB_NAME` | Nombre de la base de datos |
| `SECRET_KEY` | Firma de sesiones/flash (**secreto**) |
| `URL_PREFIX` | Prefijo de URL (actualmente `/raul`) |

En producción estos valores se definen en el **panel de Alwaysdata** (Environment
variables), no en un `.env` versionado. `.env` está en `.gitignore`.

## Despliegue en Alwaysdata

- **Cuenta:** `practicaredes2026`
- **Host SSH:** `ssh-practicaredes2026.alwaysdata.net`
- **Tipo de sitio:** Python WSGI (uWSGI)
- **Application path:** `/home/practicaredes2026/raul:app` (formato `módulo:callable`)
- **Working directory:** `/home/practicaredes2026/raul`
- **Virtualenv directory:** `/home/practicaredes2026/raul/env`
- **Directorio del proyecto:** `/home/practicaredes2026/raul`
- **Logs de uWSGI:** `/home/practicaredes2026/admin/logs/uwsgi/[id].log`
- **Logs del sitio:** `/home/practicaredes2026/admin/logs/sites/`

> Pendiente de confirmar: nombre real de la base de datos (Alwaysdata antepone el
> prefijo de la cuenta) y host MySQL definitivo en el panel de bases de datos.

## Decisiones tomadas

- **2026-12-10 — Entorno virtual:** se usa `env` (el que ejecuta Alwaysdata).
  Se eliminó `venv` del servidor por estar sin uso. No se versiona ningún entorno.
- **Prefijo de URL:** la app se sirve bajo `/raul` mediante `PrefixMiddleware`.
- **Entrada WSGI:** no se usa `wsgi.py`; el panel apunta directamente al callable
  `app` con el formato `raul:app`.
- **Seguridad:** el alcance se limita a **autenticación** (login con sesión) y
  **autorización** (solo el capitán modifica su equipo). No se añaden CSRF, flags
  de cookies ni otras capas.
- **Jugadores:** nombre y dorsal obligatorios; dorsal único por equipo (1–99); sin
  campo de posición.

## Historial de cambios

Resumen; el detalle está en `CHANGELOG.md`.

- **2026-12-11:** ligas, equipos y jugadores; `/panel` = mis equipos; seguridad
  reducida a autenticación y autorización.
- **2026-12-10:** documentación (`context.md`, `README.md`, `CHANGELOG.md`);
  eliminación de `venv` en el servidor.
- **2026-12-07:** login, logout y panel protegido con sesiones.
- **2026-12-06:** soporte de prefijo `/raul`; registro de usuarios y base de datos.
- **2026-12-06:** commit inicial.

## Pendientes / roadmap

1. Editar y eliminar ligas/equipos (con permisos de dueño).
2. Partidos, calendario y clasificación.
3. Desplegar desde la rama `main` (hoy se trabaja en `develop`).

## Seguridad

- **Autenticación:** registro + login con sesión (`login_required`).
- **Autorización:** solo el capitán (`team.user_id == session["user_id"]`) añade o
  quita jugadores; se comprueba en el servidor antes de cada cambio.
- No commitear `.env` ni credenciales.
