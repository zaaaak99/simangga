-- =====================================================================================
-- SIMANGGA × Supabase — jalankan SEKALI di Supabase: menu "SQL Editor" → New query → tempel → Run.
--
-- Membuat:
--   1. schema "simangga" untuk semua tabel aplikasi (tidak dibuka ke REST API publik Supabase),
--   2. fungsi public.simangga_sql yang dipanggil server SIMANGGA lewat HTTPS (port 443).
--      Hanya kunci service_role (rahasia, disimpan di server) yang boleh memanggilnya.
-- Tabel-tabelnya dibuat otomatis oleh aplikasi saat pertama kali berjalan.
-- =====================================================================================

create schema if not exists simangga;

create or replace function public.simangga_sql(q text)
returns jsonb
language plpgsql
security definer
set search_path = simangga, public
set standard_conforming_strings = on
as $$
declare
  res jsonb;
  n bigint;
  head text := upper(split_part(ltrim(q), ' ', 1));
begin
  if head in ('SELECT', 'WITH') then
    execute 'select coalesce(jsonb_agg(t), ''[]''::jsonb) from (' || q || ') t' into res;
    return jsonb_build_object('rows', res, 'rowcount', jsonb_array_length(res));
  elsif head in ('INSERT', 'UPDATE', 'DELETE') and q ~* '\mreturning\M' then
    execute 'with t as (' || q || ') select coalesce(jsonb_agg(t), ''[]''::jsonb) from t' into res;
    return jsonb_build_object('rows', res, 'rowcount', jsonb_array_length(res));
  else
    execute q;
    get diagnostics n = row_count;
    return jsonb_build_object('rows', '[]'::jsonb, 'rowcount', n);
  end if;
end
$$;

revoke all on function public.simangga_sql(text) from public;
do $$ begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on function public.simangga_sql(text) from anon, authenticated;
  end if;
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    grant execute on function public.simangga_sql(text) to service_role;
  end if;
end $$;

-- Bucket privat untuk foto (juga dibuat otomatis oleh aplikasi bila belum ada)
do $$ begin
  if exists (select 1 from information_schema.tables where table_schema = 'storage' and table_name = 'buckets') then
    insert into storage.buckets (id, name, public) values ('simangga-uploads', 'simangga-uploads', false)
    on conflict (id) do nothing;
  end if;
end $$;
