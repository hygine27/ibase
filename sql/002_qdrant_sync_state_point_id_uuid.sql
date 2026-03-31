-- iBase PostgreSQL migration
-- Module: IB-PG
-- Purpose:
-- 1. Align public.qdrant_sync_state.point_id with Qdrant's accepted point-id types.
-- 2. Freeze point_id as PostgreSQL uuid while keeping chunk_id as the business identity.
-- 3. Fail fast if existing point_id values are not UUID-castable.

do $$
begin
    if exists (
        select 1
        from information_schema.columns
        where table_schema = 'public'
          and table_name = 'qdrant_sync_state'
          and column_name = 'point_id'
          and data_type = 'uuid'
    ) then
        raise notice 'public.qdrant_sync_state.point_id is already uuid; skipping migration';
        return;
    end if;

    if exists (
        select 1
        from public.qdrant_sync_state
        where point_id !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'
    ) then
        raise exception
            using message = 'qdrant_sync_state.point_id contains non-UUID values; aborting uuid migration';
    end if;
end $$;

alter table public.qdrant_sync_state
    alter column point_id type uuid
    using point_id::uuid;
