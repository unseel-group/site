-- =====================================================================
-- UNSEEL · ETAPA 7 · O site inteiro editável + "Editor do site"
-- Cole tudo no Supabase: SQL Editor → New query → Run. Pode rodar de novo.
-- Precisa das etapas 1, 2 e 4.
-- =====================================================================

-- novas partes editáveis: agenda (eventos manuais)
alter table public.conteudo drop constraint if exists conteudo_chave_check;
alter table public.conteudo add constraint conteudo_chave_check
  check (chave in ('site', 'galeria', 'biblioteca', 'coordenador', 'projetos', 'dados', 'pesquisas', 'publicacoes-manuais', 'agenda'));

-- quem pode editar cada parte:
--   coordenação → tudo
--   permissão "site" (Editor do site) → tudo em Editar o site
--   as outras permissões → só a própria área
create or replace function public.pode_editar_conteudo(c text) returns boolean
language sql stable security definer set search_path = public as $$
  select public.eh_coordenacao() or public.tem_permissao('site') or case
    when c = 'biblioteca' then public.tem_permissao('biblioteca')
    when c = 'projetos' then public.tem_permissao('projetos')
    when c in ('dados', 'pesquisas') then public.tem_permissao('dados')
    when c = 'publicacoes-manuais' then public.tem_permissao('noticias')
    when c = 'agenda' then public.tem_permissao('agenda')
    else false end;
$$;
grant execute on function public.pode_editar_conteudo(text) to authenticated;
