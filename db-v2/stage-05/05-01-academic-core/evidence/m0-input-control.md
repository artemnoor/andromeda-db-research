# M0 — входной контроль

Дата: 2026-12-16.

## Git

- Research upstream clone: `D:\andromeda-db-research`, `main` `7b8a6a3481c65674d7944c58c981c9bf53bad5ea`, remote `https://github.com/artemnoor/andromeda-db-research.git`.
- Research worktree: `D:\andromeda-stage05-research`, branch `db-v2/stage-05-physical-implementation`, base `49935b7e229d0e0b28e0c9fad668b2a23b7f28e2`.
- Product clone: `D:\andromeda-product-stage05`, branch `db-v2/physical-implementation`, HEAD `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`; GitHub remote HEAD `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (изменений продукта относительно проверенной ревизии нет).
- Существующий worktree Stage 04.3 `D:\andromeda-stage04-lab\fresh-49935b7` содержит незакоммиченные изменения `db-v2/stage-04/raw-results/core043.json` и `recovery043.json` — не изменялись.

## Существующие модели и миграции продукта

- `backend/packages/db/migrations/versions`: 17 миграций, head `d1f4c7a92b60` (согласуется с Stage 01).
- ORM-пакет `andromeda_db` имеет `Base.metadata` и модели admission/catalog/evidence/prof-test/source/subject_classification. DB 2.0 размещается в отдельном изолированном контуре `backend/db_v2` со своей цепочкой Alembic и не изменяет DB 1.0.

## Версии

- Python 3.11.9 (Windows), SQLAlchemy 2.0.36, Alembic 1.14.0, psycopg 3.3.4, psycopg2 2.9.9, pytest 8.3.4.
- PostgreSQL: `D:\andromeda-stage04-lab\pgsql\bin\postgres.exe --version` = PostgreSQL 16.12.
- Изолированный кластер Stage 05.1: `D:\andromeda-stage05-pg`, loopback 127.0.0.1:55432, SCRAM, `server_version_num=160012`. Пароль хранится только во временном каталоге вне репозитория.

## Контрольные суммы

- `db-v2/stage-02/checksums.sha256`: 144 файла, 0 ошибок.
- `db-v2/stage-03/checksums.sha256`: 191 файл, 0 ошибок.
- `db-v2/stage-04/checksums.sha256`: 179 файлов, 0 ошибок.

## Публичный корпус МГТУ

- `backend/data/bmstu-2026/data/*.jsonl`: 29 файлов, 22 024 записи (соответствует Stage 01/04).
- Академический срез 05.1:
  - universities 1 (уникальные external_key 1);
  - departments 77 (уникальные 77; campus_scope: `head_moscow` и `unverified`);
  - directions 53 (уникальные 53);
  - educational_programs 152 (уникальные 152; 57 пар совпадающих кодов; 140 уникальных кодов);
  - program_offerings 127 (уникальные 127; 21 без `educational_program_key`).
- Ссылочная проверка среза: 0 departments/directions без university; 0 programs без direction/department; 0 offers без direction/department; 21 offer без program.
- Taxonomies: `bmstu-subject-domain-16` v1 (16 категорий) и `taxonomy-22.v1` (22 области) доступны в продукте; загрузка раздельная.

## Воспроизведение Stage 04.3

Во временной копии `D:\andromeda-stage05-tmp\stage04_m0` (без изменения артефактов ветки):

- `core043.py`: exit 0; manifest `056017afd29f1f5901a342e4829ed35ce5a7abe80609465b3efecee59e37cff2`; `universal_fact_version_rows=0`; компоненты первого выпуска как в принятом Stage 04.3.
- `independent043.py`: exit 0; независимые контроли реальных данных и границ выпуска пройдены.
- Сырые результаты: `raw-results/m0/core043.json`, `raw-results/m0/independent043.json`.

## Ограничения

- Исторический результат Stage 02 `333/334` из-за изменившегося XLSX ИТМО сохранён без подмены артефакта; повтор полного Stage 02 не выполнялся.
- Сетевая доступность GitHub подтверждена (`git ls-remote`/clone).
- Production не опрашивался.
