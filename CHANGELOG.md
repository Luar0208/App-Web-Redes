# Changelog

Todos los cambios relevantes de este proyecto se documentan aquí.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/).

## [Unreleased]

### Planned
- Editar y eliminar ligas/equipos con permisos de dueño.
- Partidos, calendario y clasificación.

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
