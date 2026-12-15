\pset pager off
\echo '--- P-27: arbitrary release_key and programKey accepted (runtime role; rolled back) ---'
BEGIN;
SET LOCAL ROLE andromeda_api_runtime;
SELECT 'create=' || public.prof_test_saved_result_create(repeat('a',64), '{"schemaVersion":1,"releaseKey":"audit:not-a-release","recommendations":[{"programKey":"program:missing"}]}'::jsonb, repeat('b',64));
SELECT 'resolved=' || public.prof_test_saved_result_resolve(repeat('a',64))::text;
ROLLBACK;
\echo '--- P-27b: runtime role cannot SELECT the result table directly (least privilege) ---'
BEGIN;
SET LOCAL ROLE andromeda_api_runtime;
SELECT count(*) FROM public.prof_test_saved_results;
ROLLBACK;
\echo '--- P-32: DB trusts caller-supplied payload_sha256 (owner call; rolled back) ---'
BEGIN;
SELECT 'first=' || public.prof_test_saved_result_create(repeat('c',64), '{"schemaVersion":1,"releaseKey":"audit:digest-check"}'::jsonb, repeat('d',64));
SELECT 'stored_digest=' || payload_sha256 FROM public.prof_test_saved_results WHERE token_sha256 = repeat('c',64);
SELECT 'second=' || public.prof_test_saved_result_create(repeat('c',64), '{"schemaVersion":1,"releaseKey":"audit:digest-check"}'::jsonb, repeat('e',64));
ROLLBACK;
\echo '--- P-28: three unique tokens create three rows (owner; rolled back) ---'
BEGIN;
SELECT 'create1=' || public.prof_test_saved_result_create(repeat('1',64), '{"schemaVersion":1,"releaseKey":"audit:rate-1"}'::jsonb, repeat('1',64));
SELECT 'create2=' || public.prof_test_saved_result_create(repeat('2',64), '{"schemaVersion":1,"releaseKey":"audit:rate-2"}'::jsonb, repeat('2',64));
SELECT 'create3=' || public.prof_test_saved_result_create(repeat('3',64), '{"schemaVersion":1,"releaseKey":"audit:rate-3"}'::jsonb, repeat('3',64));
SELECT 'new_rows=' || count(*) FROM public.prof_test_saved_results WHERE token_sha256 IN (repeat('1',64),repeat('2',64),repeat('3',64));
ROLLBACK;
