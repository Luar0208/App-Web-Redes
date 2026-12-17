# App-Web-Redes

Aplicación web educativa hecha con **Flask** para gestionar **ligas de fútbol**:
admin global, entrenadores, plantillas, calendario doble vuelta, partidos,
alineaciones, eventos, sanciones, clasificación, Elo y predicción local.
Persistencia en **MySQL** (Alwaysdata) o **SQLite** (opción para PythonAnywhere
gratuito); se despliega como sitio Python WSGI.

## Funcionalidad

- Registro e inicio de sesión con sesiones firmadas y CSRF en todos los POST.
- Roles: **admin global**, **entrenador** (`teams.user_id`) y usuario de solo lectura.
- Los equipos pueden quedar **sin dueño**: solo los gestiona un admin y conservan
  plantilla, historial, Elo y partidos.
- Ligas en estado borrador, activa y finalizada; crear, editar, iniciar, reiniciar,
  finalizar y eliminar (admin).
- Objetivo opcional de equipos por liga (2–64); el admin puede crear los que faltan
  como equipos sin dueño con plantilla generada.
- Equipos con entrenador opcional asignado por el admin; plantilla máxima de 25
  jugadores y 3 porteros; dorsales de portero 1/13/25 y de campo 2–25, únicos por equipo.
- Generador de plantilla: completa hasta 25 jugadores con 23 de campo + 2 porteros
  cuando hay dorsales disponibles.
- Al iniciar la liga se exigen mínimo 13 jugadores activos y 1–3 porteros por
  equipo; los equipos incompletos quedan excluidos (sin borrarse y sin partidos)
  hasta que el admin reinicia la liga.
- Calendario doble vuelta aleatorio por método del círculo; descanso si hay número
  impar de equipos.
- Partidos con mínimo 7 disponibles: si hay 11+, alineación exacta de 11 (10 de
  campo + 1 portero designado); con 7–10, todos; con menos de 7, 3-0 administrativo.
- Autocompletado de alineaciones: prioriza portero real y Elo, elige capitán y
  guarda una alineación válida con un clic.
- Eventos: goles, asistencias, amarillas y rojas directas; doble amarilla expulsa.
- Sanciones acumulativas: 5 amarillas (1 partido y reset), doble amarilla (1),
  roja directa (1) y roja + 5.ª amarilla (2); se cumplen en el siguiente partido
  contable del equipo.
- Elo de equipo (K=24, localía 60) y de jugador (K=16, resultado + goles/asistencias);
  los 3-0 administrativos no cuentan para Elo.
- Elo inicial aleatorio al crear: equipos 1450–1550 (±50) y jugadores 1400–1600
  (±100); iniciar o reiniciar la liga conserva los valores. En borrador, el admin
  puede pulsar **Aleatorizar Elo** para regenerar el Elo actual e inicial de todos
  los equipos y jugadores activos. El Elo no se edita manualmente.
- Simulación (solo admin): **Simular partido** en un partido programado (reutiliza
  alineaciones válidas y autocompleta el resto) o en juego (reinicia desde cero,
  descartando alineaciones y eventos previos). **Simular temporada** simula todos
  los partidos pendientes en orden de calendario, recalcula Elo, finaliza la liga y
  la archiva; todo ocurre en una transacción con rollback completo si falla.
- Historial permanente de temporadas finalizadas (`/historial`): instantánea JSON con
  liga, clasificación, equipos y Elo, jugadores y Elo, sanciones, calendario,
  alineaciones y eventos. Se archiva automáticamente al finalizar o simular una
  temporada y se conserva al reiniciar o eliminar la liga original.
- Predicción local al vuelo con Elo + Poisson y ventaja de localía reducida a 30
  (el recálculo de Elo mantiene 60); no se guardan snapshots de predicciones.
- Historial de jugadores dados de baja: se conservan estadísticas y Elo, y el
  dorsal queda libre.

## Stack

- Python 3 (en Alwaysdata, Python 3.14)
- Flask >= 3.0
- PyMySQL >= 1.1
- python-dotenv >= 1.0
- MySQL/MariaDB en Alwaysdata; SQLite opcional en PythonAnywhere

## Estructura

```
__init__.py          # app Flask, rutas, CSRF, permisos, partidos, Elo y predicción
db.py                # conexión MySQL, esquema y migraciones idempotentes
football.py          # lógica pura: calendario, alineaciones, sanciones, Elo...
manage.py            # CLI: init-db, create-admin, backup-db
templates/           # auth, ligas, equipos, partidos, admin y disciplina
tests/test_football.py
static/style.css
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
cp .env.example .env      # rellenar credenciales
python -m flask --app manage init-db
python -m flask --app manage create-admin
python -m flask --app __init__ run
```

Abrir `http://127.0.0.1:5000/raul/` (o la ruta según `URL_PREFIX`).

### Comandos de gestión

```bash
python -m flask --app manage init-db       # crea o migra el esquema (idempotente)
python -m flask --app manage create-admin  # crea o promociona un admin (contraseña >= 8)
python -m flask --app manage backup-db     # copia con mysqldump en backups/
```

Se usa `python -m flask` porque el ejecutable `flask` no puede importar `manage` en
este proyecto: la carpeta raíz contiene `__init__.py`.

## Pruebas

```bash
python -m unittest discover -s tests -v
```

Las pruebas cubren calendario par/impar, alineaciones de 11/7–10/<7, regla de
portero, autocompletado por Elo, sanciones, Elo con bases iniciales, clasificación,
predicción con localía 30, Elo inicial aleatorio, simulación de marcador/eventos y
bajas bajo mínimo, generador de plantilla y nombres de equipos sin colisiones.

## Variables de entorno

| Variable | Descripción |
|----------|-------------|
| `DB_HOST` | Host MySQL |
| `DB_PORT` | Puerto MySQL (por defecto 3306) |
| `DB_USER` | Usuario MySQL |
| `DB_PASSWORD` | Contraseña MySQL (secreto) |
| `DB_NAME` | Nombre de la base de datos |
| `DB_ENGINE` | Motor de base de datos: `mysql` (predeterminado) o `sqlite` |
| `SQLITE_PATH` | Ruta del archivo SQLite (predeterminado `instance/app.sqlite3`) |
| `SECRET_KEY` | Clave de firma de sesiones (secreto) |
| `URL_PREFIX` | Prefijo de URL; vacío `""` para servir en la raíz |

En local se copian desde `.env.example` a `.env` (ignorado por Git). En Alwaysdata
se cargan desde `~/raul/.env` (`chmod 600`, no versionado).

## Rutas principales

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Registro o redirección a ligas |
| POST | `/registro` | Alta de usuario |
| GET/POST | `/login` | Inicio de sesión |
| GET | `/logout` | Cierre de sesión |
| GET | `/panel` | Mis equipos |
| GET | `/ligas` | Listado de ligas |
| GET | `/ligas/<id>` | Detalle, clasificación y calendario |
| GET/POST | `/ligas/nueva` | Crear liga con objetivo opcional (admin) |
| GET/POST | `/ligas/<id>/editar` | Editar liga y objetivo en borrador (admin) |
| POST | `/ligas/<id>/completar` | Crear los equipos que faltan hasta el objetivo (admin) |
| POST | `/ligas/<id>/iniciar` | Iniciar liga y generar calendario (admin) |
| POST | `/ligas/<id>/reiniciar` | Reiniciar liga conservando Elo (admin) |
| POST | `/ligas/<id>/finalizar` | Finalizar liga y archivarla en el historial (admin) |
| POST | `/ligas/<id>/aleatorizar-elo` | Aleatorizar Elo de equipos y jugadores activos en borrador (admin) |
| POST | `/ligas/<id>/simular` | Simular partidos pendientes, finalizar y archivar (admin) |
| POST | `/ligas/<id>/eliminar` | Eliminar liga (admin; conserva su archivo histórico) |
| GET | `/ligas/<id>/sanciones` | Tabla de sanciones |
| GET | `/historial` | Temporadas finalizadas archivadas |
| GET | `/historial/<id>` | Instantánea de solo lectura de una temporada |
| GET/POST | `/ligas/<id>/equipo/nuevo` | Crear equipo con entrenador opcional (admin) |
| GET | `/equipos/<id>` | Detalle del equipo y plantilla |
| POST | `/equipos/<id>/jugadores` | Añadir jugador (admin/entrenador) |
| POST | `/equipos/<id>/jugadores/generar` | Generar plantilla (admin/entrenador) |
| POST | `/equipos/<id>/jugadores/<pid>/editar` | Editar jugador (admin/entrenador) |
| POST | `/equipos/<id>/jugadores/<pid>/eliminar` | Dar de baja jugador (admin/entrenador) |
| GET | `/jugadores/<pid>` | Perfil, estadísticas y disciplina |
| GET/POST | `/admin/equipos/<id>/editar` | Editar equipo/entrenador (admin) |
| POST | `/admin/equipos/<id>/eliminar` | Eliminar equipo (admin) |
| GET | `/admin` | Panel de administración (admin) |
| GET | `/admin/usuarios` | Usuarios y roles (admin) |
| POST | `/admin/usuarios/<id>/rol` | Cambiar rol (admin) |
| POST | `/admin/usuarios/<id>/eliminar` | Eliminar usuario (admin) |
| GET | `/partidos/<id>` | Detalle, alineaciones, eventos y predicción |
| GET/POST | `/partidos/<id>/equipo/<tid>/alineacion` | Guardar o autocompletar alineación (admin) |
| POST | `/partidos/<id>/iniciar` | Iniciar partido (admin) |
| POST | `/partidos/<id>/finalizar` | Finalizar partido (admin) |
| POST | `/partidos/<id>/simular` | Simular partido programado o reiniciar y simular uno en juego (admin) |
| POST | `/partidos/<id>/eventos` | Añadir evento (admin) |
| POST | `/partidos/<id>/eventos/<eid>/eliminar` | Eliminar evento (admin) |

Con `URL_PREFIX=/raul`, las rutas cuelgan de `/raul` (p. ej. `/raul/ligas`).

## Uso rápido

1. Crea el primer admin con `flask --app manage create-admin`.
2. Entra como admin, crea una liga con objetivo de equipos y crea al menos dos
   equipos, con entrenador o sin dueño. Puedes usar **Completar liga** para generar
   los equipos que falten con plantilla de 25 jugadores y **Aleatorizar Elo** para
   repartir el Elo inicial de todos los equipos y jugadores activos.
3. Cada entrenador (o el admin) añade jugadores o pulsa **Generar plantilla**.
4. El admin inicia la liga: se valida la inscripción y se genera el calendario.
5. Antes de cada partido, el admin guarda o autocompleta la alineación de ambos
   equipos y pulsa **Iniciar partido**, o usa **Simular partido**.
6. Durante el partido se añaden goles, asistencias y tarjetas; al finalizar se
   actualizan marcador, clasificación, Elo y sanciones. **Simular temporada** simula
   todos los pendientes, finaliza la liga y la guarda en `/historial`.
7. El admin finaliza la liga cuando todos los partidos estén cerrados; la temporada
   queda archivada de forma permanente en **Historial**.

## Seguridad

- Contraseñas con hash de Werkzeug; sesiones firmadas con `SECRET_KEY`.
- CSRF obligatorio en todos los POST (campo `_csrf_token`).
- Autorización en servidor: admin global, entrenador de su equipo y lectura para el
  resto; borrados solo por POST con confirmación.
- El admin no puede eliminarse ni dejar la aplicación sin administradores.
- `.env`, credenciales y tokens nunca se suben al repositorio.

## Despliegue en Alwaysdata

```bash
git push deploy develop
```

El hook hace checkout en `~/raul`, instala dependencias si cambió
`requirements.txt` y reinicia el sitio. Antes de migrar en producción:

```bash
flask --app manage backup-db
flask --app manage init-db
```

El esquema se crea/migra de forma idempotente y la app carga las credenciales de
`~/raul/.env`. Ver `context.md` para detalles del hook, logs y rollback.

Estado desplegado (2026-12-17): commit `312bacd` en Alwaysdata, con copia previa
`/home/practicaredes2026/backups/app-web-redes-20261217-224110.sql` y migración
verificada (`initial_elo` en equipos/jugadores con backfill y tabla
`season_archives`). Antes se desplegaron `efa1a18` y `c998c93`. El hook debe
renovar su `API_TOKEN` para automatizar el reinicio (devolvió HTTP 401); el reinicio
de esta versión se hizo manualmente desde el panel. El token ya fue renovado y el
reinicio por API se verificó con HTTP 204, por lo que el hook vuelve a automatizar
los despliegues.

### Alternativa: PythonAnywhere

La app puede usar SQLite en cuentas gratuitas de PythonAnywhere que no tengan MySQL.
Guía paso a paso en [`PYTHONANYWHERE.md`](PYTHONANYWHERE.md) y plantilla WSGI en
`pythonanywhere_wsgi.py`. Resumen: configurar `DB_ENGINE=sqlite`, `SECRET_KEY`,
`URL_PREFIX=""`, instalar `requirements.txt`, usar la plantilla WSGI y ejecutar
`python -m flask --app manage init-db` / `create-admin` en la consola.

## Documentación

- `context.md`: estado, arquitectura, decisiones y despliegue.
- `CHANGELOG.md`: historial de cambios.
