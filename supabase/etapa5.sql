-- =====================================================================
-- UNSEEL · ETAPA 5 · Posts do Instagram dos projetos no site
-- Cole tudo no Supabase: SQL Editor → New query → Run. Pode rodar de novo.
-- =====================================================================

create table if not exists public.instagram_contas (
  usuario           text primary key,             -- ex.: projetocope (sem @)
  token             text,                         -- chave de acesso (nunca sai do banco para o site)
  token_renovado_em timestamptz,
  posts             jsonb not null default '[]',
  posts_em          timestamptz,
  erro              text
);
alter table public.instagram_contas enable row level security;
-- nenhuma política: ninguém lê a tabela direto; só pelas funções abaixo e pela função "instagram"

-- a coordenação cola a chave de acesso pela Área de membros
create or replace function public.salvar_token_instagram(u text, tk text) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not public.eh_coordenacao() then raise exception 'Só a coordenação pode conectar contas do Instagram.'; end if;
  u := lower(regexp_replace(coalesce(u, ''), '^@', ''));
  if u !~ '^[a-z0-9._]{1,30}$' then raise exception 'Nome de usuário inválido.'; end if;
  insert into public.instagram_contas (usuario, token, token_renovado_em, posts_em, erro)
  values (u, trim(tk), now(), null, null)
  on conflict (usuario) do update set token = excluded.token, token_renovado_em = now(), posts_em = null, erro = null;
end $$;
revoke all on function public.salvar_token_instagram(text, text) from public;
grant execute on function public.salvar_token_instagram(text, text) to authenticated;

-- situação de cada conta (para a coordenação ver se está conectada)
create or replace function public.instagram_situacao()
returns table (usuario text, conectada boolean, token_renovado_em timestamptz, posts_em timestamptz, qtd int, erro text)
language sql stable security definer set search_path = public as $$
  select c.usuario, c.token is not null, c.token_renovado_em, c.posts_em, jsonb_array_length(c.posts), c.erro
  from public.instagram_contas c where public.eh_coordenacao();
$$;
grant execute on function public.instagram_situacao() to authenticated;

-- o que o site público lê: só os posts, nunca a chave
create or replace function public.instagram_publico()
returns table (usuario text, posts jsonb, posts_em timestamptz)
language sql stable security definer set search_path = public as $$
  select usuario, posts, posts_em from public.instagram_contas where jsonb_array_length(posts) > 0;
$$;
grant execute on function public.instagram_publico() to anon, authenticated;
