-- Insert ONLY into the independent, disposable lab AFTER characterizing 0008.
CREATE SCHEMA audit_lab;
CREATE FUNCTION audit_lab.guard() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
DECLARE state text;
BEGIN
 IF TG_TABLE_NAME='ingestion_run' THEN
   IF OLD.status IN ('succeeded','partial') THEN
     RAISE EXCEPTION 'already sealed' USING ERRCODE='55000';
   END IF;
 ELSE
   SELECT status INTO STRICT state FROM ing.ingestion_run WHERE id=NEW.run_id FOR UPDATE;
   IF state <> 'running' THEN
     RAISE EXCEPTION 'intake closed' USING ERRCODE='55000';
   END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER closed_run BEFORE UPDATE ON ing.ingestion_run
 FOR EACH ROW EXECUTE FUNCTION audit_lab.guard();
CREATE TRIGGER closed_queue BEFORE INSERT ON ing.quarantine_item
 FOR EACH ROW EXECUTE FUNCTION audit_lab.guard();

-- Partial selector for explicit, known intervals only. Return every match.
-- Caller rejects zero/multiple rows. Does not convert unknown to infinity.
CREATE FUNCTION audit_lab.at_date(org uuid, v date,k timestamptz)
RETURNS SETOF uuid LANGUAGE sql STABLE AS $$
 SELECT x.version_id FROM core.organization_version x
 WHERE x.entity_id=org AND x.recorded_at<=k
   AND (x.valid_from_open OR x.valid_from<=v)
   AND (x.valid_to_open OR x.valid_to>v)
   AND NOT EXISTS (SELECT FROM core.organization_version next
       WHERE next.supersedes_version_id=x.version_id AND next.recorded_at<=k)
$$;
