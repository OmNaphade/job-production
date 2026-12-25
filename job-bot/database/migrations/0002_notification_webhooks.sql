-- Store verified provider events with a provider event ID so retries are harmless.
create table public.notification_webhook_events (
    provider_event_id text primary key,
    provider text not null check (provider = 'resend'),
    event_type text not null,
    provider_message_id text,
    occurred_at timestamptz,
    received_at timestamptz not null default now()
);
alter table public.notification_webhook_events enable row level security;
revoke all on public.notification_webhook_events from anon, authenticated;

alter table public.notification_deliveries
    add column provider_event_id text references public.notification_webhook_events(provider_event_id) on delete set null;
create unique index notification_deliveries_provider_event_idx
    on public.notification_deliveries(provider_event_id, outbox_id)
    where provider_event_id is not null;

create or replace function public.apply_notification_webhook_event(p_event_id text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
    v_event public.notification_webhook_events%rowtype;
    v_batch_id uuid;
    v_user_id uuid;
    v_inserted integer;
begin
    select * into v_event from public.notification_webhook_events where provider_event_id = p_event_id;
    if not found or v_event.provider_message_id is null then
        return false;
    end if;

    select id, user_id into v_batch_id, v_user_id
    from public.notification_batches
    where provider_message_id = v_event.provider_message_id
    order by created_at desc
    limit 1;
    if v_batch_id is null then
        return false;
    end if;

    insert into public.notification_deliveries
        (outbox_id, provider, provider_message_id, state, occurred_at, provider_event_id)
    select id, 'resend', v_event.provider_message_id,
           case v_event.event_type
               when 'email.sent' then 'accepted'
               when 'email.delivery_delayed' then 'accepted'
               when 'email.delivered' then 'delivered'
               when 'email.bounced' then 'bounced'
               when 'email.complained' then 'complained'
               else 'failed'
           end,
           coalesce(v_event.occurred_at, v_event.received_at), p_event_id
    from public.notification_outbox
    where batch_id = v_batch_id
    on conflict (provider_event_id, outbox_id) where provider_event_id is not null do nothing;
    get diagnostics v_inserted = row_count;
    if v_inserted = 0 then
        return false;
    end if;

    -- A delayed webhook from an earlier event must not roll delivery state backward.
    if not exists (
        select 1 from public.notification_webhook_events later
        where later.provider_message_id = v_event.provider_message_id
          and coalesce(later.occurred_at, later.received_at) > coalesce(v_event.occurred_at, v_event.received_at)
    ) and v_event.event_type = 'email.delivered' then
        update public.notification_outbox set status = 'delivered', updated_at = pg_catalog.now()
        where batch_id = v_batch_id and status in ('accepted', 'delivered');
    elsif not exists (
        select 1 from public.notification_webhook_events later
        where later.provider_message_id = v_event.provider_message_id
          and coalesce(later.occurred_at, later.received_at) > coalesce(v_event.occurred_at, v_event.received_at)
    ) and v_event.event_type in ('email.bounced', 'email.complained', 'email.failed', 'email.suppressed') then
        update public.notification_outbox set status = 'failed', last_error = v_event.event_type,
            updated_at = pg_catalog.now()
        where batch_id = v_batch_id and status in ('accepted', 'delivered');
    end if;

    if v_event.event_type in ('email.bounced', 'email.complained') then
        update public.notification_preferences set enabled = false, frequency = 'off', updated_at = pg_catalog.now()
        where user_id = v_user_id;
    end if;
    return true;
end;
$$;
revoke all on function public.apply_notification_webhook_event(text) from public, anon, authenticated;

create or replace function public.record_notification_webhook(
    p_event_id text,
    p_event_type text,
    p_message_id text,
    p_occurred_at timestamptz,
    p_delivery_state text
) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
    v_inserted boolean;
begin
    if p_delivery_state not in ('accepted', 'delivered', 'bounced', 'complained', 'failed') then
        raise exception 'invalid notification delivery state';
    end if;
    insert into public.notification_webhook_events
        (provider_event_id, provider, event_type, provider_message_id, occurred_at)
    values (p_event_id, 'resend', p_event_type, p_message_id, p_occurred_at)
    on conflict (provider_event_id) do nothing;
    v_inserted := found;
    perform public.apply_notification_webhook_event(p_event_id);
    return v_inserted;
end;
$$;
revoke all on function public.record_notification_webhook(text, text, text, timestamptz, text)
    from public, anon, authenticated;
grant execute on function public.record_notification_webhook(text, text, text, timestamptz, text)
    to service_role;

create or replace function public.reconcile_notification_webhooks() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
    v_event_id text;
begin
    if old.provider_message_id is null and new.provider_message_id is not null then
        for v_event_id in
            select provider_event_id from public.notification_webhook_events
            where provider_message_id = new.provider_message_id
            order by coalesce(occurred_at, received_at)
        loop
            perform public.apply_notification_webhook_event(v_event_id);
        end loop;
    end if;
    return new;
end;
$$;
revoke all on function public.reconcile_notification_webhooks() from public, anon, authenticated;
create constraint trigger notification_batch_webhook_reconcile
    after update on public.notification_batches
    deferrable initially deferred
    for each row execute function public.reconcile_notification_webhooks();

