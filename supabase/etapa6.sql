-- =====================================================================
-- UNSEEL · ETAPA 6
--  1) Atividades privadas: cada pessoa vê só as atividades em que é
--     responsável, quem criou ou participante marcada. A coordenação vê todas.
--  2) E-mail de contato público no cadastro (aparece na página da pessoa).
-- Cole tudo no Supabase: SQL Editor → New query → Run. Pode rodar de novo.
-- Precisa das etapas 1, 2 e 3.
-- =====================================================================

-- 1) quem pode ver uma atividade ------------------------------------------------
create or replace function public.pode_ver_atividade(aid uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select public.eh_coordenacao() or exists (
    select 1 from public.atividades a
    where a.id = aid and public.eh_membro_aprovado()
      and (a.responsavel = auth.uid() or a.criado_por = auth.uid() or auth.uid() = any (a.participantes))
  );
$$;
grant execute on function public.pode_ver_atividade(uuid) to authenticated;

drop policy if exists "atividades: ver" on public.atividades;
create policy "atividades: ver" on public.atividades for select to authenticated
  using (public.eh_coordenacao()
         or (public.eh_membro_aprovado() and (responsavel = auth.uid() or criado_por = auth.uid() or auth.uid() = any (participantes))));

drop policy if exists "comentarios: ver" on public.atividade_comentarios;
create policy "comentarios: ver" on public.atividade_comentarios for select to authenticated
  using (public.pode_ver_atividade(atividade_id));
drop policy if exists "comentarios: criar" on public.atividade_comentarios;
create policy "comentarios: criar" on public.atividade_comentarios for insert to authenticated
  with check (autor = auth.uid() and public.pode_ver_atividade(atividade_id));

drop policy if exists "anexos: ver" on public.atividade_anexos;
create policy "anexos: ver" on public.atividade_anexos for select to authenticated
  using (public.pode_ver_atividade(atividade_id));
drop policy if exists "anexos: criar" on public.atividade_anexos;
create policy "anexos: criar" on public.atividade_anexos for insert to authenticated
  with check (autor = auth.uid() and public.pode_ver_atividade(atividade_id));

-- arquivos anexados: o caminho começa pelo id da atividade (atividade/pessoa/arquivo)
drop policy if exists "anexos: abrir" on storage.objects;
create policy "anexos: abrir" on storage.objects for select to authenticated
  using (bucket_id = 'anexos' and public.pode_ver_atividade(((storage.foldername(name))[1])::uuid));
drop policy if exists "anexos: enviar" on storage.objects;
create policy "anexos: enviar" on storage.objects for insert to authenticated
  with check (bucket_id = 'anexos' and (storage.foldername(name))[2] = auth.uid()::text
              and public.pode_ver_atividade(((storage.foldername(name))[1])::uuid));

-- link do Google Agenda: "todas do grupo" só funciona para a coordenação
drop function if exists public.agenda_ics_dados(uuid, boolean);
create function public.agenda_ics_dados(t uuid, todas boolean default false)
returns table (id uuid, titulo text, descricao text, inicio date, fim date, hora_inicio time, hora_fim time,
               local text, link_meet text, status text, tipo text, responsavel text, atualizado_em timestamptz)
language sql stable security definer set search_path = public as $$
  with quem as (
    select p.id, (p.papel = 'coordenacao') as coord from public.agenda_tokens k join public.perfis p on p.id = k.perfil_id
    where k.token = t and p.status = 'aprovado'
  )
  select a.id, a.titulo, a.descricao, a.inicio, a.fim, a.hora_inicio, a.hora_fim, a.local, a.link_meet,
         a.status, a.tipo, coalesce(r.nome, ''), a.atualizado_em
  from public.atividades a
  join quem on true
  left join public.perfis r on r.id = a.responsavel
  where a.inicio >= current_date - 120
    and ((todas and quem.coord) or a.responsavel = quem.id or quem.id = any (a.participantes) or a.criado_por = quem.id);
$$;
revoke all on function public.agenda_ics_dados(uuid, boolean) from public;
grant execute on function public.agenda_ics_dados(uuid, boolean) to anon, authenticated;

-- 2) e-mail de contato público ---------------------------------------------------
alter table public.perfis add column if not exists email_publico text not null default '';
alter table public.pessoas_externas add column if not exists email_publico text not null default '';

-- o novo cadastro já grava o e-mail público informado no formulário
create or replace function public.novo_usuario_email_publico() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  update public.perfis set email_publico = coalesce(new.raw_user_meta_data ->> 'email_publico', '')
  where id = new.id and coalesce(email_publico, '') = '';
  return new;
end $$;
drop trigger if exists depois_novo_usuario_email on auth.users;
create trigger depois_novo_usuario_email after insert on auth.users
  for each row execute function public.novo_usuario_email_publico();

drop function if exists public.equipe_publica();
create function public.equipe_publica()
returns table (id text, origem text, nome text, foto_url text, nivel text, vinculo text, tema text,
               lattes text, orcid text, researchgate text, linkedin text, scholar text, ano_entrada int,
               defesa_data text, situacao text, papel text, email_publico text)
language sql stable security definer set search_path = public as $$
  -- a defesa PREVISTA e o e-mail de login não saem daqui
  select p.id::text, 'perfil', p.nome, p.foto_url, p.nivel, p.vinculo, p.tema, p.lattes, p.orcid, p.researchgate, p.linkedin, p.scholar,
         p.ano_entrada, p.defesa_data,
         case when p.status = 'concluido' then 'egresso' else 'ativo' end, p.papel, p.email_publico
  from public.perfis p
  where p.status in ('aprovado', 'concluido') and p.mostrar_no_site and p.nome <> ''
  union all
  select 'x-' || e.id::text, 'externa', e.nome, e.foto_url, e.nivel, e.vinculo, e.tema, e.lattes, e.orcid, e.researchgate, e.linkedin, e.scholar,
         e.ano_entrada, e.defesa_data, e.situacao, 'membro', e.email_publico
  from public.pessoas_externas e
  where e.mostrar_no_site;
$$;
grant execute on function public.equipe_publica() to anon, authenticated;

-- 3) Avisos por e-mail -------------------------------------------------------------
-- Quem é marcado numa atividade ou num comentário recebe um e-mail.
-- Um dia antes da atividade, responsável e participantes recebem um lembrete.
-- Quem envia os e-mails é o GitHub (arquivo .github/workflows/avisos.yml), pelo Gmail do UNSEEL.
alter table public.perfis add column if not exists avisos_email boolean not null default true;

create table if not exists public.notificacoes (
  id           bigint generated always as identity primary key,
  para         uuid not null references public.perfis (id) on delete cascade,
  de           uuid references public.perfis (id) on delete set null,
  tipo         text not null check (tipo in ('participante', 'responsavel', 'mencao', 'lembrete')),
  atividade_id uuid references public.atividades (id) on delete cascade,
  comentario_id uuid references public.atividade_comentarios (id) on delete cascade,
  dia          date not null default current_date,
  criado_em    timestamptz not null default now(),
  enviado_em   timestamptz
);
create index if not exists notificacoes_fila on public.notificacoes (enviado_em) where enviado_em is null;
create unique index if not exists notificacoes_lembrete_unico on public.notificacoes (para, atividade_id, dia) where tipo = 'lembrete';
alter table public.notificacoes enable row level security;
-- sem políticas: só o robô (chave secreta) lê e marca como enviada

-- marcou alguém na atividade (ou passou a responsabilidade) → aviso
create or replace function public.avisar_atividade() returns trigger
language plpgsql security definer set search_path = public as $$
declare novo uuid;
begin
  if coalesce(current_setting('unseel.via_comentario', true), '') = '1' then return new; end if;
  for novo in select unnest(new.participantes)
              except select unnest(case when tg_op = 'UPDATE' then old.participantes else '{}'::uuid[] end) loop
    if novo is distinct from auth.uid() and novo is distinct from new.responsavel then
      insert into public.notificacoes (para, de, tipo, atividade_id) values (novo, auth.uid(), 'participante', new.id);
    end if;
  end loop;
  if new.responsavel is not null and new.responsavel is distinct from auth.uid()
     and (tg_op = 'INSERT' or new.responsavel is distinct from old.responsavel) then
    insert into public.notificacoes (para, de, tipo, atividade_id) values (new.responsavel, auth.uid(), 'responsavel', new.id);
  end if;
  return new;
end $$;
drop trigger if exists depois_de_salvar_atividade on public.atividades;
create trigger depois_de_salvar_atividade after insert or update of participantes, responsavel on public.atividades
  for each row execute function public.avisar_atividade();

-- @ num comentário → a pessoa passa a ver a atividade e recebe aviso
create or replace function public.avisar_comentario() returns trigger
language plpgsql security definer set search_path = public as $$
declare m uuid; a public.atividades%rowtype;
begin
  select * into a from public.atividades where id = new.atividade_id;
  foreach m in array coalesce(new.mencoes, '{}') loop
    if m is distinct from new.autor then
      if m is distinct from a.responsavel and not (m = any (a.participantes)) then
        perform set_config('unseel.via_comentario', '1', true);
        update public.atividades set participantes = array_append(participantes, m) where id = new.atividade_id;
        perform set_config('unseel.via_comentario', '', true);
      end if;
      insert into public.notificacoes (para, de, tipo, atividade_id, comentario_id) values (m, new.autor, 'mencao', new.atividade_id, new.id);
    end if;
  end loop;
  return new;
end $$;
drop trigger if exists depois_de_comentar on public.atividade_comentarios;
create trigger depois_de_comentar after insert on public.atividade_comentarios
  for each row execute function public.avisar_comentario();

-- lembretes do dia seguinte (o robô chama esta função antes de enviar)
create or replace function public.gerar_lembretes() returns int
language plpgsql security definer set search_path = public as $$
declare amanha date := (now() at time zone 'America/Sao_Paulo')::date + 1; n int;
begin
  insert into public.notificacoes (para, tipo, atividade_id, dia)
  select distinct pessoa, 'lembrete', a.id, amanha
  from public.atividades a, unnest(array_append(a.participantes, a.responsavel)) as pessoa
  where a.inicio = amanha and a.status <> 'concluida' and pessoa is not null
  on conflict do nothing;
  get diagnostics n = row_count;
  return n;
end $$;
revoke all on function public.gerar_lembretes() from public, anon, authenticated;
