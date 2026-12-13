-- Fixed relational projection for the curriculum workload. No dynamic ORM.
CREATE SCHEMA catalog;
CREATE TABLE catalog.university(
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 external_key text NOT NULL UNIQUE, name text NOT NULL
);
CREATE TABLE catalog.direction(
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 university_id int NOT NULL REFERENCES catalog.university,
 external_key text NOT NULL UNIQUE, code text NOT NULL, name text NOT NULL,
 UNIQUE(university_id,code)
);
CREATE TABLE catalog.program(
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 direction_id int NOT NULL REFERENCES catalog.direction, external_key text NOT NULL UNIQUE,
 code text NOT NULL, name text NOT NULL, campus_scope text
);
CREATE INDEX program_direction ON catalog.program(direction_id);
CREATE INDEX program_code ON catalog.program(code);
CREATE TABLE catalog.plan(
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 program_id int NOT NULL REFERENCES catalog.program, external_key text NOT NULL UNIQUE,
 start_year int, document_url text
);
CREATE INDEX plan_program ON catalog.plan(program_id);
CREATE TABLE catalog.line(
 plan_id int NOT NULL REFERENCES catalog.plan, ordinal int NOT NULL CHECK(ordinal>=1),
 external_key text NOT NULL UNIQUE, discipline_name text, semester int CHECK(semester>=1),
 hours int CHECK(hours>=0), credits numeric CHECK(credits>=0),
 PRIMARY KEY(plan_id,ordinal)
);
CREATE TABLE catalog.offering(
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 external_key text NOT NULL UNIQUE, program_id int REFERENCES catalog.program,
 direction_id int REFERENCES catalog.direction, year int NOT NULL, campus_scope text
);
INSERT INTO catalog.university(external_key,name) SELECT external_key,name FROM public.universities;
INSERT INTO catalog.direction(university_id,external_key,code,name)
 SELECT e.id,d.external_key,d.code,d.name FROM public.directions d JOIN public.universities u ON d.university_id=u.id JOIN catalog.university e ON u.external_key=e.external_key;
INSERT INTO catalog.program(direction_id,external_key,code,name,campus_scope)
 SELECT v.id,p.external_key,p.code,p.name,p.campus_scope FROM public.educational_programs p JOIN public.directions d ON d.id=p.direction_id JOIN catalog.direction v ON v.external_key=d.external_key;
INSERT INTO catalog.plan(program_id,external_key,start_year,document_url)
 SELECT v.id,s.external_key,s.start_year,s.document_url FROM public.study_plans s JOIN public.educational_programs p ON s.program_id=p.id JOIN catalog.program v ON v.external_key=p.external_key;
INSERT INTO catalog.line
 SELECT v.id,i.ordinal,i.external_key,i.discipline_name,i.semester,i.hours,i.credits FROM public.curriculum_items i JOIN public.study_plans s ON i.study_plan_id=s.id JOIN catalog.plan v ON v.external_key=s.external_key;
INSERT INTO catalog.offering(external_key,program_id,direction_id,year,campus_scope)
 SELECT o.external_key,v.id,w.id,o.year,o.campus_scope FROM public.program_offerings o LEFT JOIN public.educational_programs p ON p.id=o.program_id LEFT JOIN catalog.program v ON v.external_key=p.external_key LEFT JOIN public.directions d ON d.id=o.direction_id LEFT JOIN catalog.direction w ON w.external_key=d.external_key;

CREATE TABLE catalog.artifact(
 id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 external_key text NOT NULL UNIQUE, sha256 varchar(64), url text
);
CREATE TABLE catalog.plan_artifact(
 plan_id int REFERENCES catalog.plan,
 artifact_id int REFERENCES catalog.artifact,
 PRIMARY KEY(plan_id,artifact_id)
);
INSERT INTO catalog.artifact(external_key,sha256,url) SELECT external_key,sha256,requested_url FROM public.source_artifacts;
INSERT INTO catalog.plan_artifact
 SELECT DISTINCT p.id,ar.id FROM public.study_plans s
 JOIN public.study_plan_evidence se ON se.study_plan_id=s.id
 JOIN public.source_evidence e ON e.id=se.evidence_id
 JOIN public.source_artifacts f ON f.id=e.source_artifact_id
 JOIN catalog.artifact ar ON f.external_key=ar.external_key
 JOIN catalog.plan p ON p.external_key=s.external_key;