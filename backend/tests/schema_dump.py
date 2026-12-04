"""A normalized, comparable description of a database's schema, read from the Postgres catalogs.

Used by test_migrations.py to prove that every way of reaching the head revision builds the same schema. It covers
what `pg_dump --schema-only` would show for the public schema (extensions, tables and their columns, defaults,
generated columns, constraints with their names, indexes, views, sequences, functions, triggers and types), but
needs no client binaries and ignores column order (which differs between "created with the column" and "column
added later" and has no effect on the app, which always names its columns).
"""
from sqlalchemy import text
from sqlalchemy.engine import Connection

QUERIES = {
    "extensions": "SELECT extname FROM pg_extension WHERE extname <> 'plpgsql'",
    "columns": """
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
               pg_get_expr(d.adbin, d.adrelid), a.attgenerated, a.attidentity
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm') AND a.attnum > 0 AND NOT a.attisdropped""",
    "constraints": """
        SELECT c.relname, k.conname, k.contype, pg_get_constraintdef(k.oid)
        FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'""",
    "indexes": "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'",
    "views": "SELECT viewname, pg_get_viewdef(format('public.%I', viewname)::regclass) FROM pg_views "
             "WHERE schemaname = 'public'",
    "sequences": """
        SELECT s.sequencename, s.data_type::text, s.start_value, s.increment_by,
               (SELECT dc.relname || '.' || a.attname FROM pg_depend dp
                  JOIN pg_class dc ON dc.oid = dp.refobjid
                  JOIN pg_attribute a ON a.attrelid = dp.refobjid AND a.attnum = dp.refobjsubid
                WHERE dp.objid = format('public.%I', s.sequencename)::regclass AND dp.deptype IN ('a', 'i'))
        FROM pg_sequences s WHERE s.schemaname = 'public'""",
    "functions": """
        SELECT p.proname, pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid), md5(p.prosrc)
        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        LEFT JOIN pg_depend d ON d.objid = p.oid AND d.deptype = 'e'
        WHERE n.nspname = 'public' AND d.objid IS NULL""",  # extension-owned functions (pgvector's) are not ours
    "triggers": """
        SELECT c.relname, t.tgname, pg_get_triggerdef(t.oid)
        FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND NOT t.tgisinternal""",
    "types": """
        SELECT t.typname, t.typtype,
               (SELECT string_agg(e.enumlabel, ',' ORDER BY e.enumsortorder) FROM pg_enum e WHERE e.enumtypid = t.oid)
        FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
        LEFT JOIN pg_depend d ON d.objid = t.oid AND d.deptype = 'e'
        LEFT JOIN pg_class c ON c.oid = t.typrelid
        WHERE n.nspname = 'public' AND d.objid IS NULL AND t.typtype IN ('e', 'c', 'd')
          AND (c.oid IS NULL OR c.relkind = 'c')""",
}


def schema_snapshot(conn: Connection) -> dict[str, list[tuple]]:
    """{category: sorted rows}. Two databases with equal snapshots have the same public schema."""
    return {name: sorted(tuple(r) for r in conn.execute(text(sql)).all()) for name, sql in QUERIES.items()}


def snapshot_diff(a: dict[str, list[tuple]], b: dict[str, list[tuple]]) -> list[str]:
    """Human-readable differences (empty when equal): '-' only in a, '+' only in b."""
    out = []
    for name in QUERIES:
        sa, sb = set(a.get(name, ())), set(b.get(name, ()))
        out += [f"{name} - {row}" for row in sorted(sa - sb)] + [f"{name} + {row}" for row in sorted(sb - sa)]
    return out
