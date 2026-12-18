-- Research only. Trusted fixture writes in a disposable database.
CREATE EXTENSION IF NOT EXISTS btree_gist;
SET ROLE andromeda_db2_owner;
CREATE SCHEMA campus_lab;
CREATE TABLE campus_lab.club (
 id uuid PRIMARY KEY, org uuid NOT NULL REFERENCES core.organization, name text NOT NULL);
CREATE TABLE campus_lab.venue (
 id uuid PRIMARY KEY, site_version uuid NOT NULL REFERENCES core.campus_version, room text NOT NULL,
 UNIQUE(site_version,room));
CREATE TABLE campus_lab.member (
 id uuid PRIMARY KEY, org uuid NOT NULL REFERENCES core.organization);
CREATE TABLE campus_lab.event (
 id uuid PRIMARY KEY, club uuid NOT NULL REFERENCES campus_lab.club);
CREATE TABLE campus_lab.edition (
 id uuid PRIMARY KEY, event uuid NOT NULL REFERENCES campus_lab.event, rev int NOT NULL,
 title text NOT NULL, venue uuid NOT NULL REFERENCES campus_lab.venue,
 slot tstzrange NOT NULL CHECK (NOT isempty(slot) AND lower_inc(slot) AND NOT upper_inc(slot)
   AND NOT lower_inf(slot) AND NOT upper_inf(slot)),
 obs uuid NOT NULL REFERENCES prv.observation, decision uuid NOT NULL REFERENCES gov.editorial_decision,
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(), UNIQUE(event,rev));
CREATE TABLE campus_lab.participation (
 edition uuid REFERENCES campus_lab.edition, member uuid REFERENCES campus_lab.member,
 role text CHECK(role IN ('organizer','speaker','guest')), PRIMARY KEY(edition,member,role));
-- Mutable projection only. Editions and sealed payloads keep history.
CREATE TABLE campus_lab.booking (
 event uuid PRIMARY KEY REFERENCES campus_lab.event, venue uuid NOT NULL REFERENCES campus_lab.venue,
 slot tstzrange NOT NULL, EXCLUDE USING gist(venue WITH =,slot WITH &&));
CREATE TABLE campus_lab.issue (
 edition uuid PRIMARY KEY REFERENCES campus_lab.edition, orgs uuid[] NOT NULL,
 payload jsonb NOT NULL, digest text NOT NULL CHECK(digest=prv.json_digest(payload)));
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['club','venue','member','event','edition','participation','issue','booking'] LOOP
  EXECUTE format('ALTER TABLE campus_lab.%I ENABLE ROW LEVEL SECURITY',t);
  IF t <> 'booking' THEN
   EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE ON campus_lab.%I
                    FOR EACH ROW EXECUTE FUNCTION prv.immutable_row()',t);
  END IF;
 END LOOP;
END $$;

CREATE FUNCTION campus_lab.seal(tok text, v uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE
 body jsonb;
 owners uuid[];
BEGIN
 SELECT jsonb_build_object('event',e.event,'edition',e.id,'rev',e.rev,'title',e.title,
       'club',c.name,'room',s.room,'site',s.site_version,
       'start',extract(epoch FROM lower(e.slot)), 'end',extract(epoch FROM upper(e.slot)),
       'roles',p.roles,'observation',o.id,'decision',d.id),
       ARRAY(SELECT DISTINCT x FROM unnest(ARRAY[c.org,site.organization_id]||p.orgs) x ORDER BY x)
 INTO STRICT body,owners
 FROM campus_lab.edition e JOIN campus_lab.event a ON e.event=a.id
 JOIN campus_lab.club c ON a.club=c.id JOIN campus_lab.venue s ON s.id=e.venue
 JOIN core.campus_version site ON site.version_id=s.site_version
 JOIN prv.traceable_observation o ON o.id=e.obs AND o.organization_id=c.org
 JOIN gov.editorial_decision d ON d.id=e.decision AND d.organization_id=c.org AND d.status='effective'
 JOIN LATERAL (SELECT array_agg(m.org) orgs,
     jsonb_agg(jsonb_build_object('id',m.id,'role',r.role) ORDER BY m.id,r.role) roles
   FROM campus_lab.participation r JOIN campus_lab.member m ON m.id=r.member
   WHERE r.edition=e.id) p ON p.orgs IS NOT NULL WHERE e.id=v;
 PERFORM gov.authorize_joint(tok,'publish',owners,'campus','event',v::text,'campus-v1','canonical');
 INSERT INTO campus_lab.booking SELECT event,venue,slot FROM campus_lab.edition WHERE id=v
 ON CONFLICT(event) DO UPDATE SET venue=excluded.venue,slot=excluded.slot;
 INSERT INTO campus_lab.issue VALUES(v,owners,body,prv.json_digest(body));
 RETURN prv.json_digest(body);
END $$;
CREATE FUNCTION campus_lab.get_issue(tok text,v uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE item campus_lab.issue;
BEGIN
 SELECT * INTO STRICT item FROM campus_lab.issue WHERE edition=v;
 PERFORM gov.authorize_joint(tok,'read',item.orgs,'campus','event',v::text,'campus-v1','published');
 RETURN item.payload;
END $$;
REVOKE ALL ON FUNCTION campus_lab.seal(text,uuid), campus_lab.get_issue(text,uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA campus_lab TO andromeda_db2_editor,andromeda_db2_reader;
GRANT EXECUTE ON FUNCTION campus_lab.seal(text,uuid) TO andromeda_db2_editor;
GRANT EXECUTE ON FUNCTION campus_lab.get_issue(text,uuid) TO andromeda_db2_reader;
RESET ROLE;
