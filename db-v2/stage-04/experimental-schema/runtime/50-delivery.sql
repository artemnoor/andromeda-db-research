CREATE ROLE s041_project NOLOGIN;
CREATE TABLE r041.projection (
    organization text, channel text, version text NOT NULL,
    components text[] NOT NULL,
    PRIMARY KEY (organization,channel),
    FOREIGN KEY (organization,channel,version) REFERENCES r041.release
);
CREATE TABLE r041.projected_event (
    organization text, channel text, command text, effect text NOT NULL CHECK (effect IN ('applied','stale')),
    PRIMARY KEY (organization,channel,command),
    FOREIGN KEY (organization,channel,command) REFERENCES r041.release_event
);
CREATE TRIGGER projected_event_immutable BEFORE UPDATE OR DELETE ON r041.projected_event
FOR EACH ROW EXECUTE FUNCTION r041.immutable();

CREATE FUNCTION a041.rebuild_projection(org text,ch text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE active text;
BEGIN
    PERFORM r041.authorize(org,'project');
    PERFORM r041.release_lock(org,ch);
    SELECT h.version INTO active FROM r041.release_head h JOIN r041.release r USING (organization,channel,version)
       JOIN r041.policy_head p ON (p.organization,p.channel,p.version)=(r.organization,r.channel,r.policy_version)
       WHERE (h.organization,h.channel)=(org,ch);
    IF active IS NULL THEN
        DELETE FROM r041.projection p WHERE (p.organization,p.channel)=(org,ch);
        RETURN NULL;
    END IF;
    INSERT INTO r041.projection
        SELECT organization,channel,version,components FROM r041.release WHERE (organization,channel,version)=(org,ch,active)
        ON CONFLICT (organization,channel) DO UPDATE SET version=excluded.version, components=excluded.components;
    RETURN active;
END $$;

CREATE FUNCTION a041.apply_projection(org text,ch text,cmd text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE recorded text; selected text; active text;
BEGIN
    PERFORM r041.authorize(org,'project');
    PERFORM r041.release_lock(org,ch);
    SELECT effect INTO recorded FROM r041.projected_event WHERE (organization,channel,command)=(org,ch,cmd);
    IF FOUND THEN RETURN recorded; END IF;
    SELECT version INTO STRICT selected FROM r041.release_event WHERE (organization,channel,command)=(org,ch,cmd);
    SELECT h.version INTO active FROM r041.release_head h WHERE (h.organization,h.channel)=(org,ch);
    IF selected=active THEN
        INSERT INTO r041.projection
            SELECT organization,channel,version,components FROM r041.release
            WHERE (organization,channel,version)=(org,ch,selected)
            ON CONFLICT (organization,channel) DO UPDATE SET
                version=excluded.version, components=excluded.components;
        recorded:='applied';
    ELSE
        recorded:='stale';
    END IF;
    INSERT INTO r041.projected_event VALUES (org,ch,cmd,recorded);
    RETURN recorded;
END $$;

CREATE FUNCTION a041.deliver(org text,ch text,expected_release text, mode text,
                              term text DEFAULT '', offset_rows int DEFAULT 0, page_size int DEFAULT 25) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE live text; result jsonb;
BEGIN
    IF mode IS NULL OR mode NOT IN ('cache','search','export') OR term IS NULL
       OR offset_rows IS NULL OR offset_rows<0 OR page_size IS NULL OR page_size<1 OR page_size>100 THEN
        RAISE EXCEPTION 'invalid delivery parameters';
    END IF;
    PERFORM r041.authorize(org,'read');
    -- Readers may run together; publication and release revocation wait for the output transaction.
    PERFORM pg_advisory_xact_lock_shared(hashtextextended(jsonb_build_array('release',org,ch)::text,0));
    live:=a041.emit_release(org,ch);
    IF live IS NULL OR expected_release IS DISTINCT FROM live THEN
        RETURN jsonb_build_object('status','stale','items',jsonb_build_array());
    END IF;
    IF NOT EXISTS (SELECT 1 FROM r041.projection p WHERE (p.organization,p.channel,p.version)=(org,ch,live)) THEN
        RETURN jsonb_build_object('status','not_ready','items',jsonb_build_array());
    END IF;
    SELECT jsonb_agg(item ORDER BY item COLLATE "C") INTO result
        FROM (SELECT item FROM r041.projection p CROSS JOIN LATERAL unnest(p.components) AS x(item)
              WHERE (p.organization,p.channel,p.version)=(org,ch,live)
                AND (mode<>'search' OR strpos(lower(item),lower(term))>0)
              ORDER BY item COLLATE "C" OFFSET offset_rows LIMIT page_size) hits;
    RETURN jsonb_build_object('status','ok','version',live,'items',coalesce(result,'[]'::jsonb));
END $$;
