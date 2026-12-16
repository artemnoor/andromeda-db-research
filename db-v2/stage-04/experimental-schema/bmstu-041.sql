CREATE SCHEMA bm041;
CREATE TABLE bm041.source_file (
    family text PRIMARY KEY, payload bytea NOT NULL,
    sha text GENERATED ALWAYS AS (encode(sha256(payload),'hex')) STORED
);
CREATE TABLE bm041.source_row (
    family text REFERENCES bm041.source_file NOT NULL, line_number int NOT NULL,
    external_key text NOT NULL, document jsonb NOT NULL,
    PRIMARY KEY (family,line_number)
);
CREATE TABLE bm041.direction (
    id text PRIMARY KEY, code text, name text NOT NULL, nominal_months int CHECK (nominal_months>=0),
    educational_level text, qualification text
);
CREATE TABLE bm041.exam (id text PRIMARY KEY, code text, name text NOT NULL);
CREATE TABLE bm041.requirement (
    id text PRIMARY KEY, campaign text REFERENCES lab.campaign, direction text REFERENCES bm041.direction,
    observed_direction text NOT NULL,
    applicant_category text, locator jsonb
);
CREATE TABLE bm041.requirement_node (
    requirement text REFERENCES bm041.requirement, ordinal int[] NOT NULL,
    parent int[], operator text NOT NULL CHECK (operator IN ('AND','OR','leaf')),
    minimum_choices int, exam_ordinal int,
    CHECK ((operator='leaf')=(exam_ordinal IS NOT NULL)),
    CHECK (minimum_choices IS NULL OR (operator='OR' AND minimum_choices>0)),
    PRIMARY KEY (requirement,ordinal),
    FOREIGN KEY (requirement,parent) REFERENCES bm041.requirement_node DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE bm041.exam_option (
    requirement text REFERENCES bm041.requirement, ordinal integer CHECK(ordinal>0), exam text REFERENCES bm041.exam,
    subject_code text, minimum_score int CHECK (minimum_score BETWEEN 0 AND 100),
    tiebreak_rank int CHECK(tiebreak_rank>0), tiebreak_notation text, choice boolean,
    PRIMARY KEY(requirement,ordinal)
);
CREATE TABLE bm041.achievement (
    id text PRIMARY KEY, campaign text REFERENCES lab.campaign, name text, additional_points int,
    required_document text, locator jsonb
);
ALTER TABLE bm041.requirement_node ADD FOREIGN KEY (requirement,exam_ordinal)
    REFERENCES bm041.exam_option DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE bm041.offer_requirement (
    id text PRIMARY KEY, offer text REFERENCES lab.offering NOT NULL,
    requirement text REFERENCES bm041.requirement NOT NULL
);
CREATE TABLE bm041.plan_identity_evidence (
    id text PRIMARY KEY REFERENCES lab.plan, source_year int, start_year int, edition text,
    header_relation text, identity_check text
);
CREATE TABLE bm041.course (id text PRIMARY KEY, name text NOT NULL, program text REFERENCES lab.program);

CREATE FUNCTION bm041.evaluate_requirement(rule_id text, node_path int[], scores jsonb) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE kind text; minimum_choices int; option_id int; score int; points int;
        passed int; failed int; pending int; needed int;
BEGIN
    SELECT n.operator,n.minimum_choices,n.exam_ordinal INTO STRICT kind,minimum_choices,option_id
        FROM bm041.requirement_node n WHERE (n.requirement,n.ordinal)=(rule_id,node_path);
    IF kind='leaf' THEN
        SELECT (scores->>e.exam)::int,e.minimum_score INTO STRICT score,points
            FROM bm041.exam_option e WHERE (e.requirement,e.ordinal)=(rule_id,option_id);
        RETURN CASE WHEN score IS NULL OR points IS NULL THEN 'unknown'
                    WHEN score>=points THEN 'pass' ELSE 'fail' END;
    END IF;
    SELECT count(*) FILTER(WHERE state='pass'),count(*) FILTER(WHERE state='fail'),
           count(*) FILTER(WHERE state='unknown') INTO passed,failed,pending
        FROM (SELECT bm041.evaluate_requirement(rule_id,n.ordinal,scores) state
              FROM bm041.requirement_node n WHERE n.requirement=rule_id AND n.parent=node_path) children;
    needed:=CASE WHEN kind='AND' THEN passed+failed+pending ELSE coalesce(minimum_choices,1) END;
    RETURN CASE WHEN passed>=needed THEN 'pass'
                WHEN passed+pending<needed THEN 'fail' ELSE 'unknown' END;
END $$;
