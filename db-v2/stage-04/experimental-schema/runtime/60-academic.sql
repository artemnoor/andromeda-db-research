CREATE TABLE r041.academic_program (
    organization text REFERENCES r041.organization, id text, national_code text NOT NULL,
    label text NOT NULL, level text NOT NULL,
    PRIMARY KEY (organization,id)
);
CREATE TABLE r041.program_variant (
    organization text, program text, variant text, form text NOT NULL, duration_months integer NOT NULL CHECK(duration_months>0),
    PRIMARY KEY(organization,program,variant),
    FOREIGN KEY(organization,program) REFERENCES r041.academic_program
);
CREATE TABLE r041.curriculum_version (
    organization text, program text, variant text, id text, cohort_year int NOT NULL,
    evidence text NOT NULL, PRIMARY KEY (organization,program,variant,id),
    FOREIGN KEY (organization,program,variant) REFERENCES r041.program_variant,
    FOREIGN KEY (organization,evidence) REFERENCES r041.evidence(organization,id)
);
CREATE TABLE r041.curriculum_item (
    organization text, program text, variant text, plan text, position int CHECK(position>0),
    semester int NOT NULL CHECK(semester>0), label text NOT NULL,
    workload numeric CHECK(workload>=0), unit text CHECK(unit IN ('academic_hour','astronomical_hour','credit')),
    CHECK ((workload IS NULL)=(unit IS NULL)),
    PRIMARY KEY (organization,program,variant,plan,position),
    FOREIGN KEY (organization,program,variant,plan) REFERENCES r041.curriculum_version
);
CREATE TABLE r041.joint_program (
    id text PRIMARY KEY, lead_organization text NOT NULL, lead_program text NOT NULL,
    partner_organization text REFERENCES r041.organization NOT NULL,
    evidence text NOT NULL, effective daterange NOT NULL CHECK(NOT isempty(effective)),
    CHECK (lead_organization<>partner_organization),
    FOREIGN KEY (lead_organization,lead_program) REFERENCES r041.academic_program,
    FOREIGN KEY (lead_organization,evidence) REFERENCES r041.evidence(organization,id)
);

CREATE FUNCTION a041.academic_plan(org text,pid text,variant_id text,cohort int)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'read');
    RETURN (SELECT jsonb_agg(jsonb_build_object('plan',p.id,'evidence',p.evidence,
       'items',(SELECT jsonb_agg(jsonb_build_object('label',i.label,'semester',i.semester,
                    'workload',i.workload,'unit',i.unit) ORDER BY i.position)
                FROM r041.curriculum_item i WHERE (i.organization,i.program,i.variant,i.plan)=(org,pid,variant_id,p.id)))
                ORDER BY p.id)
            FROM r041.curriculum_version p WHERE (p.organization,p.program,p.variant,p.cohort_year)=(org,pid,variant_id,cohort));
END $$;
CREATE FUNCTION a041.joint_program(org text,agreement text,valid_on date) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE item r041.joint_program;
BEGIN
    PERFORM r041.authorize(org,'read');
    SELECT * INTO item FROM r041.joint_program j WHERE j.lead_organization=org AND j.id=agreement
        AND j.effective @> valid_on;
    IF NOT FOUND THEN RETURN NULL; END IF;
    PERFORM r041.authorize(item.partner_organization,'read');
    RETURN jsonb_build_object('program',item.lead_program,'partner',item.partner_organization,'evidence',item.evidence);
END $$;

CREATE TABLE r041.saved_guidance (
    organization text REFERENCES r041.organization, id text, subject name NOT NULL,
    questionnaire_version text NOT NULL, outcome_code text NOT NULL,
    expires_at timestamptz NOT NULL, revoked_at timestamptz,
    PRIMARY KEY (organization,id)
);
CREATE FUNCTION a041.saved_guidance(org text,result_id text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'read');
    RETURN (SELECT jsonb_build_object('version',g.questionnaire_version,'outcome',g.outcome_code)
            FROM r041.saved_guidance g WHERE (g.organization,g.id,g.subject)=(org,result_id,session_user)
                AND revoked_at IS NULL AND expires_at>clock_timestamp() FOR SHARE);
END $$;
