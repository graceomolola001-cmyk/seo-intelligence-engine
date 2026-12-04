-- Keep automatic RLS enabled while removing unnecessary Data API execution grants.
do $$
begin
  if exists (
    select 1 from pg_event_trigger t
    where t.evtfoid=to_regprocedure('public.rls_auto_enable()')
  ) then
    revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
  end if;
end;
$$;
