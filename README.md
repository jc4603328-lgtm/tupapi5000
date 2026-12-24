# tupapi5000

Panel y API en español para tareas, usuarios, productos, ventas e ideas. Incluye SQLite, permisos por rol, pruebas y configuración de Docker y GitHub Actions.

## Iniciar en Windows

En PowerShell, desde esta carpeta, define una contraseña de administrador de al menos 12 caracteres y ejecuta:

```powershell
$env:API_ADMIN_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Contraseña inicial de admin' -AsSecureString)).Password
python app.py
```

Abre http://127.0.0.1:8000 e inicia sesión como **admin**. La contraseña solo se usa al crear la base de datos. Después de cerrar el servidor, elimina la variable con `Remove-Item Env:API_ADMIN_PASSWORD`. Puedes cambiar la ubicación de la base con `API_DB`.

## Usar el panel

Crea usuarios y productos desde la cuenta administradora. Los usuarios pueden gestionar sus tareas e ideas y registrar ventas. Una venta descuenta existencias y guarda el precio vigente. Cancelarla como administrador repone las unidades. El sistema registra ventas, sin procesar pagos.

En «Escribe tu idea» prueba:

- Crea una tarea llamar al cliente
- Crea producto Café precio 3.50 stock 10
- Vende 2 producto 1
- Muestra mis tareas
- Idea: organizar entregas por zona

El intérprete usa reglas locales para reconocer estos patrones. Las demás ideas se proponen para guardar como notas clasificadas. Revisa y confirma cada propuesta. No interpreta cualquier petición ni utiliza un modelo de IA externo. Evita escribir contraseñas en ideas.

## API

`GET /health` y `POST /login` son públicos. Envía JSON con `username` y `password` al iniciar sesión. Usa el token devuelto en `Authorization: Bearer TOKEN`.

- `POST /logout` invalida la sesión.
- `GET, POST /tasks`, `/ideas`, `/products`, `/users` permiten listar y crear según el rol.
- `GET, PATCH /RECURSO/ID` consulta o actualiza. `DELETE` está disponible para tareas e ideas propias.
- `GET, POST /orders` lista o registra ventas. Enviar `{"items":[{"product_id":1,"quantity":2}]}`.
- `POST /orders/ID/cancel` cancela una venta como administrador.
- `POST /interpret` recibe `{"text":"Crea una tarea llamar"}` y devuelve una propuesta sin ejecutarla.

## Pruebas y despliegue

Ejecuta `python -m unittest discover -v`. GitHub Actions ejecuta las pruebas en cada push y PR.

Para preparar una imagen:

```sh
docker build -t tupapi5000 .
docker run --rm -p 127.0.0.1:8000:8000 -v tupapi-data:/data -e API_ADMIN_PASSWORD tupapi5000
```

Define `API_ADMIN_PASSWORD` en el entorno antes del primer arranque. Para acceso público configura HTTPS mediante un proxy, almacenamiento persistente, copias de seguridad y gestión segura de secretos. El servidor incluido en `python app.py` es para desarrollo. El contenedor usa Gunicorn. No se ha contratado alojamiento ni desplegado un servicio público.
