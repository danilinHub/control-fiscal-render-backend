# Backend para Render

Este paquete deja el backend del sistema en una carpeta independiente y lista para desplegar como servicio web en Render.

## Qué incluye

- `app/`: codigo de la aplicacion FastAPI
- `scripts/`: scripts utiles del sistema
- `sql/`: catalogos minimos
- `pyproject.toml`: dependencias del backend
- `start-render.sh`: arranque compatible con Render
- `render.yaml`: blueprint base
- `.env.render.example`: variables de entorno de referencia

## Qué no incluye

- pruebas automatizadas
- respaldos locales
- archivos `.env` reales
- configuraciones de Linux con `systemd` y `nginx`

## Despliegue recomendado en Render

1. Crea un nuevo `Web Service`.
2. Sube esta carpeta como repo propio o usa `Root Directory = render-backend` si la dejas dentro del mismo repositorio.
3. Usa estos valores:
   - `Build Command`: `pip install --upgrade pip && pip install .`
   - `Start Command`: `bash start-render.sh`
   - `Health Check Path`: `/api/v1/health`
4. Carga las variables de entorno usando `.env.render.example` como guia.

## Variables importantes

Debes configurar al menos estas variables:

- `DATABASE_URL`
- `SESSION_SECRET`
- `APP_PUBLIC_BASE_URL`
- `TRUSTED_HOSTS`

Variables recomendadas para una primera subida:

- `APP_ENV=production`
- `AUTO_CREATE_TABLES=true`
- `ENABLE_BACKGROUND_SCHEDULERS=false`
- `SESSION_HTTPS_ONLY=true`

## Nota importante sobre la base de datos

Este backend sigue usando `MySQL`, por lo tanto Render necesita que la aplicacion pueda conectarse a una base MySQL accesible desde internet.

Ejemplo:

```env
DATABASE_URL=mysql+pymysql://usuario:clave@host-publico:3306/control_fiscal
```

## Generar de nuevo la carpeta separada

Desde la raiz del proyecto:

```bash
bash backend/scripts/export_render_bundle.sh
```

Si ya existe la carpeta y quieres reemplazarla:

```bash
bash backend/scripts/export_render_bundle.sh --force
```
