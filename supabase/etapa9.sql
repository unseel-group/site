-- =====================================================================
-- UNSEEL · ETAPA 9 · Contadores de acessos e downloads dos arquivos
-- Cole tudo no Supabase: SQL Editor → New query → Run.
-- Pode rodar de novo sem problema (não apaga dados).
--
-- Cada arquivo ou link do site tem dois números:
--   acessos   = quantas vezes alguém abriu / viu / assistiu
--   downloads = quantas vezes alguém baixou
-- O site conta uma vez por dia por navegador (recarregar a página não infla o número).
-- =====================================================================

create table if not exists public.contadores (
  chave         text primary key check (length(chave) between 1 and 600),
  acessos       bigint not null default 0,
  downloads     bigint not null default 0,
  atualizado_em timestamptz not null default now()
);

alter table public.contadores enable row level security;
drop policy if exists "contadores: todos veem" on public.contadores;
create policy "contadores: todos veem" on public.contadores for select to anon, authenticated using (true);
grant select on public.contadores to anon, authenticated;
-- ninguém escreve direto na tabela: só pela função abaixo, que soma 1 (sem política de insert/update)

create or replace function public.contar(c text, tipo text)
returns void language plpgsql security definer set search_path = public as $$
begin
  if c is null or length(c) < 1 or length(c) > 600 or tipo not in ('acesso', 'download') then return; end if;
  insert into public.contadores as k (chave, acessos, downloads)
  values (c, (tipo = 'acesso')::int, (tipo = 'download')::int)
  on conflict (chave) do update set
    acessos = k.acessos + (tipo = 'acesso')::int,
    downloads = k.downloads + (tipo = 'download')::int,
    atualizado_em = now();
end $$;
revoke all on function public.contar(text, text) from public;
grant execute on function public.contar(text, text) to anon, authenticated;
