"""Reviewed SPbPU rows. Dates and local codes are part of the key, never fuzzy matched."""

MATH = "Математика"
PHYS = "Физика"
IT = "Информатика"
RU = "Русский язык"
TECH = "Информационные технологии"
HIGHER = "Элементы высшей математики"
CONT = "Основы непрерывного образования"
SCORES = {MATH: 45, PHYS: 40, IT: 45, RU: 50, HIGHER: 45, TECH: 45, CONT: 50}
FOREIGN = "Иностранные граждане и лица без гражданства"
PAID = "Платные места"
INSTITUTE = "Институт компьютерных наук и кибербезопасности (ИКНК)"
OTHER = "Институт компьютерных наук и технологий (ИКНК)"
PROFILE = (
    " Для профильного СПО по п. 26.1 действуют группы 05.00.00–29.00.00 и 35.00.00. "
    "Иные и неоднозначные случаи решает приёмная комиссия."
)
DIRECTION = "Программная инженерия"
ONLINE = "Разработка программного обеспечения"
GENERAL = (MATH, (PHYS, IT), RU)
PRO = (HIGHER, TECH, RU)
SEPARATE = (TECH, HIGHER, CONT)
OLD = (CONT, TECH)
PROFILE_OR_HIGHER = "Профильное СПО или ВО"

# Each identifier describes an admissions route. It does not assert a distinct curriculum.
# Display name, table reference, institute page, mode page, ordered basis -> slots.
ROUTES = {
    (2025, "spb-se"): (
        DIRECTION + ", очная",
        "50",
        49,
        43,
        {"СОО": GENERAL, "СПО или ВО": PRO},
    ),
    (2025, "spb-evening-spo"): (
        DIRECTION + ", очно-заочная, СПО",
        "60, строка 1",
        60,
        60,
        {"СПО": OLD},
    ),
    (2025, "spb-evening-vo"): (
        DIRECTION + ", очно-заочная, ВО",
        "60, строка 2",
        60,
        60,
        {"ВО": OLD},
    ),
    (2025, "spb-foreign"): (
        DIRECTION + ", очная, иностранные граждане и лица без гражданства",
        "69",
        68,
        66,
        {FOREIGN: (MATH, RU, IT)},
    ),
    (2026, "spb-se"): (
        DIRECTION + ", очная",
        "51",
        50,
        51,
        {"СОО": GENERAL, PROFILE_OR_HIGHER: PRO},
    ),
    (2026, "spb-online"): (
        ONLINE + ", ускоренная онлайн-программа",
        "59, строка 1",
        59,
        59,
        {"СОО": (IT, PHYS, RU), PROFILE_OR_HIGHER: (TECH, HIGHER, RU)},
    ),
    (2026, "spb-spo"): (
        ONLINE + ", профильное СПО, 3 года",
        "59, строка 2",
        59,
        59,
        {"Профильное СПО": SEPARATE},
    ),
    (2026, "spb-vo"): (
        ONLINE + ", высшее образование, 2,5 года",
        "59–60, строка 3",
        59,
        59,
        {"ВО": SEPARATE},
    ),
    (2026, "spb-foreign"): (
        DIRECTION + ", очная, иностранные граждане и лица без гражданства",
        "68",
        68,
        68,
        {
            FOREIGN: (
                "Mathematics",
                "Русский язык для иностранных граждан",
                "Computer science",
            )
        },
    ),
}


def observations(year, program):
    groups = ROUTES[year, program][-1]
    funding = None if "СОО" in groups else PAID
    for basis, positions in groups.items():
        for slot, members in enumerate(positions, 1):
            for subject in (members,) if isinstance(members, str) else members:
                minimum = SCORES[subject] if year == 2025 else 47
                yield {
                    "basis": basis,
                    "subject": subject,
                    "minimum": minimum,
                    "slot": slot,
                    "funding": funding,
                }


def describe(year, program):
    name, page, institute_page, mode_page, groups = ROUTES[year, program]
    foreign = FOREIGN in groups
    online = program in {"spb-online", "spb-spo", "spb-vo"}
    mode = "Очная" if program in {"spb-se", "spb-foreign"} else "Очно-заочная"
    code = "09.03.04_03" if online else "09.03.04"
    locator = (
        f"Приложение {2 if foreign else 1}, с. {page}, {code}. ИКНК с. {institute_page}, "
        f"форма с. {mode_page}. "
    )
    locator += "Приложение 3, с. 73. " if year == 2025 else "Пункт 10.1, с. 5. "
    text = f"{mode} форма. {OTHER if foreign else INSTITUTE}. "
    if foreign:
        locator += (
            "Пп. 153, 155, 157, с. 39."
            if year == 2025
            else "Пп. 152, 154, 156, с. 41–42, приложение 2, с. 65."
        )
        text += "Платные места. Можно выбрать этот перечень или общий. Условия зачёта сертификата по русскому языку см. в правилах. "
    else:
        locator += "Пп. 21, 26–28, 30, с. 8–10." if year == 2025 else "Пп. 21, 26–28, 30, с. 8–12."
        if online:
            locator += " Выделение программы с. 6."
            text += "Ускоренная онлайн-программа. "
        if "СОО" not in groups:
            locator += " П. 14, с. 7–8." if year == 2025 else " П. 14, с. 7."
            text += "Отдельный конкурс на платные места. "
            if year == 2025:
                text += "Третьего испытания нет. "
        else:
            text += "В строке общего перечня финансирование не указано. "
    for basis, positions in groups.items():
        labels = []
        for members in positions:
            alternatives = isinstance(members, tuple)
            labels.append(" или ".join(members) + " на выбор" if alternatives else members)
        if not foreign:
            labels = [label.lower() for label in labels]
        text += f"{basis} — {', '.join(labels)}. "
    if year == 2026:
        text += "Минимум по каждому из этих испытаний — 47 баллов."
        if any("СПО" in key for key in groups):
            text += PROFILE
    else:
        scores = {entry["subject"]: entry["minimum"] for entry in observations(year, program)}
        text += "Минимумы по предметам — " + ", ".join(f"{k.lower()} {v}" for k, v in scores.items()) + "."
    return name, locator, text

def route(key):
    # The named programme and its route labels have separate identities.
    specific = key in {"spb-online", "spb-spo", "spb-vo"}
    return {
        "scope": "program" if specific else "direction",
        "program": "spb-development" if specific else "spb-se-direction",
        "name": ONLINE if specific else DIRECTION,
        "code": "09.03.04_03" if specific else "09.03.04",
        "study_form": "очная" if key in {"spb-se", "spb-foreign"} else "очно-заочная",
        "duration_months": {"spb-spo":36, "spb-vo":30}.get(key),
        "delivery_mode": "online" if specific else None,
    }
