-- Phase 4.1: Supabase PostgreSQL Schema, Constraints, Indexes, RLS, and Grants
-- Target: Supabase PostgreSQL 15+
-- Apply via Supabase Dashboard -> SQL Editor (or Supabase CLI).

-- Extensions
create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- 1. profiles
-- ---------------------------------------------------------------------------
create table if not exists public.profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    display_name text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

alter table public.profiles enable row level security;

drop policy if exists "profiles_select_own" on public.profiles;
create policy "profiles_select_own"
    on public.profiles for select
    to authenticated
    using (auth.uid() = id);

drop policy if exists "profiles_insert_own" on public.profiles;
create policy "profiles_insert_own"
    on public.profiles for insert
    to authenticated
    with check (auth.uid() = id);

drop policy if exists "profiles_update_own" on public.profiles;
create policy "profiles_update_own"
    on public.profiles for update
    to authenticated
    using (auth.uid() = id)
    with check (auth.uid() = id);

drop policy if exists "profiles_delete_own" on public.profiles;
create policy "profiles_delete_own"
    on public.profiles for delete
    to authenticated
    using (auth.uid() = id);

-- ---------------------------------------------------------------------------
-- 2. conversations
-- ---------------------------------------------------------------------------
create table if not exists public.conversations (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    title text not null default 'New Conversation',
    archived boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint conversations_id_user_unique unique (id, user_id)
);

create index if not exists idx_conversations_user_updated
    on public.conversations (user_id, updated_at desc);

alter table public.conversations enable row level security;

drop policy if exists "conversations_select_own" on public.conversations;
create policy "conversations_select_own"
    on public.conversations for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "conversations_insert_own" on public.conversations;
create policy "conversations_insert_own"
    on public.conversations for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "conversations_update_own" on public.conversations;
create policy "conversations_update_own"
    on public.conversations for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "conversations_delete_own" on public.conversations;
create policy "conversations_delete_own"
    on public.conversations for delete
    to authenticated
    using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 3. messages (append-only per conversation, cascade-deleted with conversation)
-- ---------------------------------------------------------------------------
create table if not exists public.messages (
    id uuid primary key default gen_random_uuid(),
    conversation_id uuid not null,
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('user', 'assistant', 'system')),
    content text not null,
    message_type text not null default 'text'
        check (message_type in ('text', 'answer', 'clarification', 'approval', 'error', 'status')),
    answer_type text
        check (answer_type is null or answer_type in (
            'action_confirmation', 'direct_answer', 'summary', 'list',
            'table', 'clarification', 'partial', 'error'
        )),
    structured_payload jsonb,
    task_id text,
    created_at timestamptz not null default now(),
    constraint messages_conversation_owner_fk
        foreign key (conversation_id, user_id)
        references public.conversations (id, user_id)
        on delete cascade
);

create index if not exists idx_messages_conversation_created
    on public.messages (conversation_id, created_at asc);

create index if not exists idx_messages_user_created
    on public.messages (user_id, created_at desc);

alter table public.messages enable row level security;

drop policy if exists "messages_select_own" on public.messages;
create policy "messages_select_own"
    on public.messages for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "messages_insert_own" on public.messages;
create policy "messages_insert_own"
    on public.messages for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "messages_delete_own" on public.messages;
create policy "messages_delete_own"
    on public.messages for delete
    to authenticated
    using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 4. tasks
-- ---------------------------------------------------------------------------
create table if not exists public.tasks (
    id text primary key,
    user_id uuid not null references auth.users(id) on delete cascade,
    conversation_id uuid,
    goal text not null,
    status text not null check (status in (
        'created', 'running', 'paused', 'waiting_for_input',
        'waiting_for_approval', 'completed', 'partial', 'failed', 'cancelled'
    )),
    verified_outcome text not null default 'unknown'
        check (verified_outcome in ('success', 'partial', 'failed', 'cancelled', 'unknown')),
    answer text,
    answer_type text,
    failure_reason text,
    final_url text,
    started_at timestamptz not null default now(),
    completed_at timestamptz,
    updated_at timestamptz not null default now(),
    constraint tasks_id_user_unique unique (id, user_id),
    constraint tasks_conversation_owner_fk
        foreign key (conversation_id, user_id)
        references public.conversations (id, user_id)
        on delete cascade
);

create index if not exists idx_tasks_user_updated
    on public.tasks (user_id, updated_at desc);

create index if not exists idx_tasks_conversation
    on public.tasks (conversation_id, started_at desc);

alter table public.tasks enable row level security;

drop policy if exists "tasks_select_own" on public.tasks;
create policy "tasks_select_own"
    on public.tasks for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "tasks_insert_own" on public.tasks;
create policy "tasks_insert_own"
    on public.tasks for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "tasks_update_own" on public.tasks;
create policy "tasks_update_own"
    on public.tasks for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "tasks_delete_own" on public.tasks;
create policy "tasks_delete_own"
    on public.tasks for delete
    to authenticated
    using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 5. action_receipts (append-only; HMAC-attested by backend)
-- ---------------------------------------------------------------------------
create table if not exists public.action_receipts (
    id uuid primary key default gen_random_uuid(),
    task_id text not null,
    user_id uuid not null references auth.users(id) on delete cascade,
    step_index integer not null default 0,
    action_type text not null,
    target_description text not null default '',
    execution_status text not null check (execution_status in (
        'requested', 'dispatched', 'executed', 'failed', 'blocked'
    )),
    verification_status text not null check (verification_status in (
        'verified', 'unverified', 'failed', 'unknown'
    )),
    verification_evidence text not null default '',
    is_backend_verified boolean not null default false,
    attestation_hmac text,
    created_at timestamptz not null default now(),
    constraint action_receipts_task_owner_fk
        foreign key (task_id, user_id)
        references public.tasks (id, user_id)
        on delete cascade
);

create index if not exists idx_action_receipts_task
    on public.action_receipts (task_id, step_index asc);

create index if not exists idx_action_receipts_user_created
    on public.action_receipts (user_id, created_at desc);

alter table public.action_receipts enable row level security;

drop policy if exists "action_receipts_select_own" on public.action_receipts;
create policy "action_receipts_select_own"
    on public.action_receipts for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "action_receipts_insert_own" on public.action_receipts;
create policy "action_receipts_insert_own"
    on public.action_receipts for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "action_receipts_delete_own" on public.action_receipts;
create policy "action_receipts_delete_own"
    on public.action_receipts for delete
    to authenticated
    using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 6. user_memories (explicitly consented semantic memories)
-- ---------------------------------------------------------------------------
create table if not exists public.user_memories (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    category text not null check (category in ('preference', 'fact', 'workflow_hint', 'constraint')),
    memory_key text,
    content text not null,
    source text not null check (source in ('explicit_user', 'user_edit')),
    consent_status text not null default 'granted' check (consent_status in ('granted', 'revoked')),
    expires_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create unique index if not exists idx_user_memories_unique_key
    on public.user_memories (user_id, category, memory_key)
    where memory_key is not null;

create index if not exists idx_user_memories_user_updated
    on public.user_memories (user_id, updated_at desc);

alter table public.user_memories enable row level security;

drop policy if exists "user_memories_select_own" on public.user_memories;
create policy "user_memories_select_own"
    on public.user_memories for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "user_memories_insert_own" on public.user_memories;
create policy "user_memories_insert_own"
    on public.user_memories for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "user_memories_update_own" on public.user_memories;
create policy "user_memories_update_own"
    on public.user_memories for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "user_memories_delete_own" on public.user_memories;
create policy "user_memories_delete_own"
    on public.user_memories for delete
    to authenticated
    using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 7. user_settings
-- ---------------------------------------------------------------------------
create table if not exists public.user_settings (
    user_id uuid primary key references auth.users(id) on delete cascade,
    memory_enabled boolean not null default true,
    history_retention_days integer not null default 90
        check (history_retention_days between 1 and 3650),
    reduced_motion boolean not null default false,
    high_contrast boolean not null default false,
    verbose_announcements boolean not null default false,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

alter table public.user_settings enable row level security;

drop policy if exists "user_settings_select_own" on public.user_settings;
create policy "user_settings_select_own"
    on public.user_settings for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "user_settings_insert_own" on public.user_settings;
create policy "user_settings_insert_own"
    on public.user_settings for insert
    to authenticated
    with check (auth.uid() = user_id);

drop policy if exists "user_settings_update_own" on public.user_settings;
create policy "user_settings_update_own"
    on public.user_settings for update
    to authenticated
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

drop policy if exists "user_settings_delete_own" on public.user_settings;
create policy "user_settings_delete_own"
    on public.user_settings for delete
    to authenticated
    using (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 8. Updated-at triggers & auto-profile provisioning
-- ---------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists trg_profiles_updated_at on public.profiles;
create trigger trg_profiles_updated_at
    before update on public.profiles
    for each row execute function public.set_updated_at();

drop trigger if exists trg_conversations_updated_at on public.conversations;
create trigger trg_conversations_updated_at
    before update on public.conversations
    for each row execute function public.set_updated_at();

drop trigger if exists trg_tasks_updated_at on public.tasks;
create trigger trg_tasks_updated_at
    before update on public.tasks
    for each row execute function public.set_updated_at();

drop trigger if exists trg_user_memories_updated_at on public.user_memories;
create trigger trg_user_memories_updated_at
    before update on public.user_memories
    for each row execute function public.set_updated_at();

drop trigger if exists trg_user_settings_updated_at on public.user_settings;
create trigger trg_user_settings_updated_at
    before update on public.user_settings
    for each row execute function public.set_updated_at();

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.profiles (id, display_name)
    values (new.id, coalesce(new.raw_user_meta_data->>'display_name', split_part(new.email, '@', 1)))
    on conflict (id) do nothing;

    insert into public.user_settings (user_id)
    values (new.id)
    on conflict (user_id) do nothing;

    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------------------
-- 9. Explicit API Privileges (No anon access; least-privilege authenticated)
-- ---------------------------------------------------------------------------
revoke all on public.profiles, public.conversations, public.messages,
    public.tasks, public.action_receipts, public.user_memories, public.user_settings
    from anon, public;

grant select, insert, update, delete on public.profiles to authenticated;
grant select, insert, update, delete on public.conversations to authenticated;
grant select, insert, delete on public.messages to authenticated;
grant select, insert, update, delete on public.tasks to authenticated;
grant select, insert, delete on public.action_receipts to authenticated;
grant select, insert, update, delete on public.user_memories to authenticated;
grant select, insert, update, delete on public.user_settings to authenticated;
