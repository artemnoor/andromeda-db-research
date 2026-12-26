"""Source-specific public observations. A slot groups alternatives and is not a rank."""

MATH = "Математика"
ADVANCED = "Профильная математика"
RU = "Русский язык"
IT = "Информатика"
PHYS = "Физика"
PROF = "Профессиональное образование"
HIGHER = "Элементы высшей математики"
TECH = "Информационные технологии"


def row(basis, subject, minimum=None, *, slot=None, funding=None, scope="documented"):
    return dict(basis=basis, subject=subject, slot=slot, funding=funding, minimum=minimum,
                minimum_state="unknown" if minimum is None else "known", applicability=scope)


def polytechnic(program, year):
    threshold = 47 if year == 2026 else None
    ordinary = [(MATH,), (PHYS, IT), (RU,)]
    extra = {PROF:[(HIGHER,), (TECH,), (RU,)]}
    if program=="spb-se":
        groups={"СОО":ordinary, **extra}
    elif program=="spb-online":
        groups={"СОО":[(IT,), (PHYS,), (RU,)], PROF:[(TECH,), (HIGHER,), (RU,)]}
    elif program in {"spb-spo", "spb-vo"}:
        basis="Профильное СПО" if program=="spb-spo" else "Высшее образование"
        groups={basis:[(TECH,), (HIGHER,), ("Основы непрерывного образования",)]}
    else:
        raise ValueError("Unknown Polytechnic programme")
    return [row(basis,label,threshold,slot=slot) for basis, positions in groups.items()
            for slot, members in enumerate(positions,1) for label in members]


def exams(program, fact):
    """Derive no options from equal priorities. Keep funding labels as published."""
    edition = fact["source"]["id"]
    year = fact["year"]
    if edition in {"adm-spb","adm-spb25"}:
        return polytechnic(program,year)
    if edition in {"adm-unn","adm-unn25"}:
        options = [(IT,44), (PHYS,39)] if year==2025 else [(IT,46), (PHYS,41)]
        primary = ADVANCED
        scope="limited" if year==2025 else "documented"
        if program=="nn-chem":
            primary = "Химия"
            options = [(ADVANCED,40), *options]
        return [row("СОО",primary,40,slot=1,scope=scope),
                *[row("СОО",subject,minimum,slot=2,scope=scope) for subject,minimum in options],
                row("СОО",RU,40,slot=3,scope=scope)]
    if edition=="adm-bm":
        return [row("ЕГЭ и общеобразовательные испытания",label,minimum,scope="limited")
                for label,minimum in [(RU,40),(MATH,40),(PHYS,41),(IT,46)]]
    if edition=="adm-rudn":
        minima=([65,65,65,65],[42,45,46,41]) if program=="rudn-ai" else ([40,40,46,41],)*2
        return [row("ЕГЭ",name,score,funding=fund,scope="limited")
                for fund,thresholds in zip(("Б","К"),minima,strict=True)
                for name,score in zip((RU,MATH,IT,PHYS),thresholds,strict=True)]
    if edition=="adm-tsu":
        return [row("Общий перечень",name,scope="limited") for name in (MATH,"Информатика и ИКТ",RU)]
    if edition=="adm-tusur":
        return [row("Общеобразовательные испытания",name,slot=n) for n,name in enumerate((MATH,IT,RU),1)]
    if edition in {"adm-itmo-rules","adm-itmo-ai"}:
        basis="Подписанные правила" if edition=="adm-itmo-rules" else "Карточка программы"
        return [row(basis,name,score,scope="conflicting")
                for name,score in [(MATH,75),(IT,75), (RU,60 if edition=="adm-itmo-ai" else None)]]
    raise ValueError("Unregistered examination evidence")
