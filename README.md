# App-Web-Redes

Aplicación web educativa hecha con **Flask** para **crear ligas de fútbol**.
Un usuario se registra e inicia sesión, crea una liga, crea un equipo para
participar en ella y, como capitán, añade o quita jugadores de su equipo.
Persistencia en **MySQL**; se despliega en **Alwaysdata** como sitio Python WSGI
bajo el prefijo `/raul`.

## Funcionalidad

- Registro e inicio de sesión.
- Crear ligas y ver el listado de ligas.
- Crear un equipo por liga (un equipo por usuario y liga).
- Ver el detalle de cada equipo y sus jugadores.
- Añadir/quitar jugadores (nombre + dorsal obligatorio, único por equipo).
- Panel "Mis equipos".

## Stack

- Python 3
- Flask >= 3.0
- PyMySQL >= 1.1
- python-dotenv >= 1.0

## Estructura

```
__init__.py          # app Flask, rutas y middleware de prefijo
db.py                # conexión MySQL y creación del esquema
templates/           # base, auth, ligas, equipos y panel
static/style.css     # estilos
requirements.txt
.env.example
```

## Instalación local

```bash
git clone https://github.com/Luar0208/App-Web-Redes.git
cd App-Web-Redes
python -m venv env
# Windows (Git Bash):
source env/Scripts/activate
# Linux/macOS:
# source env/bin/activate
python -m pip install -r requirements.txt
```

Copia `.env.example` a `.env` y rellena tus credenciales:

```bash
cp .env.example .env
```

Ejecuta en local:

```bash
flask --app __init__ run
```

Abre http://127.0.0.1:5000/raul/ (o la ruta según `URL_PREFIX`).

## Variables de entorno

| Variable | Descripción |
|----------|-------------|
| `DB_HOST` | Host MySQL |
| `DB_PORT` | Puerto MySQL (def. 3306) |
| `DB_USER` | Usuario MySQL |
| `DB_PASSWORD` | Contraseña MySQL (secreto) |
| `DB_NAME` | Nombre de la base de datos |
| `SECRET_KEY` | Clave de firma de sesiones (secreto) |
| `URL_PREFIX` | Prefijo de URL; vacío `""` para servir en la raíz |

En producción estas variables se configuran en el panel de Alwaysdata. El archivo
`.env` **no** se sube a Git.

## Rutas

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Registro, o redirección a ligas si hay sesión |
| POST | `/registro` | Alta de usuario |
| GET/POST | `/login` | Inicio de sesión |
| GET | `/logout` | Cierre de sesión |
| GET | `/ligas` | Listado de ligas |
| GET/POST | `/ligas/nueva` | Crear liga |
| GET | `/ligas/<id>` | Detalle de liga |
| GET/POST | `/ligas/<id>/equipo/nuevo` | Crear equipo |
| GET | `/equipos/<id>` | Detalle del equipo |
| POST | `/equipos/<id>/jugadores` | Añadir jugador |
| POST | `/equipos/<id>/jugadores/<pid>/eliminar` | Quitar jugador |
| GET | `/panel` | Mis equipos |

## Uso

1. Regístrate e inicia sesión.
2. En **Ligas**, crea una liga o entra en una existente.
3. Dentro de la liga, pulsa **Crear equipo** (uno por usuario y liga).
4. En tu equipo, añade jugadores (nombre y dorsal) y quítalos cuando quieras.

## Despliegue en Alwaysdata

1. Clona el repo en el servidor (por SSH):
   ```bash
   ssh practicaredes2026@ssh-practicaredes2026.alwaysdata.net
   cd /home/practicaredes2026/raul
   git pull
   ```
2. Activa el entorno e instala dependencias:
   ```bash
   source env/bin/activate
   python -m pip install -r requirements.txt
   ```
3. En **Web > Sites > Python WSGI**, configura:
   - **Application path:** `/home/practicaredes2026/raul:app`
   - **Working directory:** `/home/practicaredes2026/raul`
   - **Virtualenv directory:** `/home/practicaredes2026/raul/env`
   - **Environment variables:** `DB_*`, `SECRET_KEY`, `URL_PREFIX`
   - **Force HTTPS:** activado
4. Reinicia el sitio desde el panel (las tablas nuevas se crean al arrancar).
5. Si algo falla, revisa `/home/practicaredes2026/admin/logs/uwsgi/[id].log`.

### Actualizar la web

```bash
ssh practicaredes2026@ssh-practicaredes2026.alwaysdata.net
cd /home/practicaredes2026/raul
git pull
source env/bin/activate && python -m pip install -r requirements.txt
# luego reinicia el sitio desde el panel
```

## Seguridad

El alcance se limita a:

- **Autenticación:** registro + login con sesión (`login_required`).
- **Autorización:** solo el capitán del equipo puede añadir o quitar jugadores;
  se comprueba en el servidor (`team.user_id == session["user_id"]`).

No subir `.env` ni credenciales al repositorio.

## Estado del proyecto

Ver `context.md` para el estado, decisiones y roadmap, y `CHANGELOG.md` para el
historial de cambios.
