CREATE TABLE control (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    published integer,
    rights_epoch bigint NOT NULL DEFAULT 0
);
INSERT INTO control DEFAULT VALUES;

CREATE TABLE editions (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parent integer REFERENCES editions,
    command_id text UNIQUE NOT NULL,
    request_sha text NOT NULL,
    registered date NOT NULL,
    available date NOT NULL CHECK (available >= registered),
    manifest_sha text NOT NULL,
    rules_version integer NOT NULL CHECK (rules_version = 1)
);
ALTER TABLE control ADD FOREIGN KEY (published) REFERENCES editions;

CREATE TABLE outbox (
    edition integer PRIMARY KEY REFERENCES editions,
    completed boolean NOT NULL DEFAULT false,
    published_on date,
    CHECK (completed = (published_on IS NOT NULL))
);

CREATE TABLE documents (
    sha text PRIMARY KEY,
    content bytea NOT NULL,
    CHECK (sha = encode(sha256(content), 'hex'))
);
CREATE TABLE editions_documents (
    edition integer REFERENCES editions,
    sha text REFERENCES documents,
    PRIMARY KEY (edition, sha)
);

CREATE TABLE intake_review (
    edition integer REFERENCES editions,
    ordinal integer,
    source_sha text NOT NULL REFERENCES documents,
    payload jsonb NOT NULL,
    PRIMARY KEY (edition, ordinal)
);

CREATE TABLE editions_universities (
    edition integer REFERENCES editions,
    university text NOT NULL,
    revision integer REFERENCES editions NOT NULL,
    PRIMARY KEY (edition, university)
);
CREATE TABLE rights (
    actor text NOT NULL,
    scope text NOT NULL,
    PRIMARY KEY (actor, scope)
);
ALTER TABLE rights ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_grants ON rights FOR SELECT
    USING (actor = current_setting('andromeda.actor', true));

CREATE TABLE facts (
    revision integer REFERENCES editions,
    university text NOT NULL,
    key text NOT NULL,
    valid daterange NOT NULL CHECK (NOT isempty(valid)),
    value jsonb NOT NULL,
    title text NOT NULL,
    evidence text NOT NULL,
    source_sha text NOT NULL REFERENCES documents,
    publisher text NOT NULL CHECK (publisher <> ''),
    document_no text NOT NULL CHECK (document_no <> ''),
    scope text NOT NULL,
    PRIMARY KEY (revision, university, key, valid)
);
ALTER TABLE facts ENABLE ROW LEVEL SECURITY;
CREATE POLICY read_facts ON facts FOR SELECT
    USING (scope = '' OR EXISTS (SELECT FROM rights WHERE rights.scope = facts.scope));

CREATE TABLE nodes (
    edition integer REFERENCES editions,
    id text NOT NULL,
    scope text NOT NULL,
    PRIMARY KEY (edition, id)
);
ALTER TABLE nodes ENABLE ROW LEVEL SECURITY;
CREATE POLICY read_nodes ON nodes FOR SELECT
    USING (scope = '' OR EXISTS (SELECT FROM rights WHERE rights.scope = nodes.scope));
CREATE TABLE edges (
    edition integer NOT NULL,
    origin text NOT NULL,
    destination text NOT NULL CHECK (origin <> destination),
    relation text NOT NULL CHECK (relation IN ('hierarchy', 'cooperation')),
    PRIMARY KEY (edition, origin, destination, relation),
    FOREIGN KEY (edition, origin) REFERENCES nodes,
    FOREIGN KEY (edition, destination) REFERENCES nodes
);
ALTER TABLE edges ENABLE ROW LEVEL SECURITY;
CREATE POLICY read_edges ON edges FOR SELECT USING (
    EXISTS (SELECT FROM nodes WHERE (nodes.edition, nodes.id) = (edges.edition, edges.origin))
    AND EXISTS (SELECT FROM nodes WHERE (nodes.edition, nodes.id) = (edges.edition, edges.destination))
);

CREATE TABLE summaries (
    edition integer REFERENCES editions,
    university text NOT NULL,
    scope text NOT NULL,
    total bigint NOT NULL,
    PRIMARY KEY (edition, university, scope)
);
ALTER TABLE summaries ENABLE ROW LEVEL SECURITY;
CREATE POLICY read_summaries ON summaries FOR SELECT
    USING (scope = '' OR EXISTS (SELECT FROM rights WHERE rights.scope = summaries.scope));
CREATE TABLE reachability (
    edition integer REFERENCES editions,
    epoch bigint NOT NULL,
    actor text NOT NULL,
    origin text NOT NULL,
    paths jsonb NOT NULL,
    PRIMARY KEY (edition, epoch, actor, origin)
);