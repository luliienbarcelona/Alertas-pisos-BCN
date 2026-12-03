# Alertas de pisos en Barcelona

Rastrea las webs de inmobiliarias de toda Barcelona y avisa por Telegram, a cada
persona, de los pisos nuevos (y bajas de precio) que encajan con SUS filtros.

## Cómo funciona

```
Scrapers (GitHub Actions)  ->  Base de datos (Supabase)  ->  Reparto por Telegram
   toda Barcelona,              listings + events             a cada usuaria activa
   sin filtros de usuario       users con sus filtros         cuyos filtros coinciden
                                        ^
                       Landing (GitHub Pages): invitación -> filtros -> botón de Telegram
```

1. **Recolectar** (`main.py`, `main_tier2.py`, `main_tier2_js.py`): traen los anuncios de todas
   las inmobiliarias, sin filtrar por precio, m² ni zona. Cada anuncio se ubica en uno de los 73
   barrios (`barrios.py`). Solo se ocultan los que no son una vivienda de larga estancia
   (`quality.py`: turístico, local, garaje, precio de venta...).
2. **Guardar** (`ingest.py`, `store.py`): cada anuncio nuevo o con baja de precio genera un
   *evento*. Si una fuente es nueva, su primera carga es silenciosa: nadie recibe aviso de lo
   que ya estaba publicado.
3. **Repartir** (`notify_users.py`, `matching.py`): cada usuaria activa tiene un cursor. Se le
   mandan los eventos que coinciden con sus filtros (`UNKNOWN != REJECT`: si falta el precio,
   los m² o el barrio exacto, igual se avisa).
4. **Bot** (`telegram_link.py`, cada 5 min): vincula cuentas (`/start <token>`), `/pausar`,
   `/reanudar`, `/borrarme`. La administradora tiene `/stats`, `/pendientes` y `/invitar`.
5. **Landing** (`landing/`): lista de espera o, con `?c=CODIGO`, filtros y botón de Telegram.
   `?t=etiqueta` cuenta de dónde vienen las visitas (sin cookies).

## Puesta en marcha

Ver [SETUP.md](SETUP.md).

## Archivos principales

| Archivo | Qué hace |
| --- | --- |
| `barrios.py` | Catálogo de 10 distritos y 73 barrios, y cómo se reconocen en un texto |
| `quality.py` | Control de calidad igual para todas (oculta lo que no es vivienda de larga estancia) |
| `matching.py` | Filtros de una persona contra un anuncio |
| `ingest.py` / `store.py` | Guardado en la base y generación de eventos |
| `notify_users.py` / `tg.py` | Reparto por Telegram |
| `telegram_link.py` | Bot (vincular, pausar, administrar) |
| `survey.py` | Encuesta automática a los 7 días de uso |
| `mailer.py` | Mail con el link personal al aprobar una invitación |
| `supabase/schema.sql` | Tablas, permisos y funciones que usa la landing |
| `agencies.json` | Registro de inmobiliarias (Tier 2) |
| `sources/` | Un módulo por inmobiliaria (Tier 1) y los scrapers genéricos |

## Tests

```
python -m unittest tests_matching tests_flow tests_pipeline tests_mailer   # tests_mailer necesita: pip install aiosmtpd
```

## Agregar una inmobiliaria

Igual que antes: una entrada nueva en `agencies.json` (`scraper_type: generic`, `rental_url`,
`href_pattern`). Al ser fuente nueva, su primera corrida es silenciosa.

## Límites conocidos

- Un anuncio sin ningún barrio ni distrito en su texto no se puede ubicar y se descarta. Mejora
  futura: ubicar por calle.
- El cron de GitHub Actions es "mejor esfuerzo": un aviso puede tardar de 5 a 20 minutos en
  salir, y la confirmación del botón de Telegram hasta unos minutos.
- Los scrapers dependen de que cada web no cambie su HTML. `health.py` avisa a la administradora
  si una fuente se queda en cero.
