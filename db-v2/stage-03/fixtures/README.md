# Stage 03 — fixtures

Stage 03 не переписывает и не дублирует большие фикстуры Stage 02; используются как read-only входы и дополняются компактными Stage 03 cases.

- `stage02-fixture-references.json` — перечень и SHA-256/размеры используемых фикстур Stage 02 (admission_places.json 33 cases/57 queries, requirements.json, temporal.json, provenance.json, identity/career/classification fixtures, real_* slices), а также синтетических входов Stage 03 guard/prototype tests.
- Guard tests (`tests/test_logical_guards.py`) используют встроенные компактные синтетические примеры (AP-01b/AP-26, D2, conflict claims, identity merge/unmerge, RLS, etc.); они помечены как синтетические, не как реальные данные.
- Прототип `prototypes/pg_smoke.py` использует синтетические строки и читает `db-v2/stage-02/fixtures/admission_places.json` для AP-01b/AP-26 как эталон Stage 02.
- Реальные данные продукта/bundle не копируются в Stage 03; ссылки на них — в Stage 01/02 и evidence.
