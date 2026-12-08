# Iteración 2: explicaciones sobre tokens, JWKS y criptografía poscuántica

Este documento acompaña a `iteracion_2.md` y responde tres preguntas:

1. ¿Qué es el JWKS y por qué una aplicación no necesita consultar al servicio en cada pedido?
2. ¿Qué es el "contrato de claims" del token y en qué se diferencia de una cookie?
3. ¿Se pueden usar algoritmos poscuánticos (ML-KEM, ML-DSA, SLH-DSA)? Pros, contras y cómo.

---

## 1. JWKS y verificación local

### Firma asimétrica: la idea de fondo

El plan usa **RS256**, una firma asimétrica. Hay dos claves que forman un par:

| Clave | Quién la tiene | Para qué sirve |
|---|---|---|
| **Privada** | Solo `edm-auth` (nunca sale del servicio) | **Firmar** tokens |
| **Pública** | Cualquiera (se publica) | **Verificar** que una firma la hizo la privada |

Con la clave pública se puede comprobar una firma, pero **no se puede crear una nueva**. Por eso
publicarla no es un riesgo: quien la tenga puede verificar tokens, pero no fabricarlos.

### Qué es el JWKS

**JWKS** (*JSON Web Key Set*, RFC 7517) no es un servicio aparte: es **un endpoint del propio
`edm-auth`** que devuelve sus claves públicas en un formato JSON estándar. Por ejemplo:

```
GET https://midominio/auth/.well-known/jwks.json
```

```json
{
  "keys": [
    {
      "kty": "RSA",
      "kid": "2026-12",
      "use": "sig",
      "alg": "RS256",
      "n": "0vx7agoebGcQSuuPiLJXZptN9nndrQmbXEps2aiAFbWhM78LhWx4...",
      "e": "AQAB"
    },
    {
      "kty": "RSA",
      "kid": "2026-09",
      "use": "sig",
      "alg": "RS256",
      "n": "xjlCRBqkOK4Jb6Yt5KZQ0aN9AaL...",
      "e": "AQAB"
    }
  ]
}
```

- `kty` y `alg`: tipo de clave y algoritmo.
- `n` y `e`: la clave pública RSA en sí (módulo y exponente).
- `kid` (*key id*): un nombre para la clave. Cada token dice en su encabezado con qué `kid` se firmó,
  así la aplicación sabe cuál usar.

Hay **dos claves** porque las claves se rotan: cuando `edm-auth` empieza a firmar con `2026-12`,
todavía hay tokens vivos firmados con `2026-09`. Publicar la actual y la anterior evita que esos
tokens fallen durante el cambio.

### "No necesita consultarlo en cada pedido": qué significa

Hay dos formas de saber si un pedido viene de un usuario válido.

**A) Sesión tradicional (consulta en cada pedido)**

```
navegador ──cookie: sesion=abc123──▶ hemeroteca ──"¿abc123 es válida?"──▶ servicio auth / base
                                     hemeroteca ◀──"sí, es Ana, lectora"──
```

La cookie lleva un identificador sin significado. Para saber quién es el usuario, la aplicación
**tiene que preguntarle** al servicio o a la base. Eso suma latencia a cada pedido y, si el servicio
de auth se cae, se cae todo.

**B) Token firmado (verificación local)**

```
 Al arrancar (y cada tanto):   hemeroteca ──GET jwks.json──▶ edm-auth    (guarda la clave en memoria)

 En cada pedido:  navegador ──cookie: access_token=eyJhbGci...──▶ hemeroteca
                  hemeroteca: 1) verifica la firma con la clave pública guardada
                              2) revisa exp, iss
                              3) lee los permisos del propio token
                  (no habla con edm-auth)
```

El token **lleva adentro** quién es el usuario y qué puede hacer, y viene **firmado**. Si alguien
cambia una sola letra (por ejemplo, se agrega `catalogo:borrar`), la firma deja de coincidir y la
aplicación lo rechaza. La aplicación confía en el contenido porque la firma prueba que lo escribió
`edm-auth`, y para comprobarlo solo necesita la clave pública, que ya tiene en memoria.

Por eso:

- **No se consulta al servicio en cada pedido:** el JWKS se baja una vez y se cachea. Solo se
  vuelve a pedir cada tanto, o cuando llega un token con un `kid` desconocido (señal de rotación).
- **"Alcanza con una librería JWT de cualquier lenguaje":** verificar un JWT es una operación
  estándar. No hace falta un SDK propio de `edm-auth`: cualquier lenguaje tiene librerías que saben
  bajar un JWKS, elegir la clave por `kid`, verificar la firma y validar `exp` e `iss`.

| Lenguaje | Librería |
|---|---|
| Python | `PyJWT` (con `PyJWKClient`), `joserfc`, `python-jose` |
| JavaScript / Node | `jose` |
| Go | `github.com/golang-jwt/jwt` + `keyfunc` |
| Java | `nimbus-jose-jwt` |
| PHP | `firebase/php-jwt` |
| C# / .NET | `Microsoft.IdentityModel.Tokens` |

Ejemplo en Python, sin ningún paquete de `edm-auth`:

```python
import jwt  # PyJWT

jwks = jwt.PyJWKClient("https://midominio/auth/.well-known/jwks.json")  # cachea las claves

def verificar(token: str) -> dict:
    clave = jwks.get_signing_key_from_jwt(token)   # elige la clave por el "kid" del token
    claims = jwt.decode(
        token,
        clave.key,
        algorithms=["RS256"],      # lista cerrada: nunca aceptar el "alg" que diga el token
        issuer="edm-auth",
        options={"require": ["exp", "iat", "sub"]},
    )
    return claims

claims = verificar(token_de_la_cookie)
puede_descargar = "descargas:crear" in claims["apps"]["hemeroteca"]["permisos"]
```

El paquete `edm_auth_cliente` del plan solo envuelve esto en una dependencia de FastAPI cómoda.

### El costo de no consultar

Si la aplicación no pregunta, **no se entera en el momento** de que un usuario fue desactivado o
cambió de rol: el token sigue siendo válido hasta que vence. Por eso el access token dura solo
**15 minutos**. Para seguir, el navegador tiene que renovarlo en `/auth/renovar` y **ahí sí** el
servicio consulta la base: si el usuario está desactivado, no le da un token nuevo. Ese es el
"como máximo a los 15 minutos" del plan.

Si alguna vez se necesita revocación instantánea para una acción crítica, la aplicación puede, solo
para esa acción, consultar al servicio (introspección), pero no hace falta hacerlo en cada pedido.

---

## 2. El contrato de claims y la diferencia con una cookie

### Qué es un claim

Un JWT tiene tres partes separadas por puntos: `encabezado.contenido.firma`, cada una en base64url.

```
eyJhbGciOiJSUzI1NiIsImtpZCI6IjIwMjYtMTIifQ.eyJpc3MiOiJlZG0tYXV0aCIsInN1YiI6InVfOGYzIi...LCJleHAiOjE3...}.Qk9mZ1...
└──────────── encabezado ────────────────┘ └────────────────── contenido (claims) ──────────────────┘ └ firma ┘
```

Decodificadas, las dos primeras partes son JSON:

```json
// encabezado
{ "alg": "RS256", "kid": "2026-12", "typ": "JWT" }

// contenido: cada campo es un "claim" (una afirmación sobre el usuario)
{
  "iss": "edm-auth",
  "sub": "u_8f3a91",
  "email": "ana@ejemplo.org",
  "nombre": "Ana",
  "apps": {
    "hemeroteca": {
      "roles": ["lector"],
      "permisos": ["catalogo:leer", "descargas:crear", "descargas:leer"]
    }
  },
  "iat": 1796745600,
  "exp": 1796746500,
  "jti": "c1d2e3"
}
```

Un **claim** es cada uno de esos campos. Algunos son estándar (RFC 7519) y otros son propios:

| Claim | Tipo | Significado |
|---|---|---|
| `iss` | estándar | Quién emitió el token (*issuer*) |
| `sub` | estándar | Identificador estable del usuario (*subject*); no cambia si cambia el email |
| `iat` / `exp` | estándar | Cuándo se emitió y cuándo vence (segundos Unix) |
| `jti` | estándar | Id único del token (útil para auditoría o listas de revocación) |
| `email`, `nombre` | propio | Datos para mostrar |
| `apps.<app>.roles` / `.permisos` | propio | Qué puede hacer en cada aplicación |

**Importante:** el contenido de un JWT está **codificado, no cifrado**. Cualquiera que tenga el token
puede leerlo (por ejemplo, en jwt.io). La firma garantiza que **no fue modificado**, no que sea
secreto. Por eso no se ponen datos sensibles adentro.

### Qué significa "contrato"

El **contrato** es el acuerdo, escrito en `docs/contrato.md`, entre `edm-auth` y las aplicaciones
sobre:

- qué claims trae el token, con qué nombres, tipos y significado (por ejemplo, que los permisos
  están en `apps.<nombre_app>.permisos` y son strings `recurso:accion`);
- qué valor tiene `iss`, qué algoritmo se usa y dónde está el JWKS;
- cómo se llaman las cookies y en qué rutas viven;
- qué endpoints hay (`/auth/login`, `/auth/renovar`, etc.) y qué devuelven.

Es como la interfaz de una API: mientras `edm-auth` emita **los mismos claims con el mismo
significado**, las aplicaciones no se enteran de cómo funciona por dentro. Por eso el plan dice que
se podría reemplazar por Keycloak: alcanza con configurar Keycloak para que emita esos mismos claims.

### Token vs. cookie: no son alternativas

Es la confusión más común. **Token** y **cookie** son cosas de distinto nivel:

- El **token (JWT)** es el **contenido**: un string firmado con los claims.
- La **cookie** es un **mecanismo de transporte y almacenamiento** del navegador: un lugar donde el
  navegador guarda un valor y lo reenvía solo al servidor en cada pedido.

Una cookie puede llevar cualquier cosa. Compará:

| | Cookie de sesión clásica | Cookie con JWT (este plan) |
|---|---|---|
| Valor | `sesion=abc123` (id sin significado) | `access_token=eyJhbGci...` (token firmado) |
| Para saber quién es | Hay que buscar `abc123` en la base | Se lee del propio token |
| Consulta por pedido | Sí | No |
| Revocación | Inmediata (se borra la fila) | Al vencer (≤ 15 min) |

Y el mismo JWT se puede mandar **sin cookie**, en un header:

```
Authorization: Bearer eyJhbGci...
```

### Cómo se usan en este plan

1. **Login:** el navegador manda email y contraseña a `/auth/login`. `edm-auth` verifica la
   contraseña con Argon2id y responde con dos cookies:
   ```
   Set-Cookie: access_token=eyJ...; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=900
   Set-Cookie: refresh_token=r_9xK...; HttpOnly; Secure; SameSite=Lax; Path=/auth/renovar; Max-Age=2592000
   ```
2. **Cada pedido a la hemeroteca:** el navegador manda **solo** la cookie `access_token` (la de
   refresh tiene `Path=/auth/renovar`, así que no viaja a otras rutas). La hemeroteca verifica el JWT
   y lee los permisos.
3. **A los 15 minutos:** la hemeroteca responde 401. `auth.js` llama a `/auth/renovar`, que recibe la
   cookie de refresh, consulta la base, rota el refresh token y emite un access token nuevo.
   Después reintenta el pedido original.
4. **Scripts:** no usan cookies; mandan el JWT en `Authorization: Bearer`.

Por qué cookie y no `localStorage` para el navegador:

- `HttpOnly`: el JavaScript de la página **no puede leer** la cookie. Si hubiera una inyección de
  script (XSS), no podría robar el token. En `localStorage`, sí.
- `Secure`: solo viaja por HTTPS.
- `SameSite=Lax`: el navegador no la manda en pedidos POST iniciados desde otros sitios, lo que corta
  la mayoría de los ataques CSRF. El plan suma el chequeo de `Origin` y `X-Requested-With`.

Como `auth.js` no puede leer la cookie, para mostrar u ocultar botones le pregunta los datos al
servidor (`/auth/yo`, "mis datos") en vez de decodificar el token.

---

## 3. Algoritmos poscuánticos: ML-KEM, ML-DSA y SLH-DSA

### El problema que resuelven

RSA (el `RS256` del plan) y la criptografía de curva elíptica (ECDSA, Ed25519, el intercambio de
claves de TLS) se basan en problemas que una **computadora cuántica** suficientemente grande
resolvería con el algoritmo de Shor. Hoy no existe una con ese tamaño, pero el NIST publicó en 2024
estándares de reemplazo:

| Nombre | Estándar | Qué hace | Basado en |
|---|---|---|---|
| **ML-KEM** (ex Kyber) | FIPS 203 | **Intercambio de claves / cifrado** (KEM) | Retículos (*lattices*) |
| **ML-DSA** (ex Dilithium) | FIPS 204 | **Firma digital** | Retículos |
| **SLH-DSA** (ex SPHINCS+) | FIPS 205 | **Firma digital** | Solo funciones hash |

(La consulta dice "SHL-DSA"; el nombre correcto es **SLH-DSA**, *Stateless Hash-based DSA*.)

### Primera aclaración: ML-KEM no sirve para firmar tokens

Son herramientas para cosas distintas:

- **ML-KEM** sirve para que dos partes acuerden una clave secreta (como el intercambio de claves al
  abrir una conexión HTTPS). **No firma**: no se puede usar para un JWT.
- **ML-DSA** y **SLH-DSA** **firman**. Son los candidatos para reemplazar a RS256 en los tokens.

Tampoco son "algoritmos de autenticación" en el sentido de login: el login sigue siendo usuario y
contraseña con Argon2id. Lo que cambiaría es **con qué se firma el token** (ML-DSA / SLH-DSA) y **con
qué se protege la conexión** (ML-KEM).

### Dónde aplicaría cada uno en este plan

```
navegador ══ HTTPS (TLS) ══▶ Caddy ──▶ edm-auth / hemeroteca
          └── ML-KEM acá ──┘           └── ML-DSA / SLH-DSA para firmar el JWT
```

**ML-KEM en TLS: ya está resuelto, sin hacer nada.** Caddy está escrito en Go, y Go (desde la 1.24)
negocia por defecto el intercambio híbrido **X25519MLKEM768** con los navegadores que lo soportan
(Chrome, Firefox, Edge y Safari recientes). Es decir, el tráfico ya queda protegido contra el ataque
"guardar ahora, descifrar después" (*harvest now, decrypt later*), que es **el riesgo cuántico real
de hoy**: alguien graba el tráfico cifrado ahora y lo descifra dentro de 10 o 15 años. Se puede
verificar en las herramientas de desarrollo del navegador (pestaña Seguridad).

**ML-DSA / SLH-DSA para los tokens: es posible, pero hoy no conviene.** Ver pros y contras.

### Por qué la firma del token no es urgente

El ataque "guardar ahora, descifrar después" afecta a la **confidencialidad**, no a las firmas. Para
falsificar un token RS256, el atacante necesitaría una computadora cuántica **en el momento** del
ataque, y el token igual vence en 15 minutos. Grabar tokens hoy no le sirve de nada a futuro.
Cuando aparezca una computadora cuántica relevante, alcanza con haber migrado la firma **antes**.

Lo mismo con las contraseñas: Argon2id es una función hash, y los algoritmos cuánticos (Grover)
solo reducen a la mitad su seguridad efectiva. No hay que cambiarlo.

### Pros y contras de firmar los JWT con ML-DSA o SLH-DSA

**Pros**

- Resistencia a computadoras cuánticas futuras.
- Son estándares federales (FIPS) definitivos, no experimentales.
- SLH-DSA se basa solo en funciones hash: es la opción más conservadora en cuanto a supuestos
  matemáticos.
- Prepara el sistema para exigencias regulatorias futuras (algunos organismos ya fijan plazos
  hacia 2030–2035).

**Contras**

1. **Tamaño: el problema principal en este diseño.** El token viaja en una cookie, y los navegadores
   limitan cada cookie a unos **4096 bytes**.

   | Algoritmo | Clave pública | Firma | Firma en base64url | ¿Entra el JWT en la cookie? |
   |---|---|---|---|---|
   | RS256 (RSA 2048) | 256 B | 256 B | ~342 caracteres | Sí, sobra lugar |
   | ES256 / EdDSA | 32–64 B | 64 B | ~86 caracteres | Sí |
   | **ML-DSA-44** | 1312 B | 2420 B | ~3227 caracteres | **Justo**: con ~600 de claims queda al límite |
   | **ML-DSA-65** | 1952 B | 3309 B | ~4412 caracteres | **No** |
   | **SLH-DSA-128s** | 32 B | 7856 B | ~10 475 caracteres | **No** |
   | **SLH-DSA-128f** | 32 B | 17 088 B | ~22 784 caracteres | **No** |

   Además, el token se manda en **cada** pedido, así que esos kilobytes se suman a cada consulta,
   imagen o descarga.

2. **Soporte en JWT/JOSE todavía en borrador.** Los identificadores para JWT (por ejemplo,
   `"alg": "ML-DSA-44"` y un nuevo tipo de clave para el JWKS) están definidos en borradores de la
   IETF que todavía no son RFC finales. Las librerías JWT de uso común (PyJWT, `jose` de Node,
   etc.) no los soportan de forma estable, o lo hacen con extensiones experimentales.

3. **Se pierde la parte "simple, desde cualquier lenguaje".** Si `edm-auth` firma con ML-DSA, cada
   aplicación que se conecte necesita una librería que verifique ML-DSA. Eso contradice el objetivo
   3 del plan.

4. **Rendimiento.** ML-DSA es rápido (comparable a RSA, incluso mejor para firmar). SLH-DSA es
   **lento para firmar** (de milisegundos a cientos de milisegundos según la variante), lo que se
   nota en el login y en cada renovación.

5. **Madurez de las implementaciones.** Los algoritmos son sólidos, pero sus implementaciones son
   jóvenes. Ya hubo fallas de canal lateral en implementaciones tempranas. RSA y Ed25519 tienen
   décadas de uso.

### Cómo se haría, si se quisiera

**Opción recomendada ahora: agilidad criptográfica en vez de migrar.** El diseño actual ya deja la
puerta abierta, y hay que cuidar que siga así:

- El `alg` y el `kid` van en el encabezado del token y en el JWKS, y las aplicaciones eligen la clave
  por `kid`. Cambiar de algoritmo se reduce a **publicar una clave nueva en el JWKS** y empezar a
  firmar con ella. Los tokens viejos vencen solos en 15 minutos.
- Las aplicaciones validan contra una **lista cerrada** de algoritmos configurable (`algorithms=[...]`)
  y no contra un valor fijo en el código.
- En `docs/contrato.md` se deja escrito que el algoritmo puede cambiar y que los clientes deben
  respetar `kid` y `alg` del JWKS.

Se puede, además, considerar **ES256 o EdDSA en lugar de RS256**: tokens más chicos y firmas más
rápidas, con el mismo soporte universal. No es poscuántico, pero es la mejora clásica que sí conviene
hoy.

**Si en el futuro se migra a ML-DSA:**

1. **Firma y verificación:**
   - **OpenSSL 3.5+** incluye ML-KEM, ML-DSA y SLH-DSA de forma nativa.
   - En Python: `liboqs-python` (Open Quantum Safe) o la librería `cryptography`, cuando se compila
     contra un OpenSSL que los trae y expone la API correspondiente (conviene verificar la versión
     vigente al momento de migrar).
   - Otras opciones: Bouncy Castle (Java/C#) y la librería estándar de Go, que va sumando soporte.
2. **JWT:** usar una librería JOSE que ya implemente los identificadores de la IETF o, mientras
   tanto, armar la firma JWS a mano (es simple: `base64url(encabezado) + "." + base64url(contenido)`,
   se firman esos bytes y se agrega la firma en base64url).
3. **Resolver el tamaño:** sacar el JWT de la cookie. La cookie volvería a ser una **sesión opaca**
   (`sesion=abc123`) que Caddy o un componente intermedio canjea por el token antes de pasarlo a la
   aplicación (patrón *token handler* o BFF), o se usan solo los permisos de la app actual para
   achicar el contenido. Con ML-DSA-44 y pocos claims, entra justo.
4. **Transición híbrida:** firmar con dos algoritmos a la vez (uno clásico y uno poscuántico, las
   llamadas *firmas compuestas*, también en borrador en la IETF) o publicar ambas claves en el JWKS
   y migrar las aplicaciones de a una.

### Conclusión

| Capa | Algoritmo hoy | ¿Poscuántico? | Acción |
|---|---|---|---|
| Conexión (TLS, Caddy) | X25519 + **ML-KEM-768** (híbrido) | **Sí, ya** | Ninguna: viene por defecto |
| Contraseñas | Argon2id | No le afecta | Ninguna |
| Firma de tokens | RS256 (o ES256 / EdDSA) | No | Mantener agilidad (`kid`, `alg`, JWKS) y migrar a ML-DSA cuando haya RFC y soporte en las librerías JWT |

En resumen: la parte donde el riesgo cuántico importa hoy (el tráfico) ya queda cubierta por Caddy.
Para la firma de tokens, cambiar ahora agrega complejidad y rompe el límite de tamaño de las cookies
sin una ganancia real, porque un token de 15 minutos no se puede "falsificar a futuro". Lo que sí
conviene es diseñar para poder cambiar de algoritmo sin tocar las aplicaciones, y el plan ya lo
permite.
