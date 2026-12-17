# Changelog

Todos los cambios relevantes de este proyecto se documentan aquí.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/).

## [2026-12-17] — Simulación, Elo aleatorio e historial de temporadas

### Added
- Elo inicial aleatorio al crear equipos (1450–1550) y jugadores (1400–1600), con
  columnas `teams.initial_elo` y `players.initial_elo` (migración con backfill desde
  el Elo existente).
- Botón y ruta `POST /ligas/<id>/aleatorizar-elo` (solo admin y liga en borrador)
  para regenerar Elo actual e inicial de todos los equipos y jugadores activos.
- Simulación pura Elo+Poisson en `football.py` para marcador y eventos (goles,
  asistencias, amarillas, rojas directas y doble amarilla), con parada al bajar de
  7 jugadores.
- `POST /partidos/<id>/simular` (admin): simula un partido programado reutilizando
  alineaciones válidas o autocompletando; si está en juego reinicia desde cero.
- `POST /ligas/<id>/simular` (admin): simula todos los pendientes en orden de
  calendario, recalcula Elo una vez, finaliza la liga y la archiva en una única
  transacción con rollback completo.
- Tabla `season_archives` con instantánea JSON completa (liga, clasificación,
  equipos y Elo inicial/final, jugadores y Elo, sanciones, calendario, alineaciones
  y eventos). Archivado automático al finalizar o simular una temporada, permanente
  ante reinicio o eliminación de la liga original (`source_league_id ON DELETE SET
  NULL`).
- Vistas públicas de solo lectura `GET /historial` y `GET /historial/<id>` con
  plantillas `history_list.html` y `history_detail.html` y enlace en navegación.
- Botones **Simular partido**, **Simular desde cero**, **Simular temporada** y
  **Aleatorizar Elo** con confirmación y CSRF.
- 6 pruebas unitarias nuevas (37 en total): rangos y determinismo del Elo aleatorio,
  bases iniciales en `calculate_elo`, localía 30 en predicción, marcador y eventos
  simulados, y parada al bajar de 7.

### Changed
- `calculate_elo` parte de `initial_elo` en lugar de 1500 fijo; el recálculo de Elo
  mantiene la ventaja de localía de 60.
- `poisson_prediction` y la simulación usan
  `PREDICTION_HOME_ADVANTAGE = 30.0`.
- Iniciar o reiniciar la liga ya no sobrescribe el Elo con 1500; se conservan los
  valores. La creación de equipos/jugadores (manual, generador y **Completar liga**)
  asigna Elo aleatorio actual e inicial. El admin sigue sin poder editar Elo a mano.
- `README.md`, `context.md` y estilos de historial actualizados.

### Deployment
- Desplegado en Alwaysdata el 2026-12-17 (commit `312bacd`) con copia previa
  `/home/practicaredes2026/backups/app-web-redes-20261217-224110.sql` (`chmod 600`).
- Migración verificada: `teams.initial_elo` y `players.initial_elo` creadas con
  backfill (`initial_elo = elo` en 25 equipos y 625 jugadores) y tabla
  `season_archives` creada. Datos conservados: 1 admin, 2 usuarios `user` y 2 ligas.
- Simulación y archivado probados por SSH dentro de una transacción con rollback
  (partido simulado, 22 alineaciones, eventos, snapshot JSON de 53 KB y render del
  detalle); sin cambios persistidos.
- El hook devolvió `HTTP 401` (`Invalid token`); el reinicio se completó manualmente
  desde el panel de Alwaysdata (worker nuevo `3840612`). Verificado en producción:
  `/raul/`, `/raul/historial` y `/raul/ligas` responden 200, y las rutas POST de
  aleatorizar/simular responden 405 a GET.
- `API_TOKEN` renovado en `~/.deploy.env`; autenticación API y reinicio del sitio
  verificados con HTTP `200`/`204`, quedando restablecido el reinicio automático del
  hook.

## [2026-12-17] — Equipos sin dueño, objetivo y autocompletado

### Added
- Equipos sin dueño (`teams.user_id NULL`), gestionables solo por admin y con
  plantilla, historial, Elo y partidos conservados.
- Objetivo opcional de equipos por liga (2–64), botón **Completar liga** y creación
  automática de los equipos faltantes como `Equipo N` con 23 jugadores de campo y
  2 porteros.
- Autocompletado de alineaciones en cada partido, con portero real de mayor Elo,
  jugadores de campo por Elo, capitán y guardado directo previa confirmación.
- Pruebas de autocompletado y de generación de nombres de equipo sin colisiones.

### Changed
- `teams.user_id` pasa a nullable y `fk_team_user` a `ON DELETE SET NULL`; eliminar
  un usuario deja sus equipos sin dueño en vez de borrarlos.
- El entrenador es opcional al crear o editar equipos.
- El objetivo de equipos solo se edita en borrador y no puede quedar por debajo de
  los equipos existentes.
- `README.md`, `context.md` y pruebas actualizados.

### Deployment
- Desplegado en Alwaysdata el 2026-12-17 (commit `efa1a18`) con copia previa
  `~/backups/pre-ampliacion-2026-12-17-220712.sql` y migración verificada
  (`leagues.team_target`, `teams.user_id` nullable y `fk_team_user` con `SET NULL`).
- El hook devolvió HTTP 401 por `API_TOKEN` caducado; el reinicio se completó
  manualmente desde el panel de Alwaysdata.

### Planned
- Opcional: guía de despliegue en PythonAnywhere y `DEFENSA.md`.

## [2026-12-17] — Liga completa con roles, partidos, sanciones y Elo

### Added
- Rol `admin` global y gestión de usuarios/roles (`/admin`, `/admin/usuarios`).
- Entrenadores por equipo (`teams.user_id`) y permisos de solo lectura para el resto.
- Plantillas de máximo 25 jugadores y 3 porteros; dorsales 1/13/25 para porteros y
  2–25 para campo; edición y baja con historial (`team_id NULL`, `active=0`,
  `left_at`); generador de 23 de campo + 2 porteros.
- Ligas en estado borrador/activa/finalizada; iniciar, reiniciar, finalizar y
  eliminar; exclusión de equipos incompletos sin borrado ni partidos.
- Calendario doble vuelta por método del círculo, con descanso si hay equipos impares.
- Partidos, alineaciones con portero designado y capitán, regla de mínimo 7, 3-0
  administrativos por incomparecencia o por bajar de 7 durante el partido.
- Eventos de partido (goles, asistencias, amarillas, rojas), doble amarilla,
  sanciones acumulativas y tabla de sanciones.
- Clasificación, Elo de equipo y jugador con recálculo, y predicción local
  Elo+Poisson sin snapshots.
- `manage.py` con `init-db`, `create-admin` y `backup-db`.
- CSRF en todos los POST, migraciones idempotentes con `information_schema` y FKs
  de `users` con `ON DELETE CASCADE`.
- Plantillas nuevas y estilos responsive; pruebas unitarias en `tests/test_football.py`.

### Changed
- El registro crea usuarios con rol `user`; el primer admin se crea por consola.
- Crear ligas y equipos pasa a ser exclusivo del admin.
- `db.py` exige las variables de entorno y devuelve éxito/fracaso en `init_db()`.
- `context.md` y `README.md` actualizados al estado implementado.

## [2026-12-11]

### Added
- Modelo de datos de ligas, equipos y jugadores (`leagues`, `teams`, `players`).
- Rutas y plantillas para listar/crear ligas y ver su detalle.
- Creación de un equipo por usuario y liga, con nombre único por liga.
- Gestión de jugadores: añadir y quitar (nombre + dorsal obligatorio, dorsal
  único por equipo, 1–99).
- Panel "Mis equipos" con los equipos del usuario y su liga.
- Autorización: solo el capitán puede modificar su equipo.

### Changed
- La portada redirige a `/ligas` cuando hay sesión iniciada.
- Navegación actualizada a Ligas / Mis equipos / Registro / Iniciar sesión.
- Alcance de seguridad reducido a autenticación y autorización.

## [2026-12-10]

### Added
- `context.md` con estado, decisiones y despliegue.
- `README.md` con instalación, variables y despliegue.
- `CHANGELOG.md`.

### Removed
- Carpeta `venv` del servidor de Alwaysdata por estar sin uso; se mantiene `env`,
  que es el entorno que ejecuta el sitio.

## [2026-12-07]

### Added
- Inicio y cierre de sesión.
- Panel protegido con `login_required` y sesiones firmadas.

## [2026-12-06]

### Added
- Soporte del prefijo de URL `/raul` mediante `PrefixMiddleware`.
- Registro de usuarios y creación de la tabla `users` en MySQL.
- Commit inicial del proyecto.
