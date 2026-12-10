# Changelog

Todos los cambios relevantes de este proyecto se documentan aquí.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/).

## [Unreleased]

### Added
- Ruta de salud `/healthz` (propuesta).
- Protección CSRF con Flask-WTF (propuesto).

### Changed
- Manejo de errores de BD: log en servidor y mensaje genérico al usuario (pendiente).

### Fixed
- Endurecer configuración de sesiones (cookies `HTTPONLY`, `SAMESITE`, `SECURE`) (pendiente).
- `SECRET_KEY` obligatoria desde entorno (pendiente).
- Fijar versiones exactas en `requirements.txt` (pendiente).
- Corregir `.env.example` con la cuenta real de Alwaysdata (pendiente).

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
