# Исторические результаты Stage 01 (снимок 1183cfc / head 419d3e81b7c)

Каталог snapshot-1183cfc/ сохраняет предыдущую публичную редакцию артефактов, основанную на проверенном снимке 1183cfcdee9e6673824702daddf6d68b12d897a8 (2026-10-27; 16 миграций, head 419d3e81b7c). Основные файлы в ../ актуализированы для публичной Андромеды 70d780f / 1.0.1 (17 миграций, head d1f4c7a92b60); исторические файлы не перезаписываются и служат для сверки изменений.

Состав:
- schema-inventory.csv (1887 объектов), schema-columns.csv (727), schema-tables.csv (196), migrations.csv (16), schema-object-counts.json, schema-diff-head-vs-local.csv (163 отличия от локального v3 de41afbb52c8);
- ntities.csv (32), elationships.csv (211), s-is-erd.mmd, implicit-relationships.mmd;
- problem-register.csv (21 публичная проблема старой редакции; P-22 содержит исправленную ошибку 225/311 — см. ../../quantitative-claims.csv и ../../problem-status-delta.csv);
- esearch-mapping.csv (87) и hypotheses-mapping.csv (48) старой редакции (без first_series/assessment_type); актуальные — в ../;
- cceptance.md, coverage.md старой редакции.

Исторические результаты SQL-диагностики локального v3 (de41afbb52c8) остаются в ../data-quality/; актуальные результаты PG16-импорта 70d780f — в ../current-diagnostics/. Журналы тестирования/кластеров снимка соответствуют ../evidence/ и ../current-test-results/.
