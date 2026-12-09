# Iteración 2 — Plan: módulo de autenticación y autorización reutilizable

## Objetivo

1. Que solo los usuarios registrados accedan a la web.
2. Que haya por lo menos dos o más roles con permisos distintos y que este módulo pueda ayudar a cualquier aplicación a administrar esos roles y los permisos de cada uno:

```bash
  # NOTA
  ## Estos roles estan enfocados en la web esta de descarga de publicaciones desde fuentes como la hemeroteca digital. La intención es que este módulo permita conectarse y funcionar con cualquier otra aplicacion.
   - **Administrador:** gestiona fuentes, edita o borra contenido del catálogo y da de alta, modifica o
     elimina usuarios.
   - **Lector:** consulta y descarga sobre las fuentes existentes. Puede sumar descargas, pero no borrar ni editar.
   - **Otras:** puede haber la cantidad de roles necesarios para administrar cada aplicación.
```


3. Que el módulo sea **independiente de la hemeroteca**, para conectarlo de forma simple a cualquier otra aplicación web, esté escrita en Python o no.

## Idea central: un servicio aparte con un contrato estándar

```
                     ┌───────────────────────────┐
   navegador ──────▶ │ proxy (Caddy, HTTPS)      │
                     │  /auth/*  → servicio auth │
                     │  /*       → hemeroteca    │
                     └───────────┬───────────────┘
            ┌────────────────────┴───────────────────┐
   ┌────────▼────────┐                     ┌─────────▼─────────┐
   │ edm-auth        │  clave pública      │ hemeroteca (u otra│
   │ usuarios, roles,│ ──(JWKS)──────────▶ │ app): verifica el │
   │ login, tokens   │                     │ token y permisos  │
   └────────┬────────┘                     └───────────────────┘
       PostgreSQL (base propia)
```

- El **servicio de autenticación** (`edm-auth`) es lo único que conoce las contraseñas. Hace el login y emite tokens firmados.
- Cada **aplicación** verifica el token por su cuenta con la clave pública del servicio (JWKS). No necesita consultarlo en cada pedido y alcanza con una librería JWT del lenguaje que sea.
- Las aplicaciones **chequean permisos, no roles** (`descargas:crear`, no "es lector"). Así un rol se puede rearmar sin tocar el código de la aplicación.
- El contrato (claims del token, cookies, endpoints) se basa en estándares: JWT RS256, JWKS y Argon2id para las contraseñas. Si más adelante se quiere pasar a un proveedor como Keycloak, las aplicaciones no cambian: solo hay que emitir los mismos claims.

## Roles y permisos

Cada aplicación declara sus permisos en un manifiesto que el servicio carga. Los roles se definen
por aplicación, y un usuario puede tener roles distintos en cada una.

```yaml
# hemeroteca/permisos.yaml
aplicacion: hemeroteca
permisos:
  catalogo:leer:          Consultar el catálogo, las existencias y las fuentes
  descargas:crear:        Pedir descargas (puede vincular una publicación nueva al catálogo)
  descargas:leer:         Ver la cola de descargas
  descargas:cancelar:     Cancelar trabajos de descarga
  fuentes:administrar:    Vincular, editar o desvincular publicaciones y fuentes, y activar o desactivar fuentes
  catalogo:editar:        Renombrar publicaciones, corregir datos y sincronizar el disco
  catalogo:borrar:        Mandar ejemplares o publicaciones a la papelera, o restaurarlos
roles:
  lector: [catalogo:leer, descargas:crear, descargas:leer]
  admin:  ["*"]
```

La gestión de usuarios no es un permiso de la hemeroteca sino del propio servicio:
`usuarios:administrar` está en la aplicación `edm-auth`. Por defecto, el rol `admin` de una
aplicación no administra usuarios; eso se asigna aparte.

### Matriz sobre la API actual de la hemeroteca

| Endpoint | Permiso |
|---|---|
| `GET /api/status` | público |
| `GET /api/consulta`, `GET /api/publicaciones[/…]`, incluidas `existencias` | `catalogo:leer` |
| `GET /api/fuentes`, `GET /api/fuentes/{f}/buscar`, `GET …/publicaciones/{id}/anios` | `catalogo:leer` |
| `GET …/publicaciones/{id}/anios/{anio}` ⚠ | `catalogo:leer` (ver ajuste 1) |
| `POST /api/descargas` | `descargas:crear` |
| `GET /api/descargas[/{id}]` | `descargas:leer` |
| `POST /api/catalogo/sincronizar` | `catalogo:editar` |
| *nuevos:* `DELETE/PATCH` de publicaciones y ejemplares, papelera | `catalogo:editar` / `catalogo:borrar` |
| *nuevos:* `POST/PATCH/DELETE` de vínculos de fuentes | `fuentes:administrar` |
| *nuevo:* `POST /api/descargas/{id}/cancelar` | `descargas:cancelar` |
| `GET /api/publicaciones/{slug}/ejemplares` | `catalogo:leer` |
| `PUT /api/publicaciones/{slug}/ejemplares/{fecha}` (Digitalizador) | `ejemplares:subir` |

**Carga desde el Digitalizador (2.3.0):** hoy se protege con una clave compartida (`CLAVE_CARGA`), en la
dependencia `requiere_clave_carga` de `app/routers/ejemplares.py`. Con el módulo, esa dependencia pasa a pedir
el permiso `ejemplares:subir`, que tendrían los dos roles: subir suma, no borra ni pisa. La app de escritorio
no puede guardar una cookie de navegador: usaría un **token de API personal** (fase 7, que sube de prioridad)
o un token de servicio, en el mismo header `Authorization: Bearer`, así el Digitalizador no cambia.

**Ajustes necesarios en la hemeroteca:**

1. Hoy el `GET` del listado de fascículos remotos **vincula** la publicación al catálogo, es decir,
   escribe en un `GET`. Eso pasa a hacerse solo al crear una descarga (`POST /api/descargas`), y el
   `GET` queda de solo lectura.
2. Los trabajos de descarga registran **quién los pidió**: `solicitado_por` con el `sub` del usuario.
3. Se agrega una **auditoría** de acciones administrativas (quién, qué, cuándo y el valor anterior).
4. Borrar no es inmediato. Un ejemplar borrado va a la **papelera**: se marca en la base y el archivo
   se mueve a `download/.papelera/`. Un administrador lo puede restaurar o vaciar. Así un error no
   borra un PDF de 10 MB que costó bajar.
5. "Agregar fuentes", para un administrador, significa vincular publicaciones con una fuente ya
   programada (por ejemplo, otro id de la Hemeroteca BN) y activar o desactivar fuentes. Sumar un
   **sitio nuevo** sigue requiriendo programar una clase `Fuente` (ver decisión 5).

## Servicio `edm-auth`

### Funcionalidades
- **Sesión:** login con email y contraseña, logout, renovación de la sesión, "mis datos" y cambio de
  la propia contraseña.
- **Usuarios** (solo con `usuarios:administrar`):
  - alta con invitación: genera un link de un solo uso para que el usuario elija su contraseña;
  - edición de nombre y roles por aplicación;
  - **desactivación** (opción por defecto: conserva la auditoría) y borrado definitivo;
  - blanqueo de contraseña con un link nuevo y cierre de todas las sesiones de un usuario.
- **Aplicaciones:** registro de aplicaciones y carga de su manifiesto de permisos y roles.
- **Primer administrador:** se crea con un comando (`edm-auth crear-admin`) o con variables de entorno
  en el primer arranque.
- **Pantallas propias:** login, cambio de contraseña y administración de usuarios. Son HTML y JS sin
  framework, como la hemeroteca.

### Tokens y sesión (navegador)
- **Access token:** JWT RS256 de 15 minutos, en una cookie `httpOnly; Secure; SameSite=Lax`.
  ```json
  { "iss": "edm-auth", "sub": "u_8f3…", "email": "…", "nombre": "…",
    "apps": { "hemeroteca": { "roles": ["lector"], "permisos": ["catalogo:leer", "descargas:crear", "descargas:leer"] } },
    "iat": …, "exp": …, "jti": "…" }
  ```
- **Refresh token:** opaco, de 7 a 30 días. Se guarda en la base **hasheado**, en una cookie limitada
  a `/auth/renovar`, y **rota en cada uso**. Si se detecta que se reusó uno viejo, se revoca toda la
  sesión.
- **CSRF:** las cookies llevan SameSite. Además, para POST, PUT, PATCH y DELETE se exige el header
  `X-Requested-With` y se valida el `Origin`.
- **Scripts y otras integraciones:** pueden usar `Authorization: Bearer <token>`. Más adelante se
  pueden agregar tokens de API personales, revocables.
- **Alcance de los cambios:** si se cambian los roles o se desactiva a alguien, el cambio rige como
  máximo a los 15 minutos (cuando vence el access token). Desactivar a un usuario revoca sus refresh
  tokens en el momento.

### Seguridad
- **Contraseñas:** Argon2id (`argon2-cffi`), mínimo 12 caracteres, y se rechazan las más comunes.
- **Login:** límite de intentos por IP y por cuenta, con bloqueo temporal y el mismo mensaje de error
  sin importar si falla el usuario o la contraseña.
- **HTTPS obligatorio**, a cargo de Caddy, que gestiona los certificados solo.
- **Claves de firma:** se rotan, y el JWKS publica la clave actual y la anterior.
- **Auditoría** de logins (exitosos y fallidos) y de cambios en usuarios y roles.

### Estructura del repositorio (aparte del de la hemeroteca)
```
edm-auth/
  servicio/                 FastAPI + SQLAlchemy + Alembic (misma pila que la hemeroteca)
    routers/ sesion.py, usuarios.py, aplicaciones.py, jwks.py
    static/  login, cambiar clave, admin de usuarios
  clientes/
    python/edm_auth_cliente/   paquete pip: verificación, dependencias FastAPI, helpers de tests
    js/auth.js                 sesión en el navegador: renovar, redirigir al login, menú de usuario
  docs/contrato.md          claims, cookies y endpoints: cómo integrarlo desde cualquier lenguaje
  docker-compose.yml
```

## Cómo se conecta una aplicación (lo "simple")

**Backend Python / FastAPI:**
```python
from edm_auth_cliente import Autenticador

auth = Autenticador(jwks_url=..., aplicacion="hemeroteca")

@router.post("/api/descargas")
def crear(..., usuario = Depends(auth.requiere("descargas:crear"))):
    ...  # usuario.sub, usuario.nombre, usuario.permisos
```

**Frontend:** `<script src="/auth/auth.js"></script>`. Maneja la renovación del token y la redirección
al login, y expone `Auth.usuario()` y `Auth.puede("catalogo:borrar")` para mostrar u ocultar botones.
Ocultar un botón es solo comodidad: la seguridad la da el backend.

**Otro lenguaje:** se verifica la cookie o el header con cualquier librería JWT contra el JWKS. Hay que
validar `iss`, `exp` y la firma, y leer `apps.<mi_app>.permisos`. Está documentado en
`docs/contrato.md`.

**Despliegue:** se agregan `edm-auth` y Caddy al `docker-compose.yml`. Puede usar el mismo contenedor
de PostgreSQL, con una base aparte.

**Tests de la aplicación:** el paquete cliente trae `token_de_prueba(permisos=[...])` y una clave de
prueba. Los tests de la hemeroteca no necesitan levantar el servicio.

## Plan de tests
- **Servicio:**
  - el login correcto y el incorrecto devuelven lo mismo hacia afuera;
  - bloqueo por intentos;
  - rotación del refresh token y detección de reuso;
  - usuario desactivado;
  - invitación vencida o ya usada;
  - token con firma adulterada, vencido o de otro `iss`;
  - un usuario sin `usuarios:administrar` no puede gestionar usuarios ni darse roles a sí mismo.
- **Hemeroteca:**
  - matriz de rol × endpoint parametrizada (lector, admin, anónimo, token vencido) con el código
    esperado;
  - un test que **recorre todas las rutas** y falla si alguna no declara su permiso, para que ningún
    endpoint nuevo quede abierto por olvido.
- **Frontend:** el test de humo con node verifica que el lector no ve acciones de administración y que
  un 401 lleva al login.

## Fases

1. **Contrato:** `docs/contrato.md` con claims, cookies, endpoints y manifiesto de permisos. Es la base
   de todo lo demás.
2. **Servicio, núcleo:** modelos, Alembic, login, logout, renovación, JWKS, creación del primer admin y
   tests de seguridad.
3. **Gestión de usuarios:** API y pantallas de administración, invitaciones y auditoría.
4. **Clientes:** paquete Python (`requiere(...)` y helpers de tests) y `auth.js`.
5. **Integración con la hemeroteca:**
   - aplicar la matriz de permisos;
   - los ajustes 1 a 4 (GET sin escritura, `solicitado_por`, auditoría, papelera);
   - las nuevas acciones de administración (vínculos de fuentes, editar o borrar, cancelar trabajos);
   - en la interfaz, el login, el menú de usuario y ocultar las acciones según los permisos.
6. **Despliegue:** Caddy con HTTPS, compose, copias de seguridad de las dos bases y documentación.
7. **Opcionales:** segundo factor (TOTP), envío de mails por SMTP, tokens de API e ingreso con
   Google o Microsoft.

## Decisiones pendientes (con recomendación)

1. **Servicio propio o un proveedor existente (Keycloak, Authentik, Zitadel).** Recomiendo el
   **servicio propio, liviano y sobre estándares**. Se adapta a lo que pedís: pantallas en español
   dentro de la propia web, roles por aplicación y pocos recursos. Además, como el contrato es JWT y
   JWKS, se puede migrar a Keycloak sin tocar las aplicaciones. El costo: el código de seguridad es
   nuestro y hay que mantenerlo y testearlo bien. Keycloak trae todo hecho (2FA, SSO, una consola de
   usuarios), pero consume unos 700 MB de RAM, su administración es compleja, y gestionar usuarios
   "desde la propia web" implicaría usar su API de administración.
2. **Dominio:** mismo host con ruta `/auth` (recomendado: las cookies funcionan sin configuración
   extra) o subdominios (`auth.midominio`, `hemeroteca.midominio`), que obligan a usar cookies del
   dominio padre.
3. **¿Hay un servidor de mail (SMTP)?** Si no lo hay, el administrador copia el link de invitación o
   de blanqueo y se lo pasa al usuario. Funciona igual.
4. **¿El lector ve la cola de descargas de todos o solo las suyas?** Recomiendo que vea todas, porque
   la biblioteca es compartida, y que solo cancele el administrador.
5. **"Agregar fuentes":** ¿alcanza con que el administrador vincule publicaciones y active o desactive
   las fuentes ya programadas, o se necesitan fuentes configurables sin código (por ejemplo, un sitio
   con URLs por plantilla)? Recomiendo lo primero ahora y evaluar lo segundo cuando aparezca un
   segundo sitio concreto.
6. **Borrado:** papelera recuperable (recomendado) o borrado definitivo inmediato.
7. **Alta de usuarios:** solo por invitación de un administrador (recomendado) o registro abierto con
   aprobación posterior.
