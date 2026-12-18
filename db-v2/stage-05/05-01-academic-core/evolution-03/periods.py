"""Compare platform date classification with an independent Python enumeration."""

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from itertools import product
import json
import os

import psycopg
import reauditlib as lab


def verify(db):
    days = [date(2024, 2, 29), date(2025, 1, 1), date(2026, 3, 29), date(2026, 10, 25)]
    examples = []
    expected = []
    for day in days:
        bounds = [(None, False), (None, True)] + [
            (day + timedelta(days=i), False) for i in range(-2, 3)
        ]
        for (lo, left_open), (hi, right_open) in product(bounds, repeat=2):
            if lo and hi and lo >= hi:
                continue
            examples.append([lo, hi, left_open, right_open, day])
            excluded = (lo and day < lo) or (hi and day >= hi)
            known = (lo or left_open) and (hi or right_open)
            expected.append("outside" if excluded else "active" if known else "unknown")
    zones = [
        "UTC",
        "Pacific/Honolulu",
        "Europe/Moscow",
        "Pacific/Kiritimati",
        "Europe/Berlin",
    ]
    invalid = [
        "2025-02-29",
        "2025-2-01",
        "01/02/2025",
        "infinity",
        "2026-04-31",
        "2026-01-01T00:00:00Z",
        "",
    ]
    fallbacks = [
        datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc),
        datetime(2025, 12, 31, 23, 59, tzinfo=timezone.utc),
    ]
    with db.admin(autocommit=True) as c:
        assert c.execute("show server_version_num").fetchone()[0] == "160012"
        for zone, style in product(zones, ["ISO, MDY", "SQL, DMY", "German, DMY"]):
            c.execute(
                "select set_config('TimeZone',%s,false),set_config('DateStyle',%s,false)",
                (zone, style),
            )
            actual = c.execute(
                """select pub._period_state(l,h,lop,hop,d) from
                unnest(%s::date[],%s::date[],%s::boolean[],%s::boolean[],%s::date[])
                with ordinality as x(l,h,lop,hop,d,n) order by n""",
                tuple(map(list, zip(*examples, strict=True))),
            )
            assert [r[0] for r in actual] == expected
            for stamp in fallbacks:
                result = c.execute(
                    """select pub._day('{}',%s)=date '2026-01-01',
                    pub._day('{"valid_on":"2024-02-29"}',%s)=date '2024-02-29'""",
                    (stamp, stamp),
                ).fetchone()
                assert result == (stamp.date() == date(2026, 1, 1), True)
            for value in invalid:
                try:
                    c.execute(
                        "select pub._day(jsonb_build_object('valid_on',%s::text),now())",
                        (value,),
                    )
                except psycopg.errors.CheckViolation:
                    continue
                raise AssertionError("invalid input accepted")
    return dict(
        zones=zones,
        styles=3,
        per_configuration=Counter(expected),
        classifications=len(expected) * 15,
        invalid_rejected=len(invalid) * 15,
        default_and_explicit_day_checks=4 * 15,
    )


if __name__ == "__main__":
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError("Only a new local cluster with assertions enabled")
    env = lab.AuditEnv()
    try:
        print(json.dumps(verify(env.new_db()), indent=2))
    finally:
        env.close()
