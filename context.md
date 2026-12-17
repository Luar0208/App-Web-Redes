# Contexto del proyecto — App-Web-Redes

Documento de continuidad: estado actual, arquitectura, decisiones y despliegue.
Para instrucciones de uso/instalación ver `README.md`; para el historial detallado
ver `CHANGELOG.md`.

> **No incluir secretos** (contraseñas, `SECRET_KEY`, credenciales de BD, tokens de
> API) en este archivo. Los secretos viven en el panel de Alwaysdata o en
> `~/.deploy.env` del servidor, nunca en el repositorio.

---

## Resumen

Aplicación web educativa hecha con **Flask** para gestionar **ligas de fútbol**.
Incluye registro/login, un **admin global**, entrenadores por equipo y usuarios de
solo lectura; equipos sin dueño, objetivo de equipos por liga con autocompletado de
la liga, plantillas con dorsales y límites, calendario doble vuelta, partidos con
alineaciones (también autocompletables), eventos, sanciones, clasificación, Elo y
predicción local. Incluye simulación de partidos/temporada, Elo inicial aleatorio y
un historial permanente de temporadas finalizadas. La producción actual guarda los
datos en **MySQL de Alwaysdata**; la app también puede usar **SQLite** en
PythonAnywhere gratuito. La app de Alwaysdata se sirve bajo el prefijo de URL `/raul` mediante un
middleware WSGI propio y se despliega automáticamente al hacer `git push` a la rama
`develop`.

## Plan acordado (2026-12-17) — implementado

El plan funcional cerrado el 2026-12-17 está implementado y desplegado (último
commit `312bacd`, con `c998c93` y `efa1a18` como despliegues previos) en el código
actual:
admin global, entrenadores, plantillas, calendario, partidos, eventos, sanciones,
Elo, predicción local, CSRF, `manage.py` y pruebas de lógica pura. Se mantiene aquí
como referencia de las decisiones y reglas acordadas.

### Decisiones cerradas

- Sin Cloudflare, sin APIs externas de IA y sin snapshots de predicciones.
- Un único **admin global**.
- **Entrenador**: `teams.user_id`; solo gestiona jugadores de su equipo.
- **Equipo sin dueño**: `teams.user_id NULL`; conserva plantilla, historial, Elo y
  partidos, y solo lo gestiona un admin. Al eliminar un entrenador sus equipos pasan
  a estar sin dueño (`ON DELETE SET NULL`).
- **Objetivo de equipos**: `leagues.team_target` opcional (2–64), editable solo en
  borrador. El botón **Completar liga** crea los equipos que faltan como `Equipo N`
  sin dueño, con plantilla generada de 23 campo + 2 porteros.
- **Autocompletado de alineaciones**: botón por equipo que guarda directamente una
  alineación válida; con 11+ prioriza un portero real y los 10 jugadores de campo de
  mayor Elo; con 7–10 alinea a todos; capitán = alineado de mayor Elo. Si ya existía
  alineación, se sustituye tras confirmación.
- **Usuario normal**: solo lectura.
- **Capitán del partido**: marca visual, sin permisos.
- Solo el admin escribe resultados, elige alineaciones/capitán y edita estadísticas.

### Reglas de plantilla

- Máximo 25 jugadores por equipo; máximo 3 porteros.
- Generador: 23 jugadores de campo + 2 porteros.
- Dorsales: porteros 1/13/25; campo 2–25; únicos por equipo; editables.
- Inscripción: mínimo 13 activos y 1–3 porteros.
- Equipo no elegible: no se borra, queda excluido, no se le generan partidos y solo
  vuelve si el admin reinicia la liga.
- Altas/bajas permitidas con la liga iniciada. Quitar jugador = `team_id NULL`,
  `active=0`, `left_at`; se conserva historial, estadísticas y Elo; el dorsal queda libre.
- El entrenador es opcional. Los equipos creados por **Completar liga** reciben 25
  jugadores (23 campo + 2 porteros) y quedan inscritos.

### Reglas de partido

- Mínimo 7 jugadores disponibles.
- Si hay 11 o más: exactamente 11 (10 de campo + 1 portero designado).
- Si hay 7–10: se alinean todos los disponibles.
- Si hay menos de 7: 3-0 para el rival.
- Si durante el partido un equipo baja de 7: 3-0 para el rival; los goles,
  asistencias y tarjetas anteriores sí cuentan para estadísticas/sanciones; sin Elo.
- Sin porteros: un jugador de campo puede ser portero designado; no suma
  estadísticas de portero a su perfil.
- Autocompletar alineación: guarda una alineación válida; con 11+ elige portero real
  de mayor Elo y 10 campo de mayor Elo (completa con otros porteros si faltan campo);
  sin porteros reales designa al de mayor Elo; capitán = alineado de mayor Elo.
- Calendario doble vuelta aleatorio; si el número de participantes es impar, uno
  descansa por jornada.

### Sanciones

- 5 amarillas en la liga → 1 partido de sanción; al cumplir, contador a 0.
- 2 amarillas en el mismo partido → roja + 1 partido; no suman para las 5.
- Roja directa → 1 partido; no reinicia amarillas.
- Roja + 5.ª amarilla en el mismo partido → 2 partidos.
- Acumulativas; se cumplen en el siguiente partido del equipo; el descanso no cuenta.
- Los sancionados no pueden alinearse.

### Elo y predicción

- Elo de equipo (K=24, localía 60) y de jugador (K=16, resultado + goles/asistencias).
  El cálculo parte de `initial_elo` (no de 1500 fijo); recálculo completo tras
  editar resultados, alineaciones, eventos o simular.
- Elo inicial aleatorio al crear: equipo 1450–1550 (±50) y jugador 1400–1600
  (±100), redondeado a 2 decimales. Iniciar/reiniciar liga conserva los valores; el
  admin no edita Elo manualmente.
- En borrador, **Aleatorizar Elo** (`POST /ligas/<id>/aleatorizar-elo`) regenera
  `elo` e `initial_elo` de todos los equipos y de los jugadores activos de la liga.
- Los 3-0 administrativos (incomparecencia o menos de 7) no cuentan para Elo.
- Predicción local al vuelo: Elo + Poisson con ventaja de localía 30 (el recálculo
  de Elo mantiene 60); probabilidades y marcador probable; excluye `awarded`; sin
  guardar snapshots de predicción.
- **Simulación** (admin, POST y CSRF): `match` simulable en `scheduled` (reutiliza
  alineación válida o autocompleta) o `live` (borra alineaciones/eventos y reinicia
  desde cero); `league` simulable solo `active`, simula todos los pendientes en
  orden, recalcula Elo una vez, finaliza y archiva. Marcador Elo+Poisson con localía
  30; eventos de goles/asistencias/amarillas/rojas; baja de 7 adjudica 3-0
  conservando eventos; incomparecencia al inicio adjudica 3-0. Temporada y partido
  son transaccionales con rollback completo si falla algo.
- **Historial permanente**: tabla `season_archives` con snapshot JSON (liga,
  clasificación, equipos y Elo, jugadores y Elo, sanciones, calendario,
  alineaciones y eventos). Se archiva al finalizar liga o simular temporada y
  sobrevive a reinicio/eliminación de la liga original (`source_league_id` con
  `ON DELETE SET NULL`). Vistas públicas de solo lectura `/historial` y
  `/historial/<id>`.

### Modelo de datos objetivo

- `users`: añadir `role` (`user`/`admin`).
- `leagues`: añadir `status` (`draft`/`active`/`finished`), `team_target` opcional,
  `started_at`, `finished_at`.
- `teams`: `user_id` = entrenador opcional (`NULL` = sin dueño); `elo`,
  `initial_elo`, `enrolled`; FK a `users` con `ON DELETE SET NULL`.
- `players`: `team_id` nullable; `elo`, `initial_elo`, `is_goalkeeper`, `active`,
  `left_at`.
- `matches`: nueva; `league_id`, `round_number`, `match_order`, `home_team_id`,
  `away_team_id`, `home_goals`, `away_goals`, `status`, `award_reason`,
  `started_at`, `played_at`.
- `match_lineups`: nueva; `match_id`, `team_id`, `player_id`, `is_goalkeeper`,
  `is_captain`; 7–11 por equipo, 1 portero y 1 capitán.
- `match_events`: nueva; `match_id`, `team_id`, `player_id`, `assist_player_id`,
  `type` (`goal`/`yellow_card`/`red_card`), `red_reason`, `minute`.
- `season_archives`: nueva; `source_league_id` nullable (`ON DELETE SET NULL`),
  `league_name`, `champion_name`, `team_count`, `archived_at`, `snapshot LONGTEXT`.
- Sanciones calculadas desde eventos; sin tabla de predicciones.

### Rutas/permisos previstos

- Admin: CRUD total, crear ligas/equipos, asignar entrenador u omitirlo, fijar
  objetivo y completar la liga, iniciar/reiniciar/finalizar liga, iniciar partidos,
  alineaciones/capitán, autocompletar alineaciones, resultados/eventos, estadísticas
  y sanciones.
- Entrenador: ver su equipo y añadir/quitar/modificar jugadores.
- Usuario: solo lectura.
- Primer admin: `flask --app manage create-admin` (interactivo, sin contraseña por defecto).

### Migración y seguridad

- Sin Alembic: migración idempotente con `information_schema`; copia de seguridad
  previa; nuevas columnas/tablas; `fk_league_user` en cascada y `fk_team_user` con
  `ON DELETE SET NULL` para conservar equipos sin dueño.
- CSRF en POST, permisos en servidor, borrados con POST y confirmación.
- El admin no puede eliminarse ni dejar la app sin admin.

### Fases de implementación

1. Migraciones y esquema.
2. Roles/admin/entrenador y `manage.py`.
3. Plantilla, generador, dorsales e historial.
4. Inicio de liga, exclusiones y calendario doble vuelta.
5. Inicio de partido, alineaciones, portero, capitán y regla de 7.
6. Eventos, tarjetas, minutos, expulsiones y sanciones.
7. Elo de equipo/jugador, estadísticas y predicción.
8. Interfaz, CSRF, pruebas, despliegue y defensa.

### Pruebas mínimas

- Calendario par/impar y doble vuelta.
- Equipos excluidos sin partidos.
- Generador con dorsales únicos y 1–3 porteros.
- Historial tras quitar jugador.
- Alineaciones de 11, 7–10 y menos de 7; autocompletado por Elo y portero real.
- 3-0 al inicio y durante el partido.
- Sanciones: 5 amarillas, doble amarilla, roja y roja + 5.ª amarilla.
- Recálculo de Elo y predicción sin `awarded`.
- Permisos admin/entrenador/usuario, equipos sin dueño y nombres `Equipo N`.

## Stack

- **Lenguaje:** Python 3.14 (el del servidor; local puede variar)
- **Framework:** Flask >= 3.0
- **Base de datos:** MySQL/MariaDB vía PyMySQL >= 1.1 (producción Alwaysdata);
  SQLite opcional para PythonAnywhere gratuito
- **Configuración:** python-dotenv >= 1.0
- **Sesiones:** sesiones firmadas de Flask (`SECRET_KEY`)
- **Hashing de contraseñas:** `werkzeug.security` (scrypt/pbkdf2)
- **Servidor de aplicación:** uWSGI (sitio Python WSGI de Alwaysdata)
- **Despliegue:** repositorio *bare* + hook `post-receive` + API de Alwaysdata

## Estructura del repositorio

```
App-Web-Redes/
├── __init__.py          # Flask, rutas, CSRF, permisos, partidos, Elo y predicción
├── db.py                # Conexión MySQL/SQLite e init_db con esquema idempotente
├── football.py          # Lógica pura: calendario, alineaciones, sanciones, Elo...
├── manage.py            # CLI: init-db, create-admin, backup-db
├── requirements.txt
├── .env.example
├── context.md           # Este documento
├── CHANGELOG.md         # Historial de cambios
├── README.md
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── login.html
│   ├── panel.html
│   ├── leagues.html
│   ├── league_form.html
│   ├── league_detail.html
│   ├── league_discipline.html
│   ├── team_form.html
│   ├── team_detail.html
│   ├── player_detail.html
│   ├── match_detail.html
│   ├── match_lineup.html
│   ├── history_list.html
│   ├── history_detail.html
│   ├── admin_dashboard.html
│   └── admin_users.html
├── tests/
│   └── test_football.py # Pruebas unitarias de la lógica pura
└── static/
    └── style.css
```

## Funcionalidad actual

- Registro e inicio de sesión con sesión firmada y CSRF en todos los POST.
- Roles: **admin global**, **entrenador** (`teams.user_id`) y usuario de solo lectura.
  Un equipo sin dueño (`user_id NULL`) solo lo gestiona un admin.
- Admin: CRUD de ligas, equipos, jugadores, usuarios y roles; asignar entrenador u
  omitirlo; fijar objetivo de equipos y usar **Completar liga**; iniciar/reiniciar/
  finalizar liga; aleatorizar Elo en borrador; simular partido o temporada; gestionar
  alineaciones, autocompletado, capitanes, eventos y sanciones.
- Entrenador: ve su equipo y añade/modifica/quita jugadores de su plantilla.
- Equipos: entrenador opcional; sin dueño conservan plantilla, historial, Elo y
  partidos; al eliminar un usuario sus equipos pasan a estar sin dueño.
- Plantilla: máximo 25 jugadores y 3 porteros; dorsales de portero 1/13/25 y de
  campo 2–25, únicos por equipo; generador para completar 23 campo + 2 porteros.
- Ligas: borrador (`draft`), activa (`active`) y finalizada (`finished`). Objetivo
  opcional de equipos (2–64) editable en borrador; **Completar liga** crea los que
  faltan como `Equipo N` sin dueño con 25 jugadores (23 campo + 2 porteros). Al
  iniciar se exige mínimo 13 activos y 1–3 porteros por equipo; los incompletos
  quedan excluidos sin borrarse y sin partidos.
- Calendario doble vuelta aleatorio con método del círculo; descanso si hay número
  impar de equipos.
- Partidos: mínimo 7 disponibles; 11 exactos (10 campo + 1 portero) si hay 11+;
  todos si hay 7–10; 3-0 administrativo por incomparecencia o por bajar de 7 durante
  el partido.
- Alineaciones: portero designado (puede ser de campo si no hay porteros) y capitán
  visual; los sancionados no pueden alinearse. **Autocompletar y guardar** elige
  portero real y 10 campo de mayor Elo con 11+ (o todos con 7–10), capitán de mayor
  Elo, y sustituye la alineación previa tras confirmación.
- Eventos: goles, asistencias, amarillas y rojas directas; doble amarilla implica
  expulsión; borrado de eventos con recálculo.
- Sanciones acumulativas: 5 amarillas, doble amarilla, roja directa y roja + 5.ª
  amarilla; se cumplen en el siguiente partido contable del equipo.
- Clasificación (3/1/0), Elo de equipo y jugador con recálculo desde `initial_elo`,
  y predicción local Elo + Poisson con localía 30 al vuelo (sin guardar snapshots;
  excluye partidos adjudicados).
- Elo inicial aleatorio: equipos 1450–1550 y jugadores 1400–1600 al crearse
  (manual, generador o **Completar liga**); iniciar/reiniciar conserva Elo; botón
  **Aleatorizar Elo** en borrador para todos los equipos y jugadores activos.
- Simulación admin de partido (`scheduled` reutiliza alineaciones válidas o
  autocompleta; `live` reinicia desde cero) y de temporada activa (todos los
  pendientes, Elo una vez, finaliza y archiva); usa Elo+Poisson con localía 30 y
  genera alineaciones, goles, asistencias y tarjetas.
- Historial permanente de temporadas finalizadas en `/historial` y
  `/historial/<id>` (snapshot JSON completo); sobrevive a reiniciar o eliminar la
  liga original.
- Historial de jugadores dados de baja: `team_id NULL`, `active=0`, `left_at`; se
  conservan estadísticas y Elo y el dorsal queda libre.
- Panel "Mis equipos", administración de usuarios y roles, y primer admin por CLI.

## Modelo de datos (MySQL)

- `users(id, username UNIQUE, password_hash, role, created_at)`
- `leagues(id, name, created_by → users.id, status, team_target NULL, started_at, finished_at, created_at)`
- `teams(id, league_id → leagues.id, user_id → users.id NULL, name, elo, initial_elo, enrolled, created_at)`
  - `UNIQUE(league_id, name)` y `UNIQUE(league_id, user_id)`; varios `NULL` permitidos.
  - `user_id` con `ON DELETE SET NULL`: al borrar un entrenador el equipo queda sin dueño.
- `players(id, team_id → teams.id NULL, name, number, elo, initial_elo, is_goalkeeper, active, left_at, created_at)`
  - `UNIQUE(team_id, number)`; `team_id` con `ON DELETE SET NULL`.
- `matches(id, league_id, round_number, match_order, home_team_id, away_team_id, home_goals, away_goals, status, award_reason, started_at, played_at, created_at)`
  - `status`: `scheduled`/`live`/`finished`/`awarded`; `award_reason`: `no_show`/`under_min`.
- `match_lineups(id, match_id, team_id, player_id, is_goalkeeper, is_captain, created_at)`
  - `UNIQUE(match_id, player_id)`.
- `match_events(id, match_id, team_id, player_id, assist_player_id, type, red_reason, minute, created_at)`
  - `type`: `goal`/`yellow_card`/`red_card`; `red_reason`: `direct`/`second_yellow`.
- `season_archives(id, source_league_id NULL, league_name, champion_name, team_count, archived_at, snapshot LONGTEXT)`
  - `source_league_id` con `ON DELETE SET NULL`; instantánea JSON permanente.
- `fk_league_user` con `ON DELETE CASCADE`; `fk_team_user` con `ON DELETE SET NULL`;
  borrado de liga/partido en cascada hacia alineaciones y eventos.
- `init_db()` crea tablas con `CREATE TABLE IF NOT EXISTS` y aplica migraciones
  idempotentes con `information_schema` (columnas y FKs); se ejecuta al importar la
  app y en `flask --app manage init-db`.

## Rutas

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/` | Sin sesión: registro · Con sesión: redirige a `/ligas` |
| POST | `/registro` | Alta de usuario (rol `user`) |
| GET/POST | `/login` | Inicio de sesión |
| GET | `/logout` | Cierre de sesión |
| GET | `/panel` | Mis equipos |
| GET | `/ligas` | Listado de ligas |
| GET/POST | `/ligas/nueva` | Crear liga con objetivo opcional (admin) |
| GET | `/ligas/<id>` | Detalle, clasificación y calendario |
| GET/POST | `/ligas/<id>/editar` | Editar liga y objetivo en borrador (admin) |
| POST | `/ligas/<id>/completar` | Crear equipos faltantes hasta el objetivo (admin) |
| POST | `/ligas/<id>/eliminar` | Eliminar liga (admin) |
| POST | `/ligas/<id>/iniciar` | Iniciar liga sin sobrescribir Elo (admin) |
| POST | `/ligas/<id>/reiniciar` | Reiniciar liga conservando Elo (admin) |
| POST | `/ligas/<id>/finalizar` | Finalizar liga y archivarla (admin) |
| POST | `/ligas/<id>/aleatorizar-elo` | Aleatorizar Elo de equipos y jugadores activos en borrador (admin) |
| POST | `/ligas/<id>/simular` | Simular pendientes, finalizar y archivar (admin) |
| POST | `/ligas/<id>/eliminar` | Eliminar liga (conserva archivo histórico; admin) |
| GET | `/ligas/<id>/sanciones` | Tabla de sanciones |
| GET | `/historial` | Listado de temporadas archivadas |
| GET | `/historial/<id>` | Detalle de solo lectura de una temporada |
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
| POST | `/admin/usuarios/<id>/rol` | Cambiar rol (admin; no el propio) |
| POST | `/admin/usuarios/<id>/eliminar` | Eliminar usuario (admin; no el propio) |
| GET | `/partidos/<id>` | Detalle, alineaciones, eventos y predicción |
| GET/POST | `/partidos/<id>/equipo/<tid>/alineacion` | Guardar o autocompletar alineación (admin) |
| POST | `/partidos/<id>/iniciar` | Iniciar partido (admin) |
| POST | `/partidos/<id>/finalizar` | Finalizar partido (admin) |
| POST | `/partidos/<id>/simular` | Simular partido programado o reiniciar y simular uno en juego (admin) |
| POST | `/partidos/<id>/eventos` | Añadir evento (admin) |
| POST | `/partidos/<id>/eventos/<eid>/eliminar` | Eliminar evento (admin) |

Con el prefijo activo, todas cuelgan de `/raul` (p. ej. `/raul/ligas`).

## Detalles de implementación

- **`PrefixMiddleware`** (`__init__.py`): elimina el prefijo `URL_PREFIX` de
  `PATH_INFO` y lo expone en `SCRIPT_NAME`, de modo que las rutas de Flask son
  normales (`/ligas`) pero la app se sirve bajo `/raul`.
- **`app.secret_key`**: `SECRET_KEY` del entorno; si falta usa `dev-secret-cambiar`
  (solo válido en local).
- **CSRF**: `before_request` valida `_csrf_token` en todo POST (salvo `static`) con
  `hmac.compare_digest`; se guarda en sesión y se inyecta en las plantillas. Todas
  las plantillas incluyen el campo oculto. Se puede desactivar en tests con
  `app.config["CSRF_ENABLED"] = False`.
- **Autenticación**: `login_required` redirige a `/login` si no hay sesión;
  `admin_required` exige `g.user.role == "admin"`; `_require_team_manager` permite
  admin o entrenador del equipo (`team.user_id`) y devuelve 403 al resto, incluidos
  los equipos sin dueño para usuarios que no son admin.
- **`get_db()` / `init_db()`** (`db.py`): PyMySQL con `DictCursor` para MySQL, o
  adaptador de `sqlite3` para SQLite. `DB_ENGINE=sqlite` crea el fichero indicado por
  `SQLITE_PATH` (por defecto `instance/app.sqlite3`) al conectar y crea el esquema
  idempotentemente. En MySQL `init_db()` aplica migraciones idempotentes para
  columnas/FKs; devuelve `True/False` e imprime los errores sin abortar la importación.
- **`football.py`**: lógica pura sin BD para calendario, validación y
  autocompletado de alineaciones, generación de nombres de equipo y plantilla,
  sanciones, Elo, clasificación y predicción.
- **Equipos y objetivo**: `_team_or_404` y `_fetch_league_teams` usan `LEFT JOIN
  users`; `team_target` se valida entre 2 y 64 y solo se edita en borrador. La ruta
  `league_complete` bloquea la liga con `FOR UPDATE`, calcula los equipos faltantes,
  genera nombres `Equipo N` y crea cada plantilla de 25 jugadores en transacción.
- **Alineaciones**: `auto_lineup` prioriza portero real y Elo; la acción `auto` de
  `match_lineup` valida con `lineup_validation` y reutiliza el guardado normal.
- **Partidos**: los goles se derivan de `match_events`; `match_finish` y los cambios
  de eventos recalculan marcador/Elo. Una baja de 7 en el campo adjudica 3-0
  (`awarded/under_min`) conservando eventos y estadísticas; si se revierte el evento
  que causó la baja, el partido vuelve a `live` y se recalcula el marcador.
- **Jugadores**: altas/bajas permitidas con liga activa; quitar un jugador conserva
  su historial/Elo y libera el dorsal. El generador rellena hasta 25 con 2 porteros
  si hay dorsales disponibles (`generate_missing_players`).
- **Predicción**: `poisson_prediction` se calcula al vuelo en el detalle del partido
  y en el calendario solo para partidos `scheduled`; no se persiste. Usa
  `PREDICTION_HOME_ADVANTAGE = 30.0`, mientras `HOME_ADVANTAGE = 60.0` se mantiene
  para `calculate_elo`.
- **Elo inicial y aleatorización**: `random_team_elo` (±50 sobre 1500) y
  `random_player_elo` (±100 sobre 1500) se usan en todas las vías de creación;
  `initial_elo` se rellena con backfill al migrar y `calculate_elo` parte de él.
  Iniciar/reiniciar ya no asigna 1500; **Aleatorizar Elo** solo actúa en borrador.
- **Simulación**: `simulate_match_score` y `simulate_match_events` en `football.py`;
  `_simulate_match_in_transaction` orquesta alineaciones, eventos, bajo mínimo y
  incomparecencia dentro de la transacción del POST. Partido `live` reinicia desde
  cero; temporada simula `scheduled`/`live` en orden y recalcula Elo una vez.
- **Archivo histórico**: `_archive_league` construye el snapshot JSON con
  `_archive_json_default` (Decimal/datetime) y lo inserta en `season_archives`; se
  llama al finalizar liga y al finalizar una simulación de temporada en la misma
  transacción.

## Variables de entorno

| Variable | Uso |
|----------|-----|
| `DB_HOST` | Host MySQL |
| `DB_PORT` | Puerto MySQL (por defecto 3306) |
| `DB_USER` | Usuario MySQL |
| `DB_PASSWORD` | Contraseña MySQL (**secreto**) |
| `DB_NAME` | Nombre de la base de datos |
| `DB_ENGINE` | `mysql` (predeterminado) o `sqlite` |
| `SQLITE_PATH` | Ruta del archivo SQLite (predeterminado `instance/app.sqlite3`) |
| `SECRET_KEY` | Firma de sesiones/flash (**secreto**) |
| `URL_PREFIX` | Prefijo de URL (actualmente `/raul`) |

En local se copian desde `.env.example` a un `.env` (ignorado por Git).

En producción, el sitio `1117373` no tiene variables en el panel: la app las carga
desde **`~/raul/.env`** (`chmod 600`, no versionado). `db.py` carga ese fichero con
ruta explícita (`Path(__file__).with_name(".env")`) y **exige** `DB_HOST`,
`DB_USER`, `DB_PASSWORD` y `DB_NAME`; si falta alguna, lanza un error claro en el
log de uWSGI. Como alternativa puede usarse el panel (Web → Sites → Environment
variables).

En PythonAnywhere se puede usar `DB_ENGINE=sqlite` y `SQLITE_PATH=instance/app.sqlite3`;
no se requieren credenciales ni aprovisionar MySQL. SQLite está disponible en las
cuentas gratuitas. Las cuentas gratuitas nuevas desde enero de 2026 no incluyen
MySQL según [las características de cuentas gratuitas de PythonAnywhere](https://help.pythonanywhere.com/pages/FreeAccountsFeatures).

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
flask --app manage init-db
flask --app manage create-admin
flask --app __init__ run
```

Abrir `http://127.0.0.1:5000/raul/`.

- `flask --app manage init-db`: crea o migra el esquema de forma idempotente.
- `flask --app manage create-admin`: crea o promociona un admin (contraseña mínimo 8).
- `flask --app manage backup-db`: copia con `mysqldump` en `backups/`.
- `python -m unittest discover -s tests -v`: ejecuta las pruebas de `football.py`.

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

Resultado del despliegue de la liga completa (2026-12-17):

- Commit desplegado: `c998c93` (`feat: implementa liga completa con roles, partidos,
  sanciones y Elo`), subido a `origin/develop` y a `deploy/develop`.
- Copia de seguridad previa: `/home/practicaredes2026/backups/pre-liga-2026-12-17-213415.sql`
  (4 tablas del esquema anterior, `chmod 600`).
- Migración idempotente aplicada: tablas `leagues`, `teams`, `players`, `users`,
  `matches`, `match_lineups` y `match_events`; columnas nuevas verificadas en todas.
- Datos existentes conservados: 4 usuarios `user`, 1 liga en `draft`, 1 equipo
  inscrito y 2 jugadores activos; todavía no hay ningún admin.
- Comprobación HTTP: `/raul/`, `/raul/ligas` y `/raul/login` responden 200;
  `/raul/admin` responde 302 (redirección a login sin sesión).
- El hook registró `ERROR: restart devolvio HTTP 401` al llamar a la API de
  Alwaysdata; el token de `~/.deploy.env` debe renovarse. Aun así uWSGI se reinició
  esa misma noche y la app nueva quedó sirviendo con el esquema migrado.

Resultado del despliegue de equipos sin dueño, objetivo y autocompletado (2026-12-17):

- Commit desplegado: `efa1a18` (`feat: añade equipos sin dueño, completar liga y
  autocompletado`), subido a `origin/develop` y a `deploy/develop`.
- Copia de seguridad previa: `/home/practicaredes2026/backups/pre-ampliacion-2026-12-17-220712.sql`
  (7 tablas, 18K, `chmod 600`). Se eliminó el intento vacío
  `pre-ampliacion-2026-12-17-220707.sql`.
- Migración idempotente aplicada con `init_db()`: `leagues.team_target`
  `smallint(5) unsigned NULL`, `teams.user_id` nullable y `fk_team_user` con
  `DELETE_RULE = SET NULL`. Datos conservados (1 liga, 3 equipos, 75 jugadores y
  3 usuarios; comprobaciones posteriores confirman **1 admin y 2 usuarios `user`**).
- El hook volvió a registrar `ERROR: restart devolvio HTTP 401`; el reinicio se hizo
  manualmente desde el panel de Alwaysdata (SIGHUP a las 22:11:54, worker nuevo
  `3803544`).
- Comprobación HTTP con el código nuevo: `/raul/`, `/raul/ligas` y `/raul/login`
  responden 200; `GET /raul/ligas/1/completar` responde 405 (ruta solo POST ya
  cargada). Pendiente renovar `API_TOKEN` en `~/.deploy.env` para automatizar el
  reinicio.

Resultado del despliegue de simulación, Elo aleatorio e historial (2026-12-17):

- Commit desplegado: `312bacd` (`feat: añade simulación, Elo aleatorio e historial de
  temporadas`), subido a `origin/develop` y `deploy/develop`.
- Copia de seguridad previa: `/home/practicaredes2026/backups/app-web-redes-20261217-224110.sql`
  (60 KB, `chmod 600`).
- Migración idempotente aplicada con `flask --app manage init-db`: columnas
  `teams.initial_elo` y `players.initial_elo` (`decimal(8,2) NOT NULL`) con backfill
  `initial_elo = elo` en 25 equipos y 625 jugadores; tabla `season_archives` creada.
- Datos conservados: 1 admin, 2 usuarios `user`, 2 ligas (1 `active`, 1 `draft`) y 0
  archivos previos.
- Validación por SSH dentro de una transacción con rollback: simulación del partido
  2 (`finished`, 1-1, 22 alineaciones y 2 eventos), archivo de la liga 1 (snapshot
  JSON de 53 KB con claves `version/league/standings/teams/players/discipline/rounds`,
  6 jornadas, 3 equipos y 75 jugadores) y render de `history_detail.html`; rollback
  confirmado (`season_archives` sigue en 0).
- El hook volvió a registrar `ERROR: restart devolvio HTTP 401` (`Invalid token`); el
  reinicio se completó manualmente desde el panel de Alwaysdata (worker nuevo
  `3840612`).
- Comprobación HTTP con el código nuevo: `/raul/`, `/raul/historial` y `/raul/ligas`
  responden 200; GET a `/raul/ligas/2/aleatorizar-elo`, `/raul/ligas/1/simular` y
  `/raul/partidos/2/simular` responde 405 (rutas POST cargadas). `API_TOKEN`
  renovado en `~/.deploy.env`: autenticación API (200), reinicio del sitio (204) y
  web (200) verificados; el hook vuelve a reiniciar automáticamente.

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
- **Restart falla (≠204)** → token caducado/incorrecto o Site ID erróneo. Ocurrió
  HTTP 401 el 2026-12-17; renovar `API_TOKEN` en `~/.deploy.env`.
- **Error al importar la app** → revisar log de uWSGI y variables de entorno del
  panel (BD).
- **`Access denied for user 'raul'... (using password: NO)`** → el sitio usaba los
  valores por defecto antiguos porque faltaba `~/raul/.env`. Ya corregido; si
  reaparece, revisar `~/raul/.env` y reiniciar.

## Decisiones tomadas

- **2026-12-17 — Simulación, Elo aleatorio e historial:** Elo inicial aleatorio al
  crear equipos (±50) y jugadores (±100) con `initial_elo` persistido; iniciar y
  reiniciar conservan Elo; **Aleatorizar Elo** solo en borrador para todos los
  equipos y jugadores activos; sin edición manual de Elo. `calculate_elo` parte de
  `initial_elo`; localía 30 en predicción/simulación y 60 en recálculo de Elo.
  Simulación completa y transaccional de partido (programado reutiliza alineaciones
  válidas; en juego reinicia desde cero) y de temporada activa (pendientes en orden,
  Elo una vez, finaliza). Historial permanente en `season_archives` con snapshot
  JSON completo, archivado al finalizar/simular y visible en `/historial`; sobrevive
  a reinicio/eliminación de la liga. Implementado con 37 pruebas en verde y
  desplegado en Alwaysdata el 2026-12-17 (commit `312bacd`).
- **2026-12-17 — Plan funcional cerrado e implementado:** se acuerda y desarrolla
  una liga con admin global, entrenadores y usuarios de solo lectura; plantillas de
  máximo 25 jugadores y 3 porteros; generador de 23 de campo + 2 porteros; dorsales
  1/13/25 para porteros y 2–25 para campo; inscripción con mínimo 13 activos y 1–3
  porteros; exclusión sin borrado ni partidos para equipos incompletos; altas/bajas
  durante la liga conservando historial; alineaciones de 11 (10+portero), 7–10 si
  no hay más y 3-0 si hay menos de 7 o se baja de 7 durante el partido; sanciones
  por 5 amarillas, doble amarilla y roja; Elo de equipo y jugador; predicción local
  Elo+Poisson sin snapshots; 3-0 administrativos sin Elo; CSRF y primer admin por
  `manage.py create-admin`. Detalle completo en “Plan acordado (2026-12-17)”.
  Desplegado en Alwaysdata el 2026-12-17 (commit `c998c93`) con copia previa de la
  BD y migración verificada; pendiente renovar el `API_TOKEN` del hook.
- **2026-12-17 — Equipos sin dueño, objetivo y autocompletado:** se añaden equipos
  con entrenador opcional que sobreviven al borrado del usuario (`ON DELETE SET
  NULL`), objetivo de liga 2–64 con **Completar liga** (equipos `Equipo N` con 23
  campo + 2 porteros) y autocompletado de alineaciones por Elo y portero real. La
  eliminación de usuario ya no borra sus equipos. Implementado, verificado con 31
  pruebas unitarias y desplegado en Alwaysdata el 2026-12-17 (commit `efa1a18`) con
  copia previa de la BD, migración verificada y reinicio manual desde el panel
  (el hook devolvió HTTP 401 por `API_TOKEN` caducado).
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
- **Migraciones (implementado):** sin Alembic; `init_db()` crea tablas y aplica
  migraciones idempotentes con `information_schema` para columnas y FKs. Antes de
  migrar en producción conviene ejecutar `flask --app manage backup-db`.
- **Seguridad (implementado):** CSRF en todos los POST, roles admin/entrenador/
  usuario de solo lectura, borrados con POST + confirmación y comprobación de
  permisos en servidor. No se han activado flags `Secure` de cookies porque el sitio
  no fuerza HTTPS; pendiente si se activa Force HTTPS.
- **Jugadores (implementado):** `is_goalkeeper`, dorsales 1/13/25 para porteros y
  2–25 para campo, máximo 25 jugadores y 3 porteros, altas/bajas con historial y
  generador de plantilla (`generate_missing_players`).
- **Equipos sin dueño y objetivo (implementado):** entrenador opcional; borrar un
  usuario deja sus equipos con `user_id NULL`; objetivo de liga editable en borrador
  con creación automática de equipos y plantillas.
- **Autocompletado (implementado):** portero real y jugadores de mayor Elo, capitán
  de mayor Elo, respetando las reglas de 11/7–10 y las sanciones.

## Historial de cambios

Resumen; el detalle está en `CHANGELOG.md`.

- **2026-12-17:** simulación de partido/temporada, Elo inicial aleatorio con
  **Aleatorizar Elo** en borrador, localía 30 en predicción, `initial_elo` y
  `season_archives` con historial permanente `/historial`; 37 pruebas en verde.
  **Desplegado** en Alwaysdata (commit `312bacd`) con copia previa de la BD,
  migración verificada y reinicio manual desde el panel por HTTP 401 del hook.
- **2026-12-17:** equipos sin dueño, objetivo de equipos 2–64 con **Completar liga**
  (plantillas 23 campo + 2 porteros) y autocompletado de alineaciones por Elo/portero
  real; `teams.user_id` nullable con `ON DELETE SET NULL`; 31 pruebas en verde.
  **Desplegado** en Alwaysdata (commit `efa1a18`) con copia previa de la BD y
  migración verificada; reinicio manual desde el panel por HTTP 401 del hook.
- **2026-12-17:** plan funcional cerrado e **implementado y desplegado** (commit
  `c998c93`): admin global, entrenadores, plantillas de 25, generador, calendario
  doble vuelta, partidos, alineaciones, eventos, sanciones, Elo, predicción local,
  CSRF, `manage.py`, nuevas plantillas/estilos y pruebas de `football.py`. Migración
  aplicada en la BD real con copia previa; pendiente crear admin y prueba manual.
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

Estado (2026-12-17): ampliación de simulación, Elo aleatorio e historial
implementada con 37 pruebas unitarias en verde y **desplegada** en producción
(commit `312bacd`, push a `origin/develop` y `deploy/develop`). En producción están
desplegados `c998c93`, `efa1a18` y `312bacd`; la BD real tiene **1 admin y 2 usuarios
`user`** (la documentación antigua decía 3 usuarios y ningún admin).

Próximos pasos:

1. Opcional: probar con sesión admin los botones **Aleatorizar Elo**, **Simular
   partido** y **Simular temporada** en la interfaz (los helpers de simulación,
   archivado y render ya se validaron con rollback).
2. Adaptación/documentación de PythonAnywhere implementada: SQLite como opción para
   cuentas gratuitas sin MySQL, creación automática del archivo y esquema, y guía
   `PYTHONANYWHERE.md`. Pendiente opcional: `DEFENSA.md`.

`API_TOKEN` renovado el 2026-12-17; reinicio por API verificado con HTTP 204 y hook
de despliegue restablecido.

## Seguridad

- **Autenticación:** registro + login con sesión firmada (`SECRET_KEY`); contraseñas
  con hash de Werkzeug.
- **Autorización:** admin global (`users.role = 'admin'`), entrenador
  (`teams.user_id`) para su plantilla y usuarios de solo lectura; los equipos sin
  dueño solo los gestiona un admin. Permisos comprobados en servidor con
  `admin_required` y `_require_team_manager`.
- **CSRF:** token en sesión y campo oculto en todos los formularios POST; POST sin
  token o con token inválido devuelve 400.
- **Borrados:** siempre por POST con confirmación en el navegador; el admin no puede
  eliminarse ni degradar al último admin.
- **Secretos:** `DB_PASSWORD`, `SECRET_KEY` y `API_TOKEN` no se versionan.
  `API_TOKEN` vive en `~/.deploy.env` (600); las credenciales de BD y `SECRET_KEY`
  en `~/raul/.env` (600) del servidor. `.env` está en `.gitignore`.
- **SSH:** clave dedicada sin passphrase para automatizar el push; puede protegerse
  con passphrase + `ssh-agent` si se quiere más seguridad.
- **Pendiente:** activar Force HTTPS y cookies `Secure` en producción cuando el
  sitio lo permita; añadir rate limiting al login si se despliega públicamente.
