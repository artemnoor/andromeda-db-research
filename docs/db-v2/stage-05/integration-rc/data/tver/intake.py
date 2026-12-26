"""Pin the five public artifacts, extract the 2026 admission table and check identifiers."""

import json
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from unicodedata import normalize
from urllib.parse import urlsplit

from andromeda_db2.curriculum import BinarySource
from andromeda_db2.sandbox import need
from bs4 import BeautifulSoup

from plan import CODE, DIRECTION, PROGRAM, TITLE, UNIVERSITY

PIN = "9a52066e8420deee5fc8079e80d6beed95405c9b4a6cc0d5aaa4ea13af1aa4cb"
ORG = "tversu"


def clean(tag):
    return " ".join(normalize("NFC", tag.get_text(" ", strip=True)).split())


class Corpus:
    def __init__(self, path):
        manifest = sorted(
            json.loads((path / "manifest.json").read_bytes()), key=lambda d: d["file"]
        )
        need(
            sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == PIN,
            "Unexpected manifest",
        )
        self.sources = {}
        self.raw = {}
        # Observation by this adapter, distinct from publisher approval or admission date.
        observed = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for d in manifest:
            name = d["file"]
            content = (path / name).read_bytes()
            need(sha256(content).hexdigest() == d["sha256"], "Hash mismatch " + name)
            self.raw[name] = content
            self.sources[name] = {
                "id": ORG + "-" + name,
                "observed_at": observed,
                "url": d["url"],
                "sha256": d["sha256"],
            }
        self.admission, self.facts = self.read_html()

    def read_html(self):
        def html(name):
            return BeautifulSoup(self.raw[name + ".html"].decode("utf8"), "html.parser")

        profile = html("profile")
        catalog = html("catalog")
        need(
            clean(catalog.h1) == clean(profile.h1) == TITLE
            and CODE + " - " + DIRECTION in clean(profile)
            and "Очная: 4 года" in clean(profile)
            and CODE + " " + DIRECTION in clean(catalog),
            "Profile mismatch",
        )
        self.link_text = {}
        for year in (2025, 2026):
            self.link_text[year] = Counter(
                clean(a)
                for a in profile.find_all("a")
                if a.sourceline in (402, 414, 426)
                and clean(list(a.parents)[3]).startswith(str(year))
            )
            href = urlsplit(self.sources[f"plan{year}.pdf"]["url"]).path
            (link,) = profile.find_all("a", href=href)
            need(
                TITLE in clean(link) and f"{year} г.н." in clean(link),
                "Plan reference mismatch",
            )

        b = html("bachelor")
        need(
            "Приемная кампания на 2026/2027 учебный год" in clean(b),
            "Unconfirmed campaign",
        )
        rows = [
            [clean(td) for td in tr.find_all("td")]
            for tr in b.find_all("tr")
            if CODE in tr.text
        ]
        matched = [r for r in rows if len(r) > 1 and r[1] == CODE + " " + DIRECTION]
        (seats,) = [
            r
            for r in matched
            if len(r) == 11 and r[3] == "очная" and r[2].endswith("/" + TITLE)
        ]
        (tuition,) = [
            r
            for r in matched
            if len(r) == 6 and r[3] == "очная" and r[2] == CODE + " " + TITLE
        ]
        total, budget, regular, target, special, separate, paid = map(int, seats[4:])
        need(
            total == budget + paid and budget == regular + target + special + separate,
            "Seat totals",
        )
        fee = int(tuition[5].removesuffix(",00 рублей").replace(" ", ""))
        exams = []
        entries = [r for r in matched if len(r) == 9]
        need(len(entries) == 16 and entries[:8] == entries[8:], "Divergent exam tables")
        for (
            _,
            _,
            conditions,
            education,
            priority,
            subject,
            method,
            points,
            details,
        ) in entries[:8]:
            need(
                conditions.count("очная форма обучения") == 5
                and education == "среднее общее, среднее профессиональное, высшее",
                "Exam scope",
            )
            internal = method == "ВИ, проводимое организацией самостоятельно"
            need(
                (
                    internal
                    and details == "Форма проведения: Письменная Язык: Русский язык"
                )
                or method == "ЕГЭ",
                "Unknown basis",
            )
            minimum = int(points.removesuffix(".00 / 100.00"))
            exams.append(
                {
                    "basis": method,
                    "funding": "Основные места, платные места, целевая, особая и отдельная квоты",
                    "subject": subject,
                    "slot": int(priority),
                    "minimum_state": "known",
                    "minimum": minimum,
                    "applicability": "limited" if internal else "documented",
                }
            )
        facts = {
            clean(dt): clean(dt.find_next_sibling("dd")) for dt in catalog.select("dt")
        }
        exam_list = [clean(x) for x in catalog.select("ul.program__exams li")]
        need(
            int(facts["Бюджетных мест"]) == regular
            and int(facts["Платных мест"]) == paid
            and int(facts["Стоимость в год"].replace(" ", "").removesuffix("₽")) == fee,
            "Catalogue scope changed",
        )
        aliases = {
            "Математика": "Профильная математика",
            "Информатика и ИКТ": "Информатика",
        }
        for e in exams:
            subject = aliases.get(e["subject"], e["subject"])
            need(
                subject + " " + str(e["minimum"])
                in exam_list[e["slot"] - 1].split(" или "),
                "Unmatched threshold",
            )
        statement = (
            f"Очно, {total} мест. КЦП {budget}, из них основные {regular}, целевая квота {target}, "
            f"особая {special}, отдельная {separate}. С оплатой {paid} мест по {fee} ₽ в год. "
            "Таблица указывает среднее общее, среднее профессиональное и высшее образование. "
            "Номер испытания обозначает приоритет при ранжировании. У информатики и физики одинаковый приоритет. "
            "Максимум по каждому испытанию 100 баллов. Внутренние испытания письменные на русском языке. "
            "Право сдавать их нужно проверять отдельно."
        )
        source = dict(
            self.sources["bachelor.html"],
            locator="Строки 204, 257–277, 960–985, 1853–1861, 13512–13818, 18502–18515, 19003–19022",
        )
        return [
            {"year": 2026, "statement": statement, "exams": exams, "source": source}
        ], {
            "seats": {
                "total": total,
                "budget": budget,
                "regular": regular,
                "target": target,
                "special": special,
                "separate": separate,
                "paid": paid,
            },
            "annual_rub": fee,
            "exam_rows": len(exams),
            "duplicate_rows": len(entries) - len(exams),
            "catalog_undated": {
                "lines": [502, 549],
                "facts": facts,
                "exams": exam_list,
            },
            "profile_lines": [324, 350, 378],
            "campaign": 2026,
        }

    def cross_check(self, year, elements):
        # Published link captions may differ. Do not bind a syllabus by name.
        links = self.link_text[year]
        titles = Counter(e["title"] for e in elements)
        return {
            "lines": [402, 414, 426],
            "link_count": links.total(),
            "exact": (links & titles).total(),
            "differing_links": list((links - titles).elements()),
            "differing_pdf": list((titles - links).elements()),
        }

    def inputs(self, year):
        name = f"plan{year}.pdf"
        src = dict(
            self.sources[name],
            locator="С. 1, титульный лист. С. 2, план и семестры 1–8.",
        )
        card = {
            "id": f"{PROGRAM}-{year}",
            "organization": ORG,
            "program": PROGRAM,
            "university": UNIVERSITY,
            "code": CODE,
            "direction": DIRECTION,
            "level": "bachelor",
            "name": TITLE,
            "campus": None,
            "cohort": year,
            "coverage": "parsed",
            "source": src,
            "admission": self.admission if year == 2026 else [],
            "route": {
                "scope": "program",
                "program": PROGRAM,
                "name": TITLE,
                "code": CODE,
                "study_form": "очная",
                "duration_months": 48,
                "delivery_mode": None,
            },
        }
        source = BinarySource(
            source_key=src["id"],
            edition=str(year),
            publisher=UNIVERSITY,
            origin=src["url"],
            observed_at=datetime.fromisoformat(src["observed_at"]),
            media_type="application/pdf",
            expected_sha256=src["sha256"],
            payload=self.raw[name],
        )
        return card, source
