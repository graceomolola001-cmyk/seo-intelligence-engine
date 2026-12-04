-- Preserve the existing document and chunk tables. Only explicitly licensed rows are served.
alter table public.documents
  add column if not exists license text,
  add column if not exists source_updated_at date,
  add column if not exists checked_at timestamptz,
  add column if not exists available boolean not null default false;
alter table public.chunks add column if not exists search_vector tsvector
  generated always as (to_tsvector('english',content)) stored;
create index if not exists chunks_search_idx on public.chunks using gin(search_vector);
create table if not exists public.seo_revisions (
  id bigint generated always as identity primary key,
  document_id uuid not null references public.documents(id),
  title text not null,
  content text not null,
  content_hash text not null,
  source_updated_at date,
  superseded_at timestamptz not null default now()
);
create table if not exists public.seo_bootstrap_tokens (
  token_hash text primary key,
  expires_at timestamptz not null
);
create table if not exists public.seo_usage (
  day date primary key,
  requests integer not null
);
alter table public.seo_revisions enable row level security;
alter table public.seo_bootstrap_tokens enable row level security;
alter table public.seo_usage enable row level security;
revoke all on public.documents,public.chunks,public.seo_revisions,public.seo_bootstrap_tokens,public.seo_usage from public,anon,authenticated;
grant select,insert,update,delete on public.documents,public.chunks,public.seo_revisions,public.seo_usage to service_role;
grant select on public.seo_bootstrap_tokens to service_role;
grant usage on sequence public.seo_revisions_id_seq to service_role;

create or replace function public.seo_read_budget()
returns boolean language sql security invoker set search_path = '' as $$
  with claim as (
    insert into public.seo_usage(day,requests) values (current_date,1)
    on conflict(day) do update set requests=seo_usage.requests+1
    where seo_usage.requests < 750 returning 1
  ) select exists(select 1 from claim);
$$;

create or replace function public.seo_ingest(p jsonb, parts jsonb)
returns text language plpgsql security invoker set search_path = '' as $$
declare
  previous public.documents%rowtype;
  doc_id uuid;
  hash text := encode(extensions.digest(p->>'content','sha256'),'hex');
begin
  perform pg_catalog.pg_advisory_xact_lock(238917,1);
  select * into previous from public.documents where source_url=p->>'url' for update;
  if p->>'state'='withdraw' then
    update public.documents set available=false, checked_at=now() where id=previous.id;
    return 'withdrawn';
  end if;
  if exists(select 1 from public.documents
            where content_hash=hash and source_url<>p->>'url' and available) then
    update public.documents set available=false,checked_at=now() where id=previous.id;
    return 'duplicate';
  end if;
  if previous.id is not null and previous.content_hash=hash
     and previous.available and jsonb_array_length(parts)=0 then
    update public.documents set checked_at=now(),title=p->>'title',
      source_updated_at=(p->>'updated_at')::date where id=previous.id;
    return 'unchanged';
  end if;
  if jsonb_array_length(parts)=0 then
    return 'retry_with_chunks';
  end if;
  if previous.id is not null and previous.content_hash<>hash then
    insert into public.seo_revisions(document_id,title,content,content_hash,source_updated_at)
    values(previous.id,previous.title,previous.content,previous.content_hash,previous.source_updated_at);
  end if;
  insert into public.documents(title,source_url,publisher,content,content_hash,license,source_updated_at,checked_at,available)
  values(p->>'title',p->>'url','Google Search Central',p->>'content',hash,'CC BY 4.0',(p->>'updated_at')::date,now(),true)
  on conflict(source_url) do update set title=excluded.title,publisher=excluded.publisher,content=excluded.content,
    content_hash=excluded.content_hash,license=excluded.license,source_updated_at=excluded.source_updated_at,
    checked_at=excluded.checked_at,available=true
  returning id into doc_id;
  delete from public.chunks where document_id=doc_id;
  insert into public.chunks(document_id,chunk_index,content,chunk_hash,embedding,embedding_model)
  select doc_id,(x.ordinality-1)::int,x.value->>'text',
    encode(extensions.digest(x.value->>'text','sha256'),'hex'),
    (x.value->>'embedding')::extensions.vector,'gte-small'
  from jsonb_array_elements(parts) with ordinality as x(value,ordinality);
  return case when previous.id is null then 'inserted' else 'updated' end;
end;
$$;

create or replace function public.seo_search(q text, v extensions.vector, take integer default 6)
returns table(id uuid,title text,url text,publisher text,updated_at date,license text,excerpt text,
              score double precision,similarity double precision,keyword boolean,authority double precision)
language sql stable security invoker set search_path = '' as $$
  with query as (select websearch_to_tsquery('english',q) as ts),
  corpus as materialized (
    select c.id,c.document_id,c.content,c.search_vector,
      1-(c.embedding operator(extensions.<=>) v) as sim,
      ts_rank_cd(c.search_vector,query.ts) as relevance,
      ts_rank_cd(to_tsvector('english',d.title),query.ts) as title_relevance
    from public.chunks c join public.documents d on d.id=c.document_id cross join query
    where d.available and d.license='CC BY 4.0' and c.embedding_model='gte-small' and c.embedding is not null
  ),
  semantic as (
    select id,row_number() over(order by sim desc,id) as rank from corpus where sim>=0.53 limit 48
  ),
  lexical as (
    select id,row_number() over(order by relevance+title_relevance desc,id) as rank
    from corpus where relevance>0 or title_relevance>0 limit 48
  ),
  fused as (
    select coalesce(s.id,l.id) as id,
      coalesce(1.0/(30+s.rank),0)+coalesce(1.0/(30+l.rank),0) as rrf
    from semantic s full join lexical l on l.id=s.id
  ),
  scored as (
    select c.id,d.title,d.source_url as url,d.publisher,d.source_updated_at as updated_at,d.license,c.content as excerpt,
      (f.rrf + c.sim*0.018 + 0.004 * (case when d.publisher='Google Search Central' then 1.0 else 0.6 end)
       + case when d.source_updated_at is null then 0 else 0.004/(1+greatest(0,current_date-d.source_updated_at)/365.0) end
      )::double precision as score,
      c.sim as similarity,(c.relevance>0 or c.title_relevance>0) as keyword,
      (case when d.publisher='Google Search Central' then 1.0 else 0.6 end)::double precision as authority,
      row_number() over (partition by d.id order by c.relevance * 0.006 + c.sim * 0.018 + f.rrf desc,c.id) as per_doc
    from fused f join corpus c on c.id=f.id join public.documents d on d.id=c.document_id
  )
  select s.id,s.title,s.url,s.publisher,s.updated_at,s.license,s.excerpt,s.score,s.similarity,s.keyword,s.authority
  from scored s where per_doc<=2 order by s.score desc,s.id limit greatest(1,least(take,10));
$$;
revoke execute on function public.seo_read_budget(),public.seo_ingest(jsonb,jsonb),public.seo_search(text,extensions.vector,integer) from public,anon,authenticated;
grant execute on function public.seo_read_budget(),public.seo_ingest(jsonb,jsonb),public.seo_search(text,extensions.vector,integer) to service_role;
