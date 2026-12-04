# Puesta en marcha (se puede hacer desde el celular)

Tiempo estimado: 40 a 60 minutos. Necesitás cuentas gratis en GitHub, Supabase y Telegram.

## 1. Repo en GitHub
Creá un repositorio **público** (la Landing y los scrapers corren gratis solo en repos públicos; no hay
datos de personas en el repo, todo vive en Supabase). Subí el código.

## 2. Base de datos (Supabase)
1. supabase.com > New project (región Europa, guardá la contraseña de la base).
2. SQL Editor > New query > pegá todo `supabase/schema.sql` > Run.
3. Project Settings > API: copiá
   - **Project URL** (`https://xxxx.supabase.co`)
   - la clave **publishable / anon** (pública)
   - la clave **secret / service_role** (¡secreta!)

## 3. Bot de Telegram
1. En Telegram, hablá con **@BotFather** > `/newbot` > elegí nombre y usuario. Copiá el **token**.
2. Hablá con **@userinfobot** y copiá tu **Id** (número). Es tu chat de administradora.
3. Abrí tu bot nuevo y apretá Start (para que te pueda escribir).

## 4. Secretos y variables del repo
GitHub > repo > Settings > Secrets and variables > Actions.

**Secrets** (privados):
| Nombre | Valor |
| --- | --- |
| `SUPABASE_URL` | Project URL |
| `SUPABASE_SERVICE_KEY` | clave secret / service_role |
| `TELEGRAM_BOT_TOKEN` | token de BotFather |
| `TELEGRAM_CHAT_ID` | tu Id de Telegram |
| `LANDING_URL` | la URL de la landing (ver paso 5), sin barra final |
| `BRAVE_API_KEY` | opcional (descubrimiento de inmobiliarias nuevas) |
| `SMTP_USER` | casilla desde la que se mandan las invitaciones (ver paso 4b) |
| `SMTP_PASSWORD` | contraseña de aplicación de esa casilla (ver paso 4b) |
| `SMTP_FROM_NAME` | opcional, nombre que ve quien recibe (por defecto "Alerta de pisos BCN") |

**Variables** (pestaña Variables, públicas):
| Nombre | Valor |
| --- | --- |
| `SUPABASE_URL` | Project URL |
| `SUPABASE_ANON_KEY` | clave publishable / anon |
| `BOT_USERNAME` | usuario del bot, sin @ |
| `APP_NAME` | opcional, nombre que se ve en la landing |
| `INSTAGRAM` | opcional, tu usuario de Instagram sin @ (por defecto luliienbarcelona) |
| `CONTACT` | opcional, mail o @instagram para consultas |
| `ALLOW_EDIT_FILTERS` | `true` si querés que puedan editar sus filtros (por defecto no) |

## 4b. Mail de invitación (Gmail)
Al aprobar a alguien con `/invitar`, le llega por mail su link personal. Con Gmail:
1. Cuenta de Google > Seguridad > activá la verificación en dos pasos.
2. Seguridad > **Contraseñas de aplicaciones** > creá una (nombre: "Alerta de pisos"). Te da 16 letras.
3. Cargá `SMTP_USER` (tu gmail) y `SMTP_PASSWORD` (esas 16 letras, sin espacios) como secrets.
Se pueden mandar unos 500 mails por día, de sobra para la beta. Si algo falla, el bot igual te
devuelve el link para que lo reenvíes vos. Más adelante, con un dominio propio, conviene pasar a un
servicio de envío (Resend, Brevo).

## 5. Landing
Settings > Pages > Source: **GitHub Actions**. Después Actions > "Publicar landing" > Run workflow.
La URL queda `https://TU-USUARIO.github.io/NOMBRE-DEL-REPO/`. Copiala en el secret `LANDING_URL`.

## 6. Prender los scrapers
Actions > cada workflow (Scraper rapido, Tier 2, Tier 2 JS, Bot de Telegram) > Run workflow una vez.
La primera corrida de cada fuente es silenciosa.

## 7. Invitar gente
- Mandá el link de la landing (sin código): la gente se anota en la lista de espera. Para saber de
  dónde vienen, agregá `?t=ig-story` (o la etiqueta que quieras).
- En Telegram, con tu bot: `/pendientes` ve la lista, `/invitar 3 ig-story` crea la invitación y
  te devuelve el link personal para reenviar. `/stats` muestra los números.

## Avisos de personas nuevas
Cada vez que alguien se anota en la lista de espera, el bot te manda un mensaje con su nombre, mail,
qué busca y de dónde viene (la etiqueta `?t=` del link). El mensaje trae un botón **✅ Invitar**: con un
toque se crea su acceso y se le manda el mail. También podés usar `/pendientes` y `/invitar <id>`.

## Feedback de la beta
- Cada aviso trae botones 👍 Útil / 👎 No me sirve. Los votos se guardan en la tabla `feedback`.
- Cualquier mensaje (o `/feedback <texto>`) que una persona vinculada le escriba al bot te llega por Telegram con su nombre.
- A los 7 días de conectar Telegram, el bot le manda una encuesta de 3 preguntas (te sirvió, qué falta, del 0 al 10). Sus respuestas llegan como feedback.
- `/stats` suma la cantidad de votos útiles, votos negativos y comentarios.
- Para leerlo todo junto: Supabase > Table editor > `feedback`.

## Novedades y encuestas (SurveyMonkey)
La landing tiene una casilla opcional aparte para recibir novedades y encuestas. Solo quienes la
marcan se pueden pasar a SurveyMonkey. Supabase > Table editor > `newsletter_subscribers` > Export to CSV.

## Dudas frecuentes
- *¿Me llegan avisos si no hay usuarias?* No: sin usuarias activas no se manda nada, solo se guarda.
- *¿Puedo ver los pisos guardados?* Supabase > Table editor > `listings`.
- *¿Cómo borro a alguien?* Ella misma con `/borrarme`, o desde Table editor > `users`.
