# App-Web-Redes

Aplicación web educativa hecha con **Flask**: registro de usuarios, inicio/cierre
de sesión y un panel protegido, con persistencia en **MySQL**. Se despliega en
**Alwaysdata** como sitio Python WSGI y se sirve bajo el prefijo `/raul`.

## Stack

- Python 3
- Flask >= 3.0
- PyMySQL >= 1.1
- python-dotenv >= 1.0

## Estructura

```
__init__.py      # app Flask, rutas y middleware de prefijo
db.py            # conexión MySQL y creación de la tabla users
templates/       # base, registro, login y panel
static/          # estilos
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
| GET | `/` | Registro |
| POST | `/registro` | Alta de usuario |
| GET/POST | `/login` | Inicio de sesión |
| GET | `/logout` | Cierre de sesión |
| GET | `/panel` | Panel protegido |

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
4. Reinicia el sitio desde el panel.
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

- No subir `.env` ni credenciales al repositorio.
- Usar una `SECRET_KEY` larga y aleatoria.
- Servir siempre por HTTPS.
- No mostrar excepciones internas al usuario final (pendiente de mejora).

## Estado del proyecto

Ver `context.md` para el estado, decisiones y roadmap, y `CHANGELOG.md` para el
historial de cambios.
