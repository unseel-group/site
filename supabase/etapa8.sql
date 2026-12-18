-- =====================================================================
-- UNSEEL · ETAPA 8 · Convites por e-mail para quem ainda não tem conta
-- Cole tudo no Supabase: SQL Editor → New query → Run.
-- Pode rodar de novo sem problema (não apaga dados).
--
-- Como funciona:
--  1. A coordenação (ou quem pode cuidar da "Equipe") clica em "Convidar"
--     e escreve o e-mail da pessoa.
--  2. O robô do GitHub (o mesmo dos avisos, a cada 15 min) manda o e-mail
--     de convite pelo Gmail do UNSEEL.
--  3. A pessoa clica no link, faz o cadastro com aquele e-mail e, assim que
--     confirma o e-mail, já entra aprovada. Se ela estava em "Pessoas sem
--     conta", os dados e a foto passam para o perfil novo, sem duplicar.
-- =====================================================================

create table if not exists public.convites (
  id          uuid primary key default gen_random_uuid(),
  email       text not null check (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  nome        text not null default '',
  mensagem    text not null default '',
  externa_id  uuid references public.pessoas_externas (id) on delete set null,
  criado_por  uuid references public.perfis (id) on delete set null default auth.uid(),
  criado_em   timestamptz not null default now(),
  enviado_em  timestamptz,
  aceito_em   timestamptz,
  perfil_id   uuid references public.perfis (id) on delete set null
);
-- um convite em aberto por e-mail
create unique index if not exists convites_email_aberto on public.convites (lower(email)) where aceito_em is null;

alter table public.convites enable row level security;
drop policy if exists "convites: ver" on public.convites;
create policy "convites: ver" on public.convites for select to authenticated using (public.tem_permissao('equipe'));
drop policy if exists "convites: criar" on public.convites;
create policy "convites: criar" on public.convites for insert to authenticated with check (public.tem_permissao('equipe'));
drop policy if exists "convites: editar" on public.convites;
create policy "convites: editar" on public.convites for update to authenticated
  using (public.tem_permissao('equipe')) with check (public.tem_permissao('equipe'));
drop policy if exists "convites: apagar" on public.convites;
create policy "convites: apagar" on public.convites for delete to authenticated using (public.tem_permissao('equipe'));

-- A página de cadastro usa isto para já preencher nome e e-mail de quem abriu o link
create or replace function public.convite_info(c uuid)
returns table (nome text, email text)
language sql stable security definer set search_path = public as $$
  select v.nome, v.email from public.convites v where v.id = c and v.aceito_em is null;
$$;
grant execute on function public.convite_info(uuid) to anon, authenticated;

-- Quando a conta do e-mail convidado é confirmada: aprova e junta com a pessoa sem conta
create or replace function public.aceitar_convite() returns trigger
language plpgsql security definer set search_path = public as $$
declare
  c public.convites;
  e public.pessoas_externas;
begin
  if new.email_confirmed_at is null then return new; end if;
  if tg_op = 'UPDATE' and old.email_confirmed_at is not null then return new; end if;

  select * into c from public.convites
   where lower(email) = lower(new.email) and aceito_em is null
   order by criado_em desc limit 1;
  if not found then return new; end if;

  if c.externa_id is not null then
    select * into e from public.pessoas_externas where id = c.externa_id;
  end if;

  update public.perfis p set
    status        = case when p.status = 'pendente' then 'aprovado' else p.status end,
    nome          = case when coalesce(p.nome, '') = '' then coalesce(nullif(e.nome, ''), c.nome, '') else p.nome end,
    foto_url      = case when coalesce(p.foto_url, '') = '' then coalesce(e.foto_url, '') else p.foto_url end,
    nivel         = case when coalesce(p.nivel, '') = '' then coalesce(e.nivel, '') else p.nivel end,
    vinculo       = case when coalesce(p.vinculo, '') = '' then coalesce(e.vinculo, '') else p.vinculo end,
    tema          = case when coalesce(p.tema, '') = '' then coalesce(e.tema, '') else p.tema end,
    lattes        = case when coalesce(p.lattes, '') = '' then coalesce(e.lattes, '') else p.lattes end,
    orcid         = case when coalesce(p.orcid, '') = '' then coalesce(e.orcid, '') else p.orcid end,
    researchgate  = case when coalesce(p.researchgate, '') = '' then coalesce(e.researchgate, '') else p.researchgate end,
    linkedin      = case when coalesce(p.linkedin, '') = '' then coalesce(e.linkedin, '') else p.linkedin end,
    scholar       = case when coalesce(p.scholar, '') = '' then coalesce(e.scholar, '') else p.scholar end,
    ano_entrada   = coalesce(p.ano_entrada, e.ano_entrada),
    defesa_data   = case when coalesce(p.defesa_data, '') = '' then coalesce(e.defesa_data, '') else p.defesa_data end,
    email_publico = case when coalesce(p.email_publico, '') = '' then coalesce(e.email_publico, '') else p.email_publico end
  where p.id = new.id;

  update public.convites set aceito_em = now(), perfil_id = new.id
   where lower(email) = lower(new.email) and aceito_em is null;

  if e.id is not null then
    delete from public.pessoas_externas where id = e.id;
  end if;
  return new;
end $$;

-- o nome começa com "zz" para rodar depois dos outros gatilhos de cadastro
drop trigger if exists zz_aceitar_convite on auth.users;
create trigger zz_aceitar_convite after insert or update of email_confirmed_at on auth.users
  for each row execute function public.aceitar_convite();
