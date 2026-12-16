# ADR-004 — Provenance-цепочка и квитанция принятого факта без accepted_value

- Статус: принято (Stage 05.1)
- Контекст: наблюдение, утверждение и принятый факт должны быть разделены; квитанция не должна
  создавать параллельное хранилище канонических значений.
- Решение: цепочка `source → source_artifact → document_edition → artifact/fragment → observation →
  claim → claim_scope/evidence_link`; `prv.accepted_fact` хранит canonical target/version, predicate,
  `value_digest`, decision, scope и статус, но **не** `accepted_value`. Триггер пересчитывает digest
  по фактически сохранённой canonical версии; claim value обязан совпадать с canonical value; scope,
  decision, observation и организация проверяются; идемпотентность и конфликт digest отклоняются.
  `prv.version_catalog` — view над version-таблицами владельцев, не отдельное хранилище.
- Последствия: повреждение canonical версии делает квитанцию недействительной (fail-closed);
  повторяемость и конфликты покрыты M1/M4/M6 тестами.
