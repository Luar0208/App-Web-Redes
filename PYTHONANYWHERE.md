# Despliegue en PythonAnywhere gratuito

Guía para servir la app en PythonAnywhere desde la raíz del dominio
(`https://USUARIO.pythonanywhere.com/`). Para evitar MySQL, la app usa SQLite:
Python crea el archivo de base de datos y el esquema automáticamente. Sustituye
`USUARIO` por tu nombre de cuenta.

## 1. Código

En una **Bash console**:

```bash
cd ~
git clone https://github.com/Luar0208/App-Web-Redes.git proyecto
cd proyecto
```

No subas `.env`, `instance/`, `backups/` ni `__pycache__/`. SQLite se guarda en
`~/proyecto/instance/app.sqlite3`; el directorio y el archivo se crean al iniciar.

## 2. Entorno virtual

```bash
mkvirtualenv --python=/usr/bin/python3.13 mientorno
pip install -r requirements.txt
```

Escoge una versión que aparezca en PythonAnywhere y usa la misma en la pestaña Web.
Para reactivarlo: `workon mientorno`.

## 3. Variables de entorno

Crea `~/proyecto/.env` (no versionado):

```
DB_ENGINE=sqlite
SQLITE_PATH=instance/app.sqlite3
SECRET_KEY=una_cadena_larga_aleatoria
URL_PREFIX=
```

No necesitas crear una base MySQL en el panel. SQLite crea el archivo y la app crea
las tablas mediante `init_db()`. `URL_PREFIX` vacío sirve la app desde la raíz.
`db.py` carga este `.env` antes de que `__init__.py` lea la configuración.

## 4. Aplicación web

En la pestaña **Web**:

1. **Add a new web app** → **Manual configuration** → la misma versión de Python.
2. **Code**:
   - Source code: `/home/USUARIO/proyecto`
   - Working directory: `/home/USUARIO/proyecto`
3. **Virtualenv**: `/home/USUARIO/.virtualenvs/mientorno`
4. **Static files**: URL `/static/` → `/home/USUARIO/proyecto/static`
5. Abre el archivo WSGI (enlace en la sección Code) y reemplaza su contenido por el de
   `pythonanywhere_wsgi.py`, ajustando `USUARIO`.

## 5. Crear las tablas y el primer admin

En la Bash console:

```bash
workon mientorno
cd ~/proyecto
python -m flask --app manage init-db
python -m flask --app manage create-admin
```

Usa siempre `python -m flask`: el ejecutable `flask` a secas no puede importar `manage`
en este proyecto, porque la carpeta raíz contiene `__init__.py`.

La conexión a SQLite crea el archivo `instance/app.sqlite3` si aún no existe. El
comando `init-db` crea todas las tablas; además, la app lo intenta al arrancar.

## 6. Arrancar

Pulsa **Reload** en la pestaña Web y abre `https://USUARIO.pythonanywhere.com/`.
Si falla, revisa el **Error log** de la misma pestaña.

## 7. Actualizar

```bash
cd ~/proyecto
git pull
```

Si cambió `requirements.txt`, ejecuta `pip install -r requirements.txt`. Si hay cambios
de esquema, ejecuta `python -m flask --app manage init-db`. Después pulsa **Reload**.

## Notas

- Para guardar una copia SQLite: `python -m flask --app manage backup-db`.
- Mantén `instance/app.sqlite3` en el directorio de tu cuenta y no lo subas a Git.
- SQLite es suficiente para una app de pruebas/uso ligero; para producción con varios
  usuarios concurrentes se recomienda una base de datos de servidor.
- Pruebas: `python -m unittest discover -s tests -v`.
