# Contexto del proyecto — App-Web-Redes

Documento de continuidad: estado actual, arquitectura, decisiones y despliegue.
Para instrucciones de uso/instalación ver `README.md`; para el historial detallado
ver `CHANGELOG.md`.

> **No incluir secretos** (contraseñas, `SECRET_KEY`, credenciales de BD, tokens de
> API) en este archivo. Los secretos viven en el panel de Alwaysdata o en
> `~/.deploy.env` del servidor, nunca en el repositorio.

---

## Resumen

Aplicación web educativa hecha con **Flask** para **crear ligas de fútbol**. Un
usuario se registra e inicia sesión, puede crear una liga, crear un equipo para
participar en ella y, como capitán, añadir o quitar jugadores de su equipo. Los
datos se guardan en **MySQL de Alwaysdata**. La app se sirve bajo el prefijo de URL
`/raul` mediante un middleware WSGI propio y se despliega automáticamente al hacer
`git push` a la rama `develop`.

## Stack

- **Lenguaje:** Python 3.14 (el del servidor; local puede variar)
- **Framework:** Flask >= 3.0
- **Base de datos:** MySQL/MariaDB vía PyMySQL >= 1.1
- **Configuración:** python-dotenv >= 1.0
- **Sesiones:** sesiones firmadas de Flask (`SECRET_KEY`)
- **Hashing de contraseñas:** `werkzeug.security` (scrypt/pbkdf2)
- **Servidor de aplicación:** uWSGI (sitio Python WSGI de Alwaysdata)
- **Despliegue:** repositorio *bare* + hook `post-receive` + API de Alwaysdata

## Estructura del repositorio

```
App-Web-Redes/
├── __init__.py          # Flask, rutas, PrefixMiddleware, login_required
├── db.py                # Conexión MySQL (get_db) e init_db (esquema)
├── requirements.txt
├── .env.example
├── context.md            # Este documento
├── CHANGELOG.md          # Historial de cambios
├── README.md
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

## Funcionalidad actual

- Registro e inicio de sesión (sesión firmada con `SECRET_KEY`).
- Listado de ligas con número de equipos.
- Crear ligas (usuario autenticado).
- Ver detalle de una liga y sus equipos.
- Crear **un** equipo por usuario y liga, con nombre único por liga.
- Ver detalle de un equipo y sus jugadores.
- Añadir/quitar jugadores: nombre + dorsal obligatorio, dorsal único por equipo
  (1–99).
- Panel "Mis equipos".
- Cierre de sesión.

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

Las tablas se crean con `CREATE TABLE IF NOT EXISTS` en `init_db()`, que se ejecuta
al importar la app (`__init__.py`). **No hay sistema de migraciones**: los cambios
de esquema deben ser compatibles con `IF NOT EXISTS` o gestionarse a mano.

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

## Detalles de implementación

- **`PrefixMiddleware`** (`__init__.py`): elimina el prefijo `URL_PREFIX` de
  `PATH_INFO` y lo expone en `SCRIPT_NAME`, de modo que las rutas de Flask son
  normales (`/ligas`) pero la app se sirve bajo `/raul`.
- **`app.secret_key`**: `SECRET_KEY` del entorno; si falta usa `dev-secret-cambiar`
  (solo válido en local).
- **`login_required`**: decorador que redirige a `/login` si no hay `user_id` en
  sesión.
- **`get_db()` / `init_db()`** (`db.py`): conexión PyMySQL con `DictCursor`; `init_db()`
  crea las tablas si no existen y no aborta la app si falla (imprime el error).
- **Autorización**: solo el capitán (`team.user_id == session["user_id"]`) añade o
  quita jugadores; se comprueba en el servidor antes de cada cambio.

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

En local se copian desde `.env.example` a un `.env` (ignorado por Git).

En producción, el sitio `1117373` no tiene variables en el panel: la app las carga
desde **`~/raul/.env`** (`chmod 600`, no versionado). `db.py` carga ese fichero con
ruta explícita (`Path(__file__).with_name(".env")`) y **exige** `DB_HOST`,
`DB_USER`, `DB_PASSWORD` y `DB_NAME`; si falta alguna, lanza un error claro en el
log de uWSGI. Como alternativa puede usarse el panel (Web → Sites → Environment
variables).

## Desarrollo local

```bash
git clone https://github.com/Luar0208/App-Web-Redes.git
cd App-Web-Redes
python -m venv env
# Windows (Git Bash):
source env/Scripts/activate
# Linux/macOS:
# source env/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env      # rellenar credenciales
flask --app __init__ run
```

Abrir `http://127.0.0.1:5000/raul/`.

## Git y ramas

- **Repositorio local:** `C:\Users\Raúl\Documents\GitHub\App-Web-Redes` (Windows).
- **`origin`:** `https://github.com/Luar0208/App-Web-Redes.git`
  (rama por defecto en GitHub: `develop`; también existe `main`).
- **`deploy`:** `alwaysdata-deploy:~/raul.git` (repositorio *bare* en el servidor).
- **Rama de trabajo y de despliegue:** `develop`.

```
origin  https://github.com/Luar0208/App-Web-Redes.git (fetch/push)
deploy  alwaysdata-deploy:~/raul.git (fetch/push)
```

Comandos habituales:

```bash
git push origin develop     # subir a GitHub
git push deploy develop     # desplegar en Alwaysdata
```

## Despliegue en Alwaysdata

### Datos del hosting

- **Cuenta:** `practicaredes2026`
- **Host SSH:** `ssh-practicaredes2026.alwaysdata.net`
- **Usuario SSH:** `practicaredes2026`
- **Tipo de sitio:** Python WSGI (uWSGI)
- **Application path:** `/home/practicaredes2026/raul:app` (formato `módulo:callable`)
- **Working directory:** `/home/practicaredes2026/raul`
- **Virtualenv directory:** `/home/practicaredes2026/raul/env`
- **Directorio del proyecto (target):** `/home/practicaredes2026/raul`
- **Site ID:** `1117373`
- **URL pública:** `https://practicaredes2026.alwaysdata.net/raul/`
- **Force HTTPS:** no activado actualmente (`ssl_force = False`)
- **Logs de uWSGI:** `/home/practicaredes2026/admin/logs/uwsgi/[id].log`
- **Logs del sitio:** `/home/practicaredes2026/admin/logs/sites/`
- **Base de datos:** `practicaredes2026_database_appweb` (MariaDB 11.8)
- **Host MySQL:** `mysql-practicaredes2026.alwaysdata.net:3306`
- **Usuario BD:** `practicaredes2026` (permisos FULL sobre la BD)
- **Configuración de la app:** `~/raul/.env` (`chmod 600`, no versionado)

### Arquitectura del despliegue automático

```
LOCAL (Windows)                    SERVIDOR ALWAYSDATA
─────────────                      ───────────────────
git push deploy develop
        │
        │ SSH (clave id_ed25519_alwaysdata)
        ▼
                            ~/raul.git  (repo bare, recibe el push)
                                  │
                                  │ hook post-receive
                                  ▼
                            ~/raul      (checkout --force de develop)
                                  │
                                  ├─ pip install -r requirements.txt
                                  │     (solo si cambia requirements.txt
                                  │      o en el primer push)
                                  │
                                  └─ POST API /site/1117373/restart/
                                        (HTTP 204 = OK)
```

### Componentes en el servidor

- **`~/raul.git`** — repositorio *bare* que recibe los pushes. `HEAD` apunta a
  `refs/heads/develop`.
- **`~/raul`** — directorio de despliegue que sirve la web. Ya **no** contiene
  `.git` (se eliminó el clon antiguo; estaba limpio en `8fc2140`). Conserva `env/`
  (virtualenv) y cualquier fichero no versionado.
- **`~/raul/.env`** — credenciales reales de MySQL y `SECRET_KEY` que usa la app
  (`chmod 600`). Está en `.gitignore`, así que sobrevive a los `checkout --force`.
- **`~/raul.git/hooks/post-receive`** — hook ejecutable (`chmod 700`) que hace el
  checkout, instala dependencias y reinicia el sitio. Registra todo en
  `~/deploy.log`.
- **`~/.deploy.env`** — secretos y configuración del hook (`chmod 600`):

  ```
  TARGET=/home/practicaredes2026/raul
  BRANCH=develop
  ACCOUNT=practicaredes2026
  SITE_ID=1117373
  API_TOKEN=<secreto>        # token de Profile → API (NO versionar)
  ```

- **`~/deploy.log`** — histórico de despliegues.

### Comportamiento del hook

1. Lee `oldrev`, `newrev` y `ref` del push; **solo actúa** si
   `ref == refs/heads/develop` (ignora otras ramas).
2. `git --work-tree=$TARGET --git-dir=$REPO checkout --force develop`.
3. Si es el primer push (`oldrev` todo ceros) **o** cambió `requirements.txt`
   entre `oldrev` y `newrev`, ejecuta:
   `$TARGET/env/bin/python -m pip install --upgrade -r $TARGET/requirements.txt`.
   En caso contrario omite la instalación (despliegue más rápido).
4. Reinicia el sitio con la API de Alwaysdata:
   `POST https://api.alwaysdata.com/v1/site/1117373/restart/` usando autenticación
   básica `API_TOKEN account=practicaredes2026:` (contraseña vacía). Espera `204`.
5. Si algo falla, termina con error y el `git push` muestra el problema.

El checkout **no borra** ficheros no versionados (`env/`, `.env`), pero sí
sobrescribe cualquier fichero versionado editado a mano en el servidor.

### Configuración SSH local

Clave dedicada y alias en `~/.ssh/config`:

```
Host alwaysdata-deploy
    HostName ssh-practicaredes2026.alwaysdata.net
    User practicaredes2026
    IdentityFile ~/.ssh/id_ed25519_alwaysdata
    IdentitiesOnly yes
    ServerAliveInterval 30
```

- Clave privada: `~/.ssh/id_ed25519_alwaysdata`
- Clave pública: añadida en Alwaysdata → *Remote access → SSH/SFTP → SSH keys*.
- El remoto `deploy` usa el alias: `alwaysdata-deploy:~/raul.git`.

### Cómo desplegar

```bash
git checkout develop
git push deploy develop
```

### Verificación

```bash
# Estado del sitio
curl -I https://practicaredes2026.alwaysdata.net/raul/   # esperado 200
# (la raíz "/" devuelve 404: la app vive bajo /raul)

# Log del hook
ssh alwaysdata-deploy 'tail -n 20 ~/deploy.log'

# Log de uWSGI
ssh alwaysdata-deploy 'tail -n 50 ~/admin/logs/uwsgi/1117373.log'
```

Resultado del primer despliegue (2026-12-15): checkout `8fc2140`, dependencias ya
satisfechas, restart HTTP 204 y `/raul/` respondiendo **200**.

### Rollback / cambiar rama

- **Volver a un commit anterior:** desplegar un commit/tag concreto a `develop`
  (requiere force si no es descendiente):
  ```bash
  git push deploy <commit_o_tag>:develop --force
  ```
- **Cambiar la rama de despliegue:** editar `BRANCH=` en `~/.deploy.env` y hacer
  push de esa rama. También ajustar `HEAD` del bare si se desea:
  `git --git-dir=~/raul.git symbolic-ref HEAD refs/heads/<rama>`.

### Alternativas descartadas

- **GitHub Actions + rsync/ssh:** válido, pero se eligió el hook de Alwaysdata
  para no depender de runners ni de secretos en GitHub; el push directo ya
  despliega.
- **Reutilizar el clon como destino (`receive.denyCurrentBranch=updateInstead`):**
  más simple (un solo repo), pero exige árbol limpio y complica la convivencia con
  el clon de GitHub. Se prefirió bare + target separado.

## Logs y diagnóstico

| Qué | Dónde |
|-----|-------|
| Despliegues (hook) | `~/deploy.log` |
| uWSGI | `~/admin/logs/uwsgi/1117373.log` |
| Sitio | `~/admin/logs/sites/` |

Problemas frecuentes:

- **`Permission denied (publickey...)`** → la clave pública no está en el panel o
  el alias `alwaysdata-deploy` no se usa.
- **El push no despliega** → la rama empujada no es `develop` (el hook la ignora).
- **`AVISO: faltan SITE_ID/API_TOKEN/ACCOUNT`** → `~/.deploy.env` incompleto.
- **Restart falla (≠204)** → token caducado/incorrecto o Site ID erróneo.
- **Error al importar la app** → revisar log de uWSGI y variables de entorno del
  panel (BD).
- **`Access denied for user 'raul'... (using password: NO)`** → el sitio usaba los
  valores por defecto antiguos porque faltaba `~/raul/.env`. Ya corregido; si
  reaparece, revisar `~/raul/.env` y reiniciar.

## Decisiones tomadas

- **2026-12-15 — Corrección de acceso a BD:** el sitio no tenía variables de
  entorno y `db.py` caía en valores por defecto de otra cuenta (`mysql-raul`,
  usuario `raul`), provocando `Access denied` al registrar. Solución: `~/raul/.env`
  con las credenciales reales (`mysql-practicaredes2026`, usuario
  `practicaredes2026`, BD `practicaredes2026_database_appweb`), `db.py` exige las
  variables y no usa defaults, y `.env.example` se corrigió. Verificado con un
  registro de prueba (insertado y borrado).
- **2026-12-15 — Despliegue automático:** `git push deploy develop` despliega en
  Alwaysdata. Se usa repo *bare* `~/raul.git` + hook `post-receive` que hace
  checkout en `~/raul`, instala dependencias si cambia `requirements.txt` y
  reinicia el sitio vía API. Secretos en `~/.deploy.env` (600). Se eliminó el
  clon antiguo `~/raul/.git` por estar limpio y sincronizado.
- **2026-12-15 — Autenticación SSH:** clave ed25519 dedicada
  (`~/.ssh/id_ed25519_alwaysdata`) y alias `alwaysdata-deploy`, para push y
  administración sin contraseña.
- **2026-12-10 — Entorno virtual:** se usa `env` (el que ejecuta Alwaysdata). Se
  eliminó `venv` del servidor por estar sin uso. No se versiona ningún entorno.
- **Prefijo de URL:** la app se sirve bajo `/raul` mediante `PrefixMiddleware`.
- **Entrada WSGI:** no se usa `wsgi.py`; el panel apunta directamente al callable
  `app` con el formato `raul:app`.
- **Sin migraciones:** el esquema se crea con `CREATE TABLE IF NOT EXISTS` al
  arrancar; no hay Alembic ni similar.
- **Seguridad:** el alcance se limita a **autenticación** (login con sesión) y
  **autorización** (solo el capitán modifica su equipo). No se añaden CSRF, flags
  de cookies ni otras capas.
- **Jugadores:** nombre y dorsal obligatorios; dorsal único por equipo (1–99); sin
  campo de posición.

## Historial de cambios

Resumen; el detalle está en `CHANGELOG.md`.

- **2026-12-15:** despliegue automático con `git push deploy develop` (bare repo +
  hook + restart API); clave SSH dedicada; corrección del acceso a la BD
  (`~/raul/.env` + `db.py` sin defaults de otra cuenta), registro verificado.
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
3. Valorar desplegar también desde `main` (hoy se despliega `develop`) o mover el
   flujo a `main` cuando el proyecto se estabilice.
4. Opcional: comando único que suba a GitHub y despliegue (`git push` a ambos
   remotos) o pipeline GitHub Actions.

## Seguridad

- **Autenticación:** registro + login con sesión (`login_required`).
- **Autorización:** solo el capitán (`team.user_id == session["user_id"]`) añade o
  quita jugadores; se comprueba en el servidor antes de cada cambio.
- **Secretos:** `DB_PASSWORD`, `SECRET_KEY` y `API_TOKEN` no se versionan.
  `API_TOKEN` vive en `~/.deploy.env` (600); las credenciales de BD y `SECRET_KEY`
  en `~/raul/.env` (600) del servidor. `.env` está en `.gitignore`.
- **SSH:** clave dedicada sin passphrase para automatizar el push; puede protegerse
  con passphrase + `ssh-agent` si se quiere más seguridad.
- **Alcance limitado:** no hay CSRF ni flags de cookies; aceptable para el ámbito
  educativo del proyecto.
