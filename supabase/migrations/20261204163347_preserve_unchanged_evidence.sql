-- A concurrent retry for an unchanged document must preserve existing chunk IDs.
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
     and previous.available then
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
