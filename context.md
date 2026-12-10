# Contexto del proyecto — App-Web-Redes

Documento de continuidad: estado actual, decisiones y despliegue. Para instrucciones
de uso/instalación ver `README.md`; para el historial ver `CHANGELOG.md`.

> No incluir secretos (contraseñas, `SECRET_KEY`, credenciales de BD) en este archivo.

## Resumen

Aplicación web educativa hecha con **Flask** que permite registro de usuarios,
inicio/cierre de sesión y un panel protegido. Los usuarios se guardan en una base
de datos **MySQL de Alwaysdata**. La app se sirve bajo el prefijo de URL `/raul`
mediante un middleware WSGI propio.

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
├── __init__.py        # Aplicación Flask, rutas, PrefixMiddleware, login_required
├── db.py              # Conexión MySQL (get_db) e init_db (crea tabla users)
├── requirements.txt   # Dependencias
├── .env.example       # Plantilla de variables de entorno (sin secretos reales)
├── templates/
│   ├── base.html      # Layout + navegación + mensajes flash
│   ├── index.html     # Formulario de registro
│   ├── login.html     # Formulario de inicio de sesión
│   └── panel.html     # Panel protegido
└── static/
    └── style.css      # Estilos
```

## Rutas

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET  | `/`        | Formulario de registro |
| POST | `/registro`| Crea usuario (valida y hashea contraseña) |
| GET/POST | `/login` | Inicio de sesión |
| GET  | `/logout`  | Cierra sesión |
| GET  | `/panel`   | Panel protegido (`login_required`) |

Con el prefijo activo, todas cuelgan de `/raul` (p. ej. `/raul/login`).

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

## Historial de cambios

Resumen; el detalle está en `CHANGELOG.md`.

- **2026-12-10:** documentación (`context.md`, `README.md`, `CHANGELOG.md`);
  eliminación de `venv` en el servidor.
- **2026-12-07:** login, logout y panel protegido con sesiones.
- **2026-12-06:** soporte de prefijo `/raul`; registro de usuarios y base de datos.
- **2026-12-06:** commit inicial.

## Pendientes / roadmap

1. Manejo de errores de BD: log en servidor y mensaje genérico al usuario
   (hoy se filtra `{exc}` en los mensajes flash).
2. `SECRET_KEY` obligatoria desde entorno (quitar el default débil).
3. Cookies de sesión seguras: `HTTPONLY`, `SAMESITE=Lax`, `SECURE` en producción.
4. Fijar versiones exactas en `requirements.txt`.
5. Corregir `.env.example` (host/usuario/nombre de BD de la cuenta real).
6. Considerar CSRF (Flask-WTF) y una ruta `/healthz`.
7. Desplegar desde la rama `main` (hoy se trabaja en `develop`).

## Notas de seguridad

- Nunca commitear `.env` ni credenciales.
- No mostrar excepciones internas al usuario final.
- Usar HTTPS (activar *Force HTTPS* en Alwaysdata).
- Mantener contraseñas hasheadas (ya implementado).
