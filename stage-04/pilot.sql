CREATE SCHEMA classic;
CREATE TABLE classic.university (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 namespace int NOT NULL, code text NOT NULL, name text NOT NULL, UNIQUE(namespace,code)
);
CREATE TABLE classic.document (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 url text NOT NULL, digest text CHECK (digest ~ '^[0-9a-f]{64}$'),
 namespace int NOT NULL, code text NOT NULL, UNIQUE(namespace,code)
);
CREATE TABLE classic.observation (
 university_id bigint NOT NULL REFERENCES classic.university,
 document_id bigint NOT NULL REFERENCES classic.document,
 kind text NOT NULL, observation text NOT NULL, locator text NOT NULL,
 boundary text NOT NULL, typed_value jsonb NOT NULL,
 PRIMARY KEY (university_id,document_id,kind)
);
CREATE VIEW classic.card AS
 SELECT u.namespace,u.code,u.name,d.url,o.kind,o.observation,o.locator,o.boundary,o.typed_value
 FROM classic.university u JOIN classic.observation o ON u.id=o.university_id
 JOIN classic.document d ON d.id=o.document_id;