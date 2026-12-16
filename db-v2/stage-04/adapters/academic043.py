"""Prepare the finite Stage 04.3 slice from pinned BMSTU records and taxonomy sources."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path

from academic042 import FAMILIES, SOURCES, SOURCE_REVISION, acquire
from taxonomy import sources as taxonomy_sources

DATA = "backend/data/bmstu-2026/data/"
PUBLIC = f"https://github.com/artemnoor/andromeda/blob/{SOURCE_REVISION}/"
TAXONOMY_PATHS = (
    "backend/services/api/src/andromeda_api/application/classification/taxonomy.py",
    "backend/domain/src/andromeda_ontology/ontology/discipline.py",
)
FIXTURE_SOURCE = "https://example.test/academic-fixture"


def serialize(rows):
    return b"".join(json.dumps(x, ensure_ascii=False, sort_keys=True).encode() + b"\n" for x in rows)


@dataclass
class Fact:
    kind: str
    body: dict
    origin: str
    lines: list
    dependencies: list = field(default_factory=list)
    approval: str | None = None

    @property
    def subject(self):
        return self.body["external_key"]


@dataclass
class AcademicSlice:
    documents: dict = field(default_factory=dict)
    facts: dict = field(default_factory=dict)
    selected_plans: dict = field(default_factory=dict)

    def put(self, kind, body, origin, lines, deps=()):
        fact = Fact(kind, body, origin, list(lines), list(deps))
        assert (kind, fact.subject) not in self.facts
        self.facts[(kind, fact.subject)] = fact
        return fact


def evidence_key(family):
    return f"input-{family}"


def build(product: Path, official_dir: Path):
    root = product / DATA
    _, stage042, official, oracle = acquire(root, official_dir)
    output = AcademicSlice()
    sources = {}
    keyed = {}
    for family in set(FAMILIES.values()) | {
        "universities","departments","directions","admission_campaigns",
        "program_offerings","curriculum_items","relationships",
    }:
        payload = (root / f"{family}.jsonl").read_bytes()
        output.documents[evidence_key(family)] = (PUBLIC + DATA + f"{family}.jsonl", payload)
        sources[family] = [(n, json.loads(row)) for n, row in enumerate(payload.splitlines(), 1)]
        keyed[family] = {r["external_key"]: (n, r) for n, r in sources[family]}
    for kind, body in official.items():
        output.documents[f"official-{kind}"] = (SOURCES[kind][1], body)

    def record(kind, family, source_key, attrs, deps=(), subject=None):
        line, row = keyed[family][source_key]
        body = {"external_key": subject or row["external_key"], **attrs}
        return output.put(kind, body, evidence_key(family), [line], deps)

    main_program = stage042["program"][1]["external_key"]
    homes = defaultdict(list)
    for n, r in sources["curriculum_items"]:
        homes[r["curriculum_key"]].append((n, r))
    plan_by_program = {r["program_key"]: r for _, r in sources["study_plans"] if r["external_key"] in homes}
    programs = keyed["educational_programs"]
    offers = keyed["program_offerings"]
    known_offers = {o["educational_program_key"]: o for _, o in offers.values()
                    if o["educational_program_key"] in plan_by_program}
    long_program = max(known_offers, key=lambda pk: (len(homes[plan_by_program[pk]["external_key"]]), pk))
    multi = next(o for o in known_offers.values() if len(o["department_keys_in_document"])>1)
    mult_program = multi["educational_program_key"]
    duplicates = sorted((p for _, p in programs.values() if p["code"] == multi["direction_code"]),
                        key=lambda r:r["external_key"])[:2]
    selected = list(dict.fromkeys([main_program,mult_program,long_program,*(r["external_key"] for r in duplicates)]))
    university = sources["universities"][0][1]
    institution = university["external_key"]
    campus = "location-scope:bmstu:head-moscow"
    record("institution","universities",institution,dict(label=university["name"],official_site=university["official_site"],
                                                        city=university["city"]))
    record("campus","universities",institution,dict(institution=institution,source_label="head_moscow",
           official_name=None,city=university["city"]),[("institution",institution)],campus)
    campaign_row = sources["admission_campaigns"][0][1]
    campaign = campaign_row["external_key"]
    record("campaign","admission_campaigns",campaign,dict(institution=institution,cohort=campaign_row["year"],
           label=campaign_row["title"]),[("institution",institution)])
    units = {programs[k][1]["department_key"] for k in selected}
    units.update(unit for k in selected if k in known_offers for unit in known_offers[k]["department_keys_in_document"])
    for key in sorted(units):
        row = keyed["departments"][key][1]
        record("unit","departments",key,dict(institution=row["university_key"],code=row["code"],label=row["name"],
            source_type=None,address=row.get("address"),faculty_observed=row.get("faculty_name")), [("institution",institution)])
        is_known = row["campus_scope"] == "head_moscow"
        record("org_edge","departments",key,dict(subject_kind="unit",subject_key=key,relation_kind="site_location",
            target_kind="campus",target_key=campus if is_known else None),
            [("unit",key), *([("campus",campus)] if is_known else [])],"location:"+key)
        record("org_edge","departments",key,dict(subject_kind="unit",subject_key=key,relation_kind="legal_membership",
            target_kind="institution",target_key=institution),[("unit",key),("institution",institution)],"membership:"+key)
    # The bundle prints faculty names but does not publish an administrative parent identity.
    uncertain_unit=sorted(units)[0]
    record("org_edge","departments",uncertain_unit,dict(subject_kind="unit",subject_key=uncertain_unit,
           relation_kind="administrative_subordination",target_kind="unit",target_key=None),
           [("unit",uncertain_unit)],"unknown-admin:"+uncertain_unit)
    for direction in sorted({programs[k][1]["direction_key"] for k in selected}):
        row = keyed["directions"][direction][1]
        record("direction","directions",direction,dict(institution=row["university_key"],code=row["code"],
            label=row["name"],level_observed=row.get("degree_label_catalog"),classifier_version=None),[("institution",institution)])
        # A statement of unavailability has its own identity and never pretends to be a known standard.
        record("standard","directions",direction,dict(direction=direction,label=None,availability="unverified",
            document_edition=None),[("direction",direction)],"standard-observation:"+direction)

    for key in selected:
        _, p = programs[key]
        direction, unit = p["direction_key"], p["department_key"]
        profile = "profile-observation:"+key
        output.put("program",p,evidence_key("educational_programs"),[programs[key][0]],[("direction",direction),("unit",unit)])
        record("profile","educational_programs",key,dict(direction=direction,program=key,code=p["source_code"],label=p["name"]),
            [("direction",direction),("program",key)],profile)
        record("org_edge","educational_programs",key,dict(subject_kind="program",subject_key=key,
            relation_kind="program_delivery",target_kind="unit",target_key=unit),[("program",key),("unit",unit)],"delivery:"+key)
        offer = known_offers.get(key)
        plan = plan_by_program.get(key)
        if offer is None or plan is None:
            continue
        campus_key = campus if offer["campus_scope"]=="head_moscow" else None
        impl, standard = "implementation:"+offer["external_key"],"standard-observation:"+direction
        record("implementation","program_offerings",offer["external_key"],dict(program=key,profile=profile,campus=campus_key,
                form=offer.get("study_form"),language=offer.get("language"),duration_text=offer.get("study_duration_label"),
                cohort=offer["campaign_year"],standard=standard),
                [("program",key),("profile",profile),("standard",standard), *([("campus",campus_key)] if campus_key else [])],impl)
        record("offering","program_offerings",offer["external_key"],dict(campaign=offer["campaign_key"],
                implementation=impl,direction=direction,observed_program=offer["educational_program_key"],
                source_match_status=offer["catalog_join_status"],units=offer["department_keys_in_document"]),
                [("campaign",campaign),("implementation",impl),("direction",direction),
                 *(("unit",x) for x in offer["department_keys_in_document"])])
        plan_key = plan["external_key"]
        output.put("plan",plan,evidence_key("study_plans"),[keyed["study_plans"][plan_key][0]],[("program",key)])
        plan_impl = impl
        if plan.get("start_year") != offer["campaign_year"]:
            # An observed prior-cohort plan cannot establish conditions for the current offering.
            plan_impl = "implementation-observation:"+plan_key
            record("implementation","study_plans",plan_key,dict(program=key,profile=profile,campus=None,
                  form=plan.get("study_form"),language=None,duration_text=plan.get("duration"),
                  cohort=plan.get("start_year"),standard=standard),
                  [("program",key),("profile",profile),("standard",standard)],plan_impl)
        rows = homes[plan_key]
        detail = "content:"+plan_key
        output.put("plan_content",dict(external_key=detail,plan_key=plan_key,implementation=plan_impl,
                   plan_document_status="original_edition_unavailable"),evidence_key("curriculum_items"),
                   [n for n,_ in rows],[("plan",plan_key),("implementation",plan_impl)])
        output.selected_plans[detail] = rows

    for kind in ("tuition","rule","pool"):
        line, row = stage042[kind]
        deps = {"tuition":[("program",main_program),("direction",row.get("direction_key"))],
                "rule":[("program",main_program),("direction",row.get("direction_key")),("campaign",campaign)],
                "pool":[("campaign",campaign)]}[kind]
        output.put(kind,row,evidence_key(FAMILIES[kind]),[line],deps)
    narrow_subject = stage042["pool"][1]["external_key"]
    pool_link = next(r for _,r in sources["relationships"] if r["relation_type"]=="offering_competes_in_pool"
                        and r["target_key"]==narrow_subject and r["source_key"]==known_offers[main_program]["external_key"])
    record("pool_offer","relationships",pool_link["external_key"],dict(pool=narrow_subject,offering=pool_link["source_key"]),
           [("pool",narrow_subject),("offering",pool_link["source_key"])])

    taxonomies, snapshot = taxonomy_sources()
    for (key, version), path in zip(taxonomies,TAXONOMY_PATHS,strict=True):
        ident = "source-"+key
        output.documents[ident] = (PUBLIC+path, (product/path).read_bytes())
        output.put("taxonomy",dict(external_key=key,taxonomy=key,version=version,cardinality=len(taxonomies[key,version]),
               categories=[dict(code=code,parent=None) for code in taxonomies[key,version]]),ident,[1])
    summary = {"same_code_real_program_records": len(duplicates), "real_multi_unit_offering": len(multi["department_keys_in_document"]),
               "full_selected_plan_item_counts":[len(rows) for rows in output.selected_plans.values()],
               "maximum_available_plan_rows": max(map(len,homes.values())), "classification_source_summary": snapshot}
    return output, oracle, summary
