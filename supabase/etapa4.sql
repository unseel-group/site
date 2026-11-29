-- =====================================================================
-- UNSEEL · ETAPA 4 · Editar o site pela Área de membros
-- Cole tudo no Supabase: SQL Editor → New query → Run.
-- Pode rodar de novo sem problema. Precisa das etapas 1 e 2.
-- =====================================================================

-- 1) Conteúdo do site (cada parte do site é um "bloco") ----------------------
create table if not exists public.conteudo (
  chave          text primary key
                 check (chave in ('site', 'galeria', 'biblioteca', 'coordenador', 'projetos', 'dados', 'pesquisas', 'publicacoes-manuais')),
  dados          jsonb not null,
  atualizado_em  timestamptz not null default now(),
  atualizado_por uuid references public.perfis (id) on delete set null
);

-- quem pode editar cada parte: a coordenação sempre; os outros pela permissão da área
create or replace function public.pode_editar_conteudo(c text) returns boolean
language sql stable security definer set search_path = public as $$
  select case
    when c in ('site', 'galeria', 'coordenador') then public.eh_coordenacao()
    when c = 'biblioteca' then public.tem_permissao('biblioteca')
    when c = 'projetos' then public.tem_permissao('projetos')
    when c in ('dados', 'pesquisas') then public.tem_permissao('dados')
    when c = 'publicacoes-manuais' then public.tem_permissao('noticias')
    else false end;
$$;
grant execute on function public.pode_editar_conteudo(text) to authenticated;

-- histórico: cada vez que alguém salva, a versão anterior fica guardada
create table if not exists public.conteudo_historico (
  id          bigint generated always as identity primary key,
  chave       text not null,
  dados       jsonb not null,
  salvo_em    timestamptz not null,
  salvo_por   uuid,
  guardado_em timestamptz not null default now()
);
create index if not exists historico_chave on public.conteudo_historico (chave, guardado_em desc);

create or replace function public.antes_de_salvar_conteudo() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  new.atualizado_em := now();
  new.atualizado_por := coalesce(auth.uid(), new.atualizado_por);
  if tg_op = 'UPDATE' then
    insert into public.conteudo_historico (chave, dados, salvo_em, salvo_por)
    values (old.chave, old.dados, old.atualizado_em, old.atualizado_por);
    -- guarda só as 30 versões mais recentes de cada parte
    delete from public.conteudo_historico h
    where h.chave = old.chave
      and h.id not in (select id from public.conteudo_historico where chave = old.chave order by guardado_em desc limit 30);
  end if;
  return new;
end $$;
drop trigger if exists antes_de_salvar_conteudo on public.conteudo;
create trigger antes_de_salvar_conteudo before insert or update on public.conteudo
  for each row execute function public.antes_de_salvar_conteudo();

alter table public.conteudo enable row level security;
alter table public.conteudo_historico enable row level security;

drop policy if exists "conteudo: todos leem" on public.conteudo;
create policy "conteudo: todos leem" on public.conteudo for select to anon, authenticated using (true);
drop policy if exists "conteudo: criar" on public.conteudo;
create policy "conteudo: criar" on public.conteudo for insert to authenticated with check (public.pode_editar_conteudo(chave));
drop policy if exists "conteudo: editar" on public.conteudo;
create policy "conteudo: editar" on public.conteudo for update to authenticated
  using (public.pode_editar_conteudo(chave)) with check (public.pode_editar_conteudo(chave));

drop policy if exists "historico: ver" on public.conteudo_historico;
create policy "historico: ver" on public.conteudo_historico for select to authenticated using (public.pode_editar_conteudo(chave));

grant select on public.conteudo to anon;

-- 2) Pasta pública de arquivos do site (fotos do carrossel, Biblioteca…) ----
--    Limite de 50 MB por arquivo (o plano gratuito tem 1 GB no total).
insert into storage.buckets (id, name, public, file_size_limit)
values ('site', 'site', true, 52428800)
on conflict (id) do update set public = true, file_size_limit = 52428800;

-- a primeira pasta do caminho diz de que parte do site é o arquivo (ex.: biblioteca/2026/arquivo.pdf)
drop policy if exists "site: enviar" on storage.objects;
create policy "site: enviar" on storage.objects for insert to authenticated
  with check (bucket_id = 'site' and public.pode_editar_conteudo((storage.foldername(name))[1]));
drop policy if exists "site: trocar" on storage.objects;
create policy "site: trocar" on storage.objects for update to authenticated
  using (bucket_id = 'site' and public.pode_editar_conteudo((storage.foldername(name))[1]));
drop policy if exists "site: apagar" on storage.objects;
create policy "site: apagar" on storage.objects for delete to authenticated
  using (bucket_id = 'site' and public.pode_editar_conteudo((storage.foldername(name))[1]));
