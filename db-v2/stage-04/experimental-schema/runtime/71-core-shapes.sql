CREATE SCHEMA r043;

CREATE TABLE r043.identity (
    organization text REFERENCES r041.organization NOT NULL, kind text, source_key text,
    id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    PRIMARY KEY (organization,kind,source_key)
);
CREATE TABLE r043.observation (
    organization text, revision text, valid_period daterange CHECK (NOT isempty(valid_period)),
    original_evidence text NOT NULL, source_lines int[] NOT NULL CHECK(cardinality(source_lines)>0),
    PRIMARY KEY (organization,revision),
    FOREIGN KEY (organization,original_evidence) REFERENCES r041.evidence(organization,id)
);
CREATE TABLE r043.institution (
    organization text, revision text, label text NOT NULL, official_site text, city text,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.unit (
    organization text, revision text, institution text NOT NULL, code text, label text NOT NULL,
    address text, source_type text, faculty_observed text,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.campus (
    organization text, revision text, institution text NOT NULL, source_label text NOT NULL,
    official_name text, city text,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.direction (
    organization text, revision text, institution text NOT NULL, code text NOT NULL, label text NOT NULL,
    level_observed text, classifier_version text,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.profile (
    organization text, revision text, direction text NOT NULL, code text, label text NOT NULL, program text NOT NULL,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.standard (
    organization text, revision text, direction text NOT NULL, document_edition text,
    label text, availability text NOT NULL CHECK(availability IN ('unverified','known')),
    PRIMARY KEY (organization,revision),
    CHECK (availability<>'known' OR (document_edition IS NOT NULL AND label IS NOT NULL)),
    FOREIGN KEY (organization,document_edition) REFERENCES r041.evidence(organization,id)
);
CREATE TABLE r043.implementation (
    organization text, revision text, program text NOT NULL, profile text, campus text,
    form text, language text, duration_text text, cohort int CHECK(cohort BETWEEN 1900 AND 2200),
    standard text, agreement_edition text,
    PRIMARY KEY (organization,revision),
    FOREIGN KEY (organization,agreement_edition) REFERENCES r041.evidence(organization,id)
);
CREATE TABLE r043.institution_scope (
    organization text REFERENCES r041.organization NOT NULL, institution text,
    access_scope text REFERENCES r041.organization NOT NULL,
    PRIMARY KEY (organization,institution), UNIQUE (organization,institution,access_scope)
);
CREATE TABLE r043.joint_party (
    organization text, revision text, institution text, access_scope text REFERENCES r041.organization NOT NULL,
    role text NOT NULL CHECK(role IN ('awarding','delivering','coordinating')),
    PRIMARY KEY (organization,revision,institution),
    FOREIGN KEY (organization,revision) REFERENCES r043.implementation,
    FOREIGN KEY (organization,institution,access_scope) REFERENCES r043.institution_scope(organization,institution,access_scope)
);
CREATE TABLE r043.campaign (
    organization text, revision text, institution text NOT NULL, cohort int NOT NULL CHECK(cohort BETWEEN 1900 AND 2200),
    label text,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.offering (
    organization text, revision text, campaign text NOT NULL, implementation text, direction text NOT NULL,
    observed_program text, source_match_status text NOT NULL,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.offering_unit (
    organization text, revision text, unit text,
    PRIMARY KEY (organization,revision,unit),
    FOREIGN KEY (organization,revision) REFERENCES r043.offering
);
CREATE TABLE r043.org_edge (
    organization text, revision text, subject_kind text NOT NULL,
    subject_key text NOT NULL, relation_kind text NOT NULL,
    target_kind text NOT NULL, target_key text, valid_period daterange CHECK(NOT isempty(valid_period)),
    PRIMARY KEY (organization,revision),
    CHECK ((relation_kind,subject_kind,target_kind) IN (
        ('administrative_subordination','unit','unit'),('legal_membership','unit','institution'),
        ('site_location','unit','campus'),('program_delivery','program','unit'),
        ('direction_department_observed','direction','unit'))),
    CHECK (relation_kind<>'administrative_subordination' OR target_key IS NULL OR valid_period IS NOT NULL),
    CHECK (subject_kind<>target_kind OR subject_key<>target_key)
);
CREATE TABLE r043.pool_offer (
    organization text, revision text, pool text NOT NULL, offering text NOT NULL,
    PRIMARY KEY (organization,revision)
);

CREATE TABLE r043.plan_content (
    organization text, revision text, plan_revision text NOT NULL,
    plan_key text NOT NULL, implementation text NOT NULL, plan_document_status text NOT NULL,
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.block (
    organization text, revision text, code text, label text NOT NULL,
    PRIMARY KEY (organization,revision,code),
    FOREIGN KEY (organization,revision) REFERENCES r043.plan_content
);
CREATE TABLE r043.choice_group (
    organization text, revision text, code text, block text NOT NULL, required_count int NOT NULL CHECK(required_count>0),
    PRIMARY KEY (organization,revision,code),
    FOREIGN KEY (organization,revision,block) REFERENCES r043.block
);
CREATE TABLE r043.plan_item (
    organization text, revision text, source_key text, source_line int NOT NULL,
    discipline uuid NOT NULL REFERENCES r043.identity(id), label text NOT NULL,
    semester int CHECK(semester>0), course int, hours numeric CHECK(hours>=0), credits numeric CHECK(credits>=0),
    control_forms text[], source_control text, chair text, weeks int,
    audited_hours numeric, semester_audited_hours numeric, lectures numeric, labs numeric, practices numeric,
    self_study numeric, total_hours numeric, total_credits numeric, total_lectures numeric, total_labs numeric,
    total_practices numeric, total_self_study numeric, block text, choice_group text,
    PRIMARY KEY (organization,revision,source_key), UNIQUE (organization,revision,source_line),
    FOREIGN KEY (organization,revision) REFERENCES r043.plan_content,
    FOREIGN KEY (organization,revision,block) REFERENCES r043.block,
    FOREIGN KEY (organization,revision,choice_group) REFERENCES r043.choice_group,
    CHECK (control_forms IS NULL OR (cardinality(control_forms)>0 AND array_position(control_forms,NULL) IS NULL))
);
CREATE TABLE r043.taxonomy (
    organization text, revision text, taxonomy_key text NOT NULL, taxonomy_version text NOT NULL,
    cardinality_expected int NOT NULL CHECK(cardinality_expected>0),
    PRIMARY KEY (organization,revision)
);
CREATE TABLE r043.category (
    organization text, revision text, code text, parent text,
    PRIMARY KEY (organization,revision,code),
    FOREIGN KEY (organization,revision) REFERENCES r043.taxonomy,
    FOREIGN KEY (organization,revision,parent) REFERENCES r043.category DEFERRABLE INITIALLY DEFERRED,
    CHECK (code<>parent)
);
CREATE TABLE r043.classification (
    organization text, revision text, content_revision text NOT NULL, plan_source_key text NOT NULL,
    taxonomy_revision text NOT NULL, taxonomy_subject text NOT NULL,
    proposed_category text NOT NULL, method text NOT NULL, method_version text NOT NULL,
    confidence numeric CHECK(confidence BETWEEN 0 AND 1), input_digest text NOT NULL,
    PRIMARY KEY (organization,revision),
    FOREIGN KEY (organization,content_revision,plan_source_key) REFERENCES r043.plan_item,
    FOREIGN KEY (organization,taxonomy_revision,proposed_category) REFERENCES r043.category,
    UNIQUE (organization,revision,taxonomy_revision)
);

CREATE TABLE r043.classification_decision (
    organization text, revision text, taxonomy_revision text, category text NOT NULL,
    reviewer name NOT NULL, rationale text NOT NULL CHECK(btrim(rationale)<>''),
    PRIMARY KEY (organization,revision),
    FOREIGN KEY (organization,revision,taxonomy_revision) REFERENCES r043.classification(organization,revision,taxonomy_revision),
    FOREIGN KEY (organization,taxonomy_revision,category) REFERENCES r043.category
);

CREATE FUNCTION r043.render_period(period daterange) RETURNS text
LANGUAGE sql STABLE STRICT SET DateStyle TO 'ISO, YMD' AS $$ SELECT period::text $$;

CREATE VIEW r043.payload AS
 SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] value FROM r043.institution x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r043.unit x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r043.campus x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r043.direction x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r043.profile x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r043.standard x
 UNION ALL SELECT x.organization,x.revision,to_jsonb(x)-ARRAY['organization','revision'] ||
     jsonb_build_object('parties', (SELECT jsonb_agg(to_jsonb(y)-ARRAY['organization','revision'] ORDER BY y.institution COLLATE "C")
        FROM r043.joint_party y WHERE (y.organization,y.revision)=(x.organization,x.revision))) FROM r043.implementation x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r043.campaign x
 UNION ALL SELECT x.organization,x.revision,to_jsonb(x)-ARRAY['organization','revision'] ||
     jsonb_build_object('units', (SELECT jsonb_agg(y.unit ORDER BY y.unit COLLATE "C") FROM r043.offering_unit y
         WHERE (y.organization,y.revision)=(x.organization,x.revision))) FROM r043.offering x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] ||
     jsonb_build_object('valid_period',r043.render_period(x.valid_period)) FROM r043.org_edge x
 UNION ALL SELECT organization,revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r043.pool_offer x
 UNION ALL SELECT x.organization,x.revision,to_jsonb(x)-ARRAY['organization','revision'] ||
     jsonb_build_object('items',(SELECT jsonb_agg(to_jsonb(y)-ARRAY['organization','revision','discipline'] ORDER BY source_line)
            FROM r043.plan_item y WHERE (y.organization,y.revision)=(x.organization,x.revision)),
        'blocks',(SELECT jsonb_agg(to_jsonb(y)-ARRAY['organization','revision'] ORDER BY code COLLATE "C")
            FROM r043.block y WHERE (y.organization,y.revision)=(x.organization,x.revision)),
        'choices',(SELECT jsonb_agg(to_jsonb(y)-ARRAY['organization','revision'] ORDER BY code COLLATE "C")
            FROM r043.choice_group y WHERE (y.organization,y.revision)=(x.organization,x.revision)))
     FROM r043.plan_content x
 UNION ALL SELECT x.organization,x.revision,to_jsonb(x)-ARRAY['organization','revision'] ||
    jsonb_build_object('categories',(SELECT jsonb_agg(jsonb_build_array(y.code,y.parent) ORDER BY y.code COLLATE "C")
       FROM r043.category y WHERE (y.organization,y.revision)=(x.organization,x.revision))) FROM r043.taxonomy x
 UNION ALL SELECT x.organization,x.revision,to_jsonb(x)-ARRAY['organization','revision'] ||
     jsonb_build_object('review_status',CASE WHEN d.revision IS NULL THEN 'needs_review' ELSE 'approved' END,
                        'approved_category',d.category,'decision',d.rationale)
     FROM r043.classification x LEFT JOIN r043.classification_decision d USING(organization,revision);
