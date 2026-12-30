-- Apply only in a dedicated Supabase project. No secrets in source.
create extension if not exists http with schema extensions;
create extension if not exists pg_cron with schema pg_catalog;
create schema tver_watchdog;
revoke all on schema tver_watchdog from public, anon, authenticated;
create table tver_watchdog.state (
  id integer primary key check(id=1),
  last_check timestamptz,
  generated_at timestamptz,
  last_attempt timestamptz,
  result text not null default 'setup'
);
alter table tver_watchdog.state enable row level security;
revoke all on tver_watchdog.state from public, anon, authenticated;
insert into tver_watchdog.state(id) values(1);

create function tver_watchdog.decide(generated timestamptz, checked timestamptz, active boolean, recent timestamptz, reserved timestamptz)
returns text language sql immutable security invoker set search_path=pg_catalog as $$
  select case
    when generated is null or generated > checked + interval '1 minute' then 'invalid-time'
    when checked - generated < interval '15 minutes' then 'fresh'
    when active is null then 'unknown-runs'
    when active then 'active'
    when recent is not null and checked - recent < interval '10 minutes' then 'recent-run'
    when reserved is not null and checked - reserved < interval '10 minutes' then 'dispatch-cooldown'
    else 'dispatch'
  end
$$;

create function tver_watchdog.github(method text, endpoint text, token text, accept_value text default 'application/vnd.github+json', body text default null)
returns extensions.http_response language plpgsql security invoker set search_path=pg_catalog,extensions as $$
declare h extensions.http_header[]; response extensions.http_response;
begin
  if not (
    (method='GET' and endpoint in ('/contents/tver/live_status.json?ref=main','/actions/workflows/update_tver_live.yml/runs?branch=main&per_page=1','/actions/workflows/update_tver_live.yml/runs?branch=main&per_page=1&status=queued','/actions/workflows/update_tver_live.yml/runs?branch=main&per_page=1&status=in_progress','/actions/workflows/update_tver_live.yml/runs?branch=main&per_page=1&status=waiting','/actions/workflows/update_tver_live.yml/runs?branch=main&per_page=1&status=requested','/actions/workflows/update_tver_live.yml/runs?branch=main&per_page=1&status=pending'))
    or (method='POST' and endpoint='/actions/workflows/update_tver_live.yml/dispatches' and token is not null and body::jsonb='{"ref":"main"}'::jsonb)
  ) then raise exception 'unsupported endpoint'; end if;
  h := array[extensions.http_header('Accept',accept_value),extensions.http_header('User-Agent','freewifi-tver-watchdog'),extensions.http_header('X-GitHub-Api-Version','2022-11-28'),extensions.http_header('Cache-Control','no-cache')];
  if token is not null then h := array_append(h,extensions.http_header('Authorization','Bearer '||token)); end if;
  perform extensions.http_reset_curlopt();
  perform extensions.http_set_curlopt('CURLOPT_TIMEOUT_MS','5000');
  select * into response from extensions.http(row(method::extensions.http_method,'https://api.github.com/repos/ajiousama/himitsu'||endpoint,h,case when method='POST' then 'application/json' else null end,body)::extensions.http_request);
  perform extensions.http_reset_curlopt();
  return response;
exception when others then
  perform extensions.http_reset_curlopt();
  raise exception 'GitHub request failed';
end $$;

create function tver_watchdog.run_check()
returns text language plpgsql security invoker
set search_path=pg_catalog,extensions,tver_watchdog
as $$
declare
  g timestamptz; current_time_utc timestamptz; latest timestamptz; reserved timestamptz;
  resp extensions.http_response; data jsonb; run_row jsonb; token text;
  status_name text; outcome text := 'check-error'; active boolean := false;
  workflow text := '/actions/workflows/update_tver_live.yml';
begin
  if not pg_try_advisory_xact_lock(21485317,20261230) then return 'already-checking'; end if;
  select last_attempt into reserved from tver_watchdog.state where id=1;
  <<monitor>>
  begin
    -- Public authenticated-free status check only; use authenticated API again on stale condition.
    resp := tver_watchdog.github('GET','/contents/tver/live_status.json?ref=main',null,'application/vnd.github.raw+json');
    if resp.status<>200 then outcome:='catalogue-http-'||resp.status; exit monitor; end if;
    g := (resp.content::jsonb->>'generated_at')::timestamptz;
    outcome := tver_watchdog.decide(g,clock_timestamp(),false,null,null);
    if outcome<>'dispatch' then exit monitor; end if;
    select decrypted_secret into token from vault.decrypted_secrets where name='tver_github_actions_token' limit 1;
    if token is null or length(token)<10 then outcome:='secret-missing'; exit monitor; end if;
    -- Before any POST, verify the actual latest catalogue with auth to avoid stale cache.
    resp := tver_watchdog.github('GET','/contents/tver/live_status.json?ref=main',token,'application/vnd.github.raw+json');
    if resp.status<>200 then outcome:='catalogue-http-'||resp.status; exit monitor; end if;
    g := (resp.content::jsonb->>'generated_at')::timestamptz;
    outcome := tver_watchdog.decide(g,clock_timestamp(),false,null,reserved);
    if outcome<>'dispatch' then exit monitor; end if;
    foreach status_name in array array['queued','in_progress','waiting','requested','pending'] loop
      resp := tver_watchdog.github('GET',workflow||'/runs?branch=main&per_page=1&status='||status_name,token);
      if resp.status<>200 then outcome:='runs-http-'||resp.status; exit monitor; end if;
      data:=resp.content::jsonb;
      if jsonb_typeof(data->'total_count') is distinct from 'number' or jsonb_typeof(data->'workflow_runs') is distinct from 'array' then outcome:='invalid-runs'; exit monitor; end if;
      if (data->>'total_count')::int>0 then outcome:='active'; exit monitor; end if;
    end loop;
    resp := tver_watchdog.github('GET',workflow||'/runs?branch=main&per_page=1',token);
    if resp.status<>200 then outcome:='runs-http-'||resp.status; exit monitor; end if;
    data:=resp.content::jsonb;
    if jsonb_typeof(data->'workflow_runs') is distinct from 'array' then outcome:='invalid-runs'; exit monitor; end if;
    run_row:=data->'workflow_runs'->0;
    if run_row is not null then
      if run_row->>'status' is distinct from 'completed' then outcome:='active'; exit monitor; end if;
      latest:=(run_row->>'created_at')::timestamptz;
      if latest is null then outcome:='invalid-runs'; exit monitor; end if;
    end if;
    outcome:=tver_watchdog.decide(g,clock_timestamp(),false,latest,reserved);
    if outcome<>'dispatch' then exit monitor; end if;
    -- Second active check immediately before reservation; stop on any unknown response.
    foreach status_name in array array['queued','in_progress','waiting','requested','pending'] loop
      resp := tver_watchdog.github('GET',workflow||'/runs?branch=main&per_page=1&status='||status_name,token);
      if resp.status<>200 then outcome:='runs-http-'||resp.status; exit monitor; end if;
      data:=resp.content::jsonb;
      if jsonb_typeof(data->'total_count') is distinct from 'number' or jsonb_typeof(data->'workflow_runs') is distinct from 'array' then outcome:='invalid-runs'; exit monitor; end if;
      if (data->>'total_count')::int>0 then outcome:='active'; exit monitor; end if;
    end loop;
    resp := tver_watchdog.github('GET','/contents/tver/live_status.json?ref=main',token,'application/vnd.github.raw+json');
    if resp.status<>200 then outcome:='catalogue-http-'||resp.status; exit monitor; end if;
    g := (resp.content::jsonb->>'generated_at')::timestamptz;
    outcome:=tver_watchdog.decide(g,clock_timestamp(),false,latest,reserved);
    if outcome<>'dispatch' then exit monitor; end if;
    update tver_watchdog.state set last_attempt=clock_timestamp() where id=1;
    begin
      resp:=tver_watchdog.github('POST',workflow||'/dispatches',token,'application/vnd.github+json','{"ref":"main"}');
      outcome:=case when resp.status between 200 and 299 then 'dispatched' else 'dispatch-http-'||resp.status end;
    exception when others then outcome:='dispatch-uncertain'; end;
  exception when others then outcome:='check-error'; end monitor;
  update tver_watchdog.state set last_check=clock_timestamp(), generated_at=g, result=outcome where id=1;
  return outcome;
end $$;
revoke execute on all functions in schema tver_watchdog from public,anon,authenticated;
alter default privileges in schema tver_watchdog revoke execute on functions from public;

select cron.schedule('freewifi-tver-watchdog','*/5 * * * *','select tver_watchdog.run_check()');
