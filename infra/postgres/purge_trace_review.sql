SELECT to_regclass('public.trace_review') IS NOT NULL AS review_table_exists \gset
\if :review_table_exists
DELETE FROM public.trace_review WHERE expires_at <= now();
\endif
