-- Esquema de la base de datos (Supabase / Postgres).
-- Pegalo entero en Supabase > SQL Editor > New query > Run. Se puede correr
-- mas de una vez sin romper nada.

-- ============ Tablas ============

create table if not exists listings (
  key           text primary key,            -- url del anuncio (o huella si no tiene)
  source        text not null,               -- inmobiliaria
  url           text,
  zone          text,                        -- barrio, o distrito si solo se sabe el distrito
  district      text,
  barrio        text,
  title         text,
  price         numeric,
  prev_price    numeric,
  m2            numeric,
  beds          integer,
  rental_type   text,
  pets_status   text,
  needs_review  boolean not null default false,
  hidden_reason text,                        -- si no es null, no se avisa a nadie
  first_seen_at timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index if not exists listings_source_idx on listings (source);
-- ultima vez que el scraper vio el anuncio publicado: sirve para saber cuales siguen activos
alter table listings add column if not exists last_seen_at timestamptz not null default now();

create table if not exists events (
  id          bigint generated always as identity primary key,
  listing_key text not null references listings (key) on delete cascade,
  kind        text not null check (kind in ('new', 'price_drop')),
  price       numeric,
  prev_price  numeric,
  silent      boolean not null default false, -- carga inicial de una fuente: no se avisa
  created_at  timestamptz not null default now()
);

create table if not exists users (
  id               bigint generated always as identity primary key,
  code             text not null unique,       -- codigo de invitacion (va en el link)
  link_token       text not null unique,       -- para /start del bot
  name             text,
  email            text,
  source_tag       text,                       -- de donde vino (ig-story, amiga-ana...)
  filters          jsonb not null default '{}'::jsonb,
  filters_saved_at timestamptz,
  consent_at       timestamptz,
  status           text not null default 'invited' check (status in ('invited', 'active', 'paused')),
  telegram_chat_id bigint unique,
  cursor_event_id  bigint not null default 0,  -- ultimo evento ya procesado para esta persona
  created_at       timestamptz not null default now(),
  last_seen_at     timestamptz
);

create table if not exists waitlist (
  id          bigint generated always as identity primary key,
  name        text not null,
  email       text not null,
  looking_for text,
  wants_beta  boolean not null default true,
  consent_at  timestamptz not null default now(),
  source_tag  text,
  invited     boolean not null default false,
  created_at  timestamptz not null default now()
);
create unique index if not exists waitlist_email_idx on waitlist (lower(email));

create table if not exists visits (             -- tracking simple, sin cookies ni IP
  id         bigint generated always as identity primary key,
  source_tag text,
  event      text not null,
  created_at timestamptz not null default now()
);

-- Consentimiento aparte, opcional, para novedades y encuestas (distinto del de la beta).
alter table waitlist add column if not exists newsletter boolean not null default false;
alter table users    add column if not exists linked_at timestamptz;       -- cuando conecto Telegram por primera vez
alter table users    add column if not exists survey_sent_at timestamptz;  -- cuando se le mando la encuesta

-- Cuantos pisos recibio cada persona (avisos nuevos / pisos disponibles al vincular).
alter table users add column if not exists alerts_sent  int not null default 0;
alter table users add column if not exists backlog_sent int not null default 0;

-- Cuentas de prueba de la admin: reciben avisos pero no cuentan en las estadisticas ni se borran con /reset.
alter table users add column if not exists is_test boolean not null default false;

-- Feedback de la beta: opiniones libres, votos 👍/👎 a los avisos y respuestas de la encuesta.
create table if not exists feedback (
  id         bigint generated always as identity primary key,
  user_id    bigint not null references users(id) on delete cascade,  -- /borrarme se lleva tambien su feedback
  kind       text not null check (kind in ('text', 'vote_up', 'vote_down', 'vote_reason')),
  event_id   bigint,                                                   -- aviso votado (si es un voto)
  message    text,
  created_at timestamptz not null default now()
);
alter table users    add column if not exists newsletter boolean not null default false;

create table if not exists kv (
  key   text primary key,
  value text
);

-- ============ Seguridad ============
-- Nadie (ni la clave publica de la landing) puede leer ni escribir las tablas
-- directamente. La landing solo puede llamar a las funciones de abajo. Los
-- scrapers y el bot usan la service key, que se saltea estas reglas.

alter table listings enable row level security;
alter table events   enable row level security;
alter table users    enable row level security;
alter table waitlist enable row level security;
alter table visits   enable row level security;
alter table kv       enable row level security;
alter table feedback enable row level security;

revoke all on listings, events, users, waitlist, visits, kv, feedback from anon, authenticated;
-- En Supabase service_role ya tiene estos permisos; se declaran por las dudas.
grant all on listings, events, users, waitlist, visits, kv, feedback to service_role;
grant usage, select on all sequences in schema public to service_role;

-- ============ Funciones que usa la landing ============

create or replace function public.track_event(p_tag text, p_event text)
returns void
language plpgsql security definer set search_path = public as $$
begin
  if p_event not in ('landing_view', 'code_entered', 'filters_saved', 'telegram_click', 'waitlist_join') then
    return;
  end if;
  insert into visits (source_tag, event) values (left(p_tag, 40), p_event);
end $$;

drop function if exists public.join_waitlist(text, text, text, text, boolean);
create or replace function public.join_waitlist(
  p_name text, p_email text, p_looking_for text, p_tag text, p_consent boolean,
  p_newsletter boolean default false)
returns void
language plpgsql security definer set search_path = public as $$
begin
  if not coalesce(p_consent, false) then
    raise exception 'consent_required';
  end if;
  if length(coalesce(p_name, '')) < 1 or length(p_name) > 120 then
    raise exception 'invalid_name';
  end if;
  if p_email !~* '^[^@\s]+@[^@\s]+\.[^@\s]+$' or length(p_email) > 200 then
    raise exception 'invalid_email';
  end if;
  insert into waitlist (name, email, looking_for, source_tag, newsletter)
  values (trim(p_name), trim(p_email), left(p_looking_for, 1000), left(p_tag, 40), coalesce(p_newsletter, false))
  on conflict (lower(email)) do update
    set looking_for = excluded.looking_for,   -- si se anota de nuevo, solo actualiza lo que busca
        newsletter = waitlist.newsletter or excluded.newsletter;
end $$;

create or replace function public.get_profile(p_code text)
returns jsonb
language plpgsql security definer set search_path = public as $$
declare u users;
begin
  select * into u from users where code = lower(trim(p_code));
  if not found then
    return null;
  end if;
  update users set last_seen_at = now() where id = u.id;
  return jsonb_build_object(
    'name', u.name,
    'filters', u.filters,
    'filters_saved', u.filters_saved_at is not null,
    'status', u.status,
    'link_token', u.link_token,
    'telegram_linked', u.telegram_chat_id is not null,
    'consent_given', u.consent_at is not null,
    'newsletter', u.newsletter,
    'source_tag', u.source_tag
  );
end $$;

drop function if exists public.save_filters(text, jsonb, boolean);
create or replace function public.save_filters(
  p_code text, p_filters jsonb, p_consent boolean, p_newsletter boolean default null)
returns jsonb
language plpgsql security definer set search_path = public as $$
declare u users;
begin
  select * into u from users where code = lower(trim(p_code));
  if not found then
    raise exception 'invalid_code';
  end if;
  if not coalesce(p_consent, false) and u.consent_at is null then
    raise exception 'consent_required';
  end if;
  if p_filters is null or jsonb_typeof(p_filters) <> 'object' or pg_column_size(p_filters) > 6000 then
    raise exception 'invalid_filters';
  end if;
  update users
     set filters = p_filters,
         filters_saved_at = now(),
         consent_at = coalesce(consent_at, case when p_consent then now() end),
         newsletter = coalesce(p_newsletter, newsletter)
   where id = u.id;
  return public.get_profile(p_code);
end $$;

grant execute on function public.track_event(text, text) to anon;
grant execute on function public.join_waitlist(text, text, text, text, boolean, boolean) to anon;
grant execute on function public.get_profile(text) to anon;
grant execute on function public.save_filters(text, jsonb, boolean, boolean) to anon;

-- ============ Funcion solo para el bot (/stats) ============

create or replace function public.admin_stats()
returns jsonb
language sql security definer set search_path = public as $$
  select jsonb_build_object(
    'lista_de_espera', (select count(*) from waitlist where not invited),
    'invitadas', (select count(*) from users where not is_test),
    'con_filtros', (select count(*) from users where filters_saved_at is not null and not is_test),
    'activas', (select count(*) from users where status = 'active' and not is_test),
    'pausadas', (select count(*) from users where status = 'paused' and not is_test),
    'cuentas_de_prueba', (select count(*) from users where is_test),
    'pisos_en_base', (select count(*) from listings where hidden_reason is null),
    'visitas_7d', coalesce((select jsonb_object_agg(event, n) from (
        select event, count(*) n from visits
         where created_at > now() - interval '7 days' group by event) v), '{}'::jsonb)
  );
$$;
revoke execute on function public.admin_stats() from public, anon, authenticated;
grant execute on function public.admin_stats() to service_role;

-- ============ Lista para exportar a SurveyMonkey ============
-- Solo personas que marcaron la casilla opcional de novedades y encuestas.
-- Supabase > Table editor > newsletter_subscribers > Export to CSV.
create or replace view public.newsletter_subscribers as
  select email, name, 'lista_de_espera' as origen, created_at from waitlist where newsletter
  union
  select email, name, 'usuaria' as origen, created_at from users where newsletter and email is not null;
revoke all on public.newsletter_subscribers from public, anon, authenticated;
grant select on public.newsletter_subscribers to service_role;

-- Motivos del 👎 y avisos de estafa (kind = vote_reason). Para bases creadas antes de esto:
alter table feedback drop constraint if exists feedback_kind_check;
alter table feedback add constraint feedback_kind_check check (kind in ('text', 'vote_up', 'vote_down', 'vote_reason'));

-- Nombre de quien anuncia (inmobiliaria o particular), para mostrarlo en el aviso:
alter table listings add column if not exists advertiser text;
