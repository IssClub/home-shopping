-- התראות פוש: מנויים (מכשירים) ומפתחות VAPID.
-- להדביק ב-Supabase: SQL Editor > New query > Run. אפשר להריץ שוב בלי נזק.

-- מכשירים שהפעילו התראות. בני הבית מנהלים רק את המכשירים שלהם; השליחה נעשית עם מפתח השירות.
create table if not exists public.push_subs (
  endpoint   text        primary key,
  sub        jsonb       not null,
  device     text        not null,
  ua         text,
  created_at timestamptz not null default now()
);
alter table public.push_subs enable row level security;
revoke all on public.push_subs from anon;
grant select, insert, update, delete on public.push_subs to authenticated;
drop policy if exists "household push_subs" on public.push_subs;
create policy "household push_subs" on public.push_subs for all to authenticated
  using (public.is_household()) with check (public.is_household());

-- מפתחות VAPID: נוצרים אוטומטית בהרצה הראשונה של הסקריפט ונשמרים כאן. המפתח הפרטי לא נגיש לאפליקציה.
create table if not exists public.push_keys (
  id          int  primary key default 1 check (id = 1),
  public_key  text,
  private_pem text
);
alter table public.push_keys enable row level security;
revoke all on public.push_keys from anon, authenticated;

-- האפליקציה מקבלת רק את המפתח הציבורי
create or replace function public.push_public_key()
returns text
language sql stable security definer
set search_path = public
as $$
  select public_key from public.push_keys where id = 1 and public.is_household();
$$;
revoke all on function public.push_public_key() from public, anon;
grant execute on function public.push_public_key() to authenticated;
