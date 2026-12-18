-- Trusted synthetic domain data only. The shared lifecycle stays in pub.
CREATE EXTENSION IF NOT EXISTS btree_gist;
SET ROLE andromeda_db2_owner;
CREATE SCHEMA campus_lab;
CREATE TABLE campus_lab.club (
    id uuid PRIMARY KEY, org uuid NOT NULL REFERENCES core.organization, name text NOT NULL);
CREATE TABLE campus_lab.member (
    id uuid PRIMARY KEY, org uuid NOT NULL REFERENCES core.organization);
CREATE TABLE campus_lab.venue (
    id uuid PRIMARY KEY, version_id uuid UNIQUE NOT NULL, site_version uuid NOT NULL REFERENCES core.campus_version,
    room text NOT NULL, obs uuid NOT NULL REFERENCES prv.observation, decision uuid NOT NULL REFERENCES gov.editorial_decision,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(), UNIQUE(site_version,room));
CREATE TABLE campus_lab.event (
    id uuid PRIMARY KEY, club uuid NOT NULL REFERENCES campus_lab.club);
-- Freeze the two named roles in each edition. No mutable join back to a live roster.
CREATE TABLE campus_lab.edition (
    id uuid PRIMARY KEY, event uuid NOT NULL REFERENCES campus_lab.event, rev int NOT NULL,
    title text NOT NULL, venue uuid NOT NULL REFERENCES campus_lab.venue,
    slot tstzrange NOT NULL CHECK (NOT isempty(slot) AND lower_inc(slot) AND NOT upper_inc(slot)
       AND NOT lower_inf(slot) AND NOT upper_inf(slot)),
    organizer uuid NOT NULL REFERENCES campus_lab.member, speaker uuid NOT NULL REFERENCES campus_lab.member,
    obs uuid NOT NULL REFERENCES prv.observation, decision uuid NOT NULL REFERENCES gov.editorial_decision,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(), previous uuid,
    UNIQUE(event,rev), UNIQUE(event,id), FOREIGN KEY(event,previous) REFERENCES campus_lab.edition(event,id));
-- Mutable room occupancy does not enter the historical projection.
CREATE TABLE campus_lab.booking (
    event uuid PRIMARY KEY REFERENCES campus_lab.event, venue uuid NOT NULL REFERENCES campus_lab.venue,
    slot tstzrange NOT NULL, EXCLUDE USING gist(venue WITH =,slot WITH &&));
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['club','venue','member','event','edition','booking'] LOOP
        EXECUTE format('ALTER TABLE campus_lab.%I ENABLE ROW LEVEL SECURITY',t);
        IF t <> 'booking' THEN
            EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE ON campus_lab.%I
                            FOR EACH ROW EXECUTE FUNCTION prv.immutable_row()',t);
        END IF;
    END LOOP;
END $$;

CREATE OR REPLACE VIEW pub.domain_revision WITH (security_invoker=true) AS
SELECT 'campus'::text channel,'ext_venue'::text kind,v.version_id,v.id entity_id,
       site.organization_id root_org,ARRAY[site.organization_id] owners,
       NULL::date valid_from,NULL::date valid_to,true valid_from_open,true valid_to_open,
       v.recorded_at,NULL::uuid supersedes_version_id,v.obs observation_id,v.decision decision_id,
       jsonb_build_object('site',v.site_version,'room',v.room) fields,'[]'::jsonb dependencies
  FROM campus_lab.venue v JOIN core.campus_version site ON site.version_id=v.site_version
UNION ALL
SELECT 'campus','ext_event',e.id,e.event,c.org,
       ARRAY(SELECT DISTINCT x FROM unnest(ARRAY[c.org,m.org,s.org,site.organization_id]) x ORDER BY x),
       NULL,NULL,true,true,e.recorded_at,e.previous,e.obs,e.decision,
       jsonb_build_object('title',e.title,'club',c.name,'organizer',m.id,'speaker',s.id,
                          'start',extract(epoch FROM lower(e.slot)), 'end',extract(epoch FROM upper(e.slot))),
       jsonb_build_array(jsonb_build_object('kind','ext_venue','id',e.venue))
  FROM campus_lab.edition e JOIN campus_lab.event ev ON ev.id=e.event
  JOIN campus_lab.club c ON c.id=ev.club JOIN campus_lab.member m ON m.id=e.organizer
  JOIN campus_lab.member s ON s.id=e.speaker JOIN campus_lab.venue v ON v.id=e.venue
  JOIN core.campus_version site ON site.version_id=v.site_version;

INSERT INTO pub.publication_policy(policy_key,policy_version,channel,validator_version,required_components,sealed_digest)
SELECT 'campus-lab','1','campus','campus-v1',k,
       pub.compute_policy_digest('campus-lab','1','campus','campus-v1',k)
  FROM (VALUES (ARRAY['ext_event','ext_venue'])) kinds(k);
RESET ROLE;
