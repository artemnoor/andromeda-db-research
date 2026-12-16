CREATE TABLE r041.policy (
    organization text REFERENCES r041.organization NOT NULL, channel text NOT NULL, version text NOT NULL,
    required_kinds text[] NOT NULL CHECK (cardinality(required_kinds)>0 AND array_position(required_kinds,NULL) IS NULL),
    PRIMARY KEY (organization,channel,version)
);
CREATE TABLE r041.policy_head (
    organization text, channel text, version text NOT NULL,
    PRIMARY KEY (organization,channel),
    FOREIGN KEY (organization,channel,version) REFERENCES r041.policy
);
CREATE TRIGGER policy_immutable BEFORE UPDATE OR DELETE ON r041.policy
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.policy_requirement (
    organization text, channel text, policy_version text, kind text,
    required_version text NOT NULL, dependent_kinds text[] NOT NULL,
    PRIMARY KEY (organization,channel,policy_version,kind),
    FOREIGN KEY (organization,channel,policy_version) REFERENCES r041.policy,
    CHECK (array_position(dependent_kinds,NULL) IS NULL)
);
CREATE TRIGGER policy_requirement_immutable BEFORE UPDATE OR DELETE ON r041.policy_requirement
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.policy_seal (
    organization text, channel text, version text, digest text NOT NULL,
    PRIMARY KEY (organization,channel,version),
    FOREIGN KEY (organization,channel,version) REFERENCES r041.policy
);
CREATE TRIGGER policy_seal_immutable BEFORE UPDATE OR DELETE ON r041.policy_seal
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE FUNCTION r041.policy_rule_insert() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM 1 FROM r041.policy p WHERE (p.organization,p.channel,p.version)=
        (NEW.organization,NEW.channel,NEW.policy_version) FOR UPDATE;
    IF EXISTS (SELECT 1 FROM r041.policy_seal s WHERE (s.organization,s.channel,s.version)=
        (NEW.organization,NEW.channel,NEW.policy_version)) THEN
        RAISE EXCEPTION 'policy already sealed' USING ERRCODE='55000';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER policy_rule_insert BEFORE INSERT ON r041.policy_requirement
FOR EACH ROW EXECUTE FUNCTION r041.policy_rule_insert();
CREATE FUNCTION r041.seal_policy(org text,ch text,ver text) RETURNS text
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE required text[]; actual text[]; rules jsonb; seal text;
BEGIN
    SELECT p.required_kinds INTO STRICT required FROM r041.policy p
        WHERE (p.organization,p.channel,p.version)=(org,ch,ver) FOR UPDATE;
    SELECT array_agg(p.kind),jsonb_agg(jsonb_build_array(p.kind,p.required_version,p.dependent_kinds)
                         ORDER BY p.kind COLLATE "C")
        INTO actual,rules FROM r041.policy_requirement p WHERE (p.organization,p.channel,p.policy_version)=(org,ch,ver);
    IF actual IS NULL OR NOT (required <@ actual AND actual <@ required) THEN
        RAISE EXCEPTION 'mandatory rules must cover the policy exactly' USING ERRCODE='23514';
    END IF;
    seal:=r041.digest(jsonb_build_array(org,ch,ver,rules));
    INSERT INTO r041.policy_seal VALUES (org,ch,ver,seal) ON CONFLICT DO NOTHING;
    RETURN seal;
END $$;
CREATE FUNCTION r041.policy_head_guard() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF TG_OP='DELETE' THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('release',OLD.organization,OLD.channel)::text,0));
        RETURN OLD;
    END IF;
    IF TG_OP='UPDATE' AND (OLD.organization,OLD.channel) IS DISTINCT FROM (NEW.organization,NEW.channel) THEN
        RAISE EXCEPTION 'policy scope cannot move' USING ERRCODE='23514';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('release',NEW.organization,NEW.channel)::text,0));
    IF NOT EXISTS (SELECT 1 FROM r041.policy_seal s WHERE (s.organization,s.channel,s.version)=
        (NEW.organization,NEW.channel,NEW.version)) THEN
        RAISE EXCEPTION 'policy must be sealed before activation' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER policy_head_guard BEFORE INSERT OR UPDATE OR DELETE ON r041.policy_head
FOR EACH ROW EXECUTE FUNCTION r041.policy_head_guard();
CREATE TABLE r041.publication_component (
    organization text REFERENCES r041.organization, id text, kind text NOT NULL, version text NOT NULL,
    evidence text NOT NULL, dependencies text[] NOT NULL CHECK (array_position(dependencies,NULL) IS NULL),
    canonical_digest text CHECK(canonical_digest ~ '^[0-9a-f]{64}$'),
    PRIMARY KEY (organization,id),
    FOREIGN KEY (organization,evidence) REFERENCES r041.evidence(organization,id)
);
CREATE TRIGGER component_immutable BEFORE UPDATE OR DELETE ON r041.publication_component
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.release (
    organization text, channel text, version text,
    policy_version text NOT NULL, components text[] NOT NULL, digest text NOT NULL,
    FOREIGN KEY (organization,channel,policy_version) REFERENCES r041.policy,
    PRIMARY KEY (organization,channel,version),
    CHECK (cardinality(components)>0 AND array_position(components,NULL) IS NULL)
);
CREATE TRIGGER release_immutable BEFORE UPDATE OR DELETE ON r041.release
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.release_review (
    organization text, channel text, version text, digest text NOT NULL, reviewer name NOT NULL,
    PRIMARY KEY (organization,channel,version),
    FOREIGN KEY (organization,channel,version) REFERENCES r041.release
);
CREATE TABLE r041.release_revoked (
    organization text, channel text, version text, reviewer name NOT NULL,
    PRIMARY KEY (organization,channel,version),
    FOREIGN KEY (organization,channel,version) REFERENCES r041.release
);
CREATE TRIGGER release_review_immutable BEFORE UPDATE OR DELETE ON r041.release_review
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.release_head (
    organization text, channel text, version text NOT NULL,
    PRIMARY KEY (organization,channel),
    FOREIGN KEY (organization,channel,version) REFERENCES r041.release
);
CREATE TABLE r041.release_event (
    organization text, channel text, command text, previous text, version text NOT NULL, actor name NOT NULL,
    PRIMARY KEY (organization,channel,command),
    FOREIGN KEY (organization,channel,version) REFERENCES r041.release
);
CREATE TRIGGER release_event_immutable BEFORE UPDATE OR DELETE ON r041.release_event
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE FUNCTION r041.manifest_digest(org text, ch text, policy_ver text, items text[]) RETURNS text
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,pg_temp AS $$
DECLARE required text[]; actual text[]; manifest jsonb; valid_count bigint; policy_digest text;
BEGIN
    SELECT p.required_kinds,s.digest INTO required,policy_digest FROM r041.policy p
       JOIN r041.policy_head h USING (organization,channel,version)
       JOIN r041.policy_seal s USING (organization,channel,version)
       WHERE p.organization=org AND p.channel=ch AND p.version=policy_ver FOR SHARE OF h;
    IF required IS NULL THEN RAISE EXCEPTION 'missing or superseded policy'; END IF;
    SELECT array_agg(DISTINCT c.kind),count(*),
           jsonb_agg(jsonb_build_array(c.id,c.kind,c.version,c.evidence,e.digest,c.dependencies) ||
                     CASE WHEN c.canonical_digest IS NULL THEN '[]'::jsonb
                          ELSE jsonb_build_array(c.canonical_digest) END ORDER BY c.id COLLATE "C")
        INTO actual,valid_count,manifest FROM r041.publication_component c
        JOIN r041.evidence e ON (c.organization,c.evidence)=(e.organization,e.id)
        WHERE c.organization=org AND c.id=ANY(items);
    IF actual IS NULL OR NOT required <@ actual OR valid_count<>cardinality(items)
       OR EXISTS (SELECT 1 FROM r041.publication_component c WHERE c.organization=org AND c.id=ANY(items)
                  AND NOT c.dependencies <@ items) THEN
        RAISE EXCEPTION 'incomplete or non-closed manifest' USING ERRCODE='23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM unnest(required) kind(id) WHERE NOT EXISTS (
            SELECT 1 FROM r041.policy_requirement p JOIN r041.publication_component c
                ON (c.organization,c.kind,c.version)=(p.organization,p.kind,p.required_version)
            WHERE (p.organization,p.channel,p.policy_version,p.kind)=(org,ch,policy_ver,kind.id)
            AND c.id=ANY(items) AND p.dependent_kinds <@ ARRAY(
                SELECT dep.kind FROM r041.publication_component dep
                WHERE dep.organization=org AND dep.id=ANY(c.dependencies)))) THEN
        RAISE EXCEPTION 'manifest version or dependency policy mismatch' USING ERRCODE='23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM r041.publication_component c WHERE c.organization=org AND c.id=ANY(items)
          AND NOT EXISTS (SELECT 1 FROM r041.policy_requirement p WHERE
             (p.organization,p.channel,p.policy_version,p.kind,p.required_version)
                     =(org,ch,policy_ver,c.kind,c.version)
             AND p.dependent_kinds <@ ARRAY(SELECT d.kind FROM r041.publication_component d
                       WHERE d.organization=org AND d.id=ANY(c.dependencies)))) THEN
        RAISE EXCEPTION 'manifest contains an unapproved version or dependency' USING ERRCODE='23514';
    END IF;
    RETURN r041.digest(jsonb_build_array(org,ch,policy_ver,policy_digest,manifest));
END $$;
CREATE FUNCTION r041.release_lock(org text,ch text) RETURNS void
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog,pg_temp AS $$
    SELECT pg_advisory_xact_lock(hashtextextended(jsonb_build_array('release',org,ch)::text,0))
$$;
CREATE FUNCTION a041.prepare_release(org text,ch text,ver text,items text[]) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE pv text; actual text; fresh_items text[];
BEGIN
    PERFORM r041.authorize(org,'edit');
    PERFORM r041.release_lock(org,ch);
    SELECT version INTO pv FROM r041.policy_head WHERE organization=org AND channel=ch;
    actual:=r041.manifest_digest(org,ch,pv,items);
    SELECT array_agg(x ORDER BY x COLLATE "C") INTO fresh_items FROM unnest(items) AS t(x);
    INSERT INTO r041.release VALUES (org,ch,ver,pv,fresh_items,actual) ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r041.release r WHERE (r.organization,r.channel,r.version,r.digest)=(org,ch,ver,actual))
       THEN RAISE EXCEPTION 'release replay conflict'; END IF;
    RETURN actual;
END $$;
CREATE FUNCTION a041.review_release(org text,ch text,ver text,expected text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE snapshot r041.release;
BEGIN
    PERFORM r041.authorize(org,'review');
    PERFORM r041.release_lock(org,ch);
    SELECT * INTO STRICT snapshot FROM r041.release WHERE (organization,channel,version)=(org,ch,ver);
    IF expected IS DISTINCT FROM snapshot.digest OR expected IS DISTINCT FROM
        r041.manifest_digest(org,ch,snapshot.policy_version,snapshot.components)
        OR EXISTS (SELECT 1 FROM r041.release_revoked v WHERE (v.organization,v.channel,v.version)=(org,ch,ver))
        THEN RAISE EXCEPTION 'release digest moved or revoked'; END IF;
    INSERT INTO r041.release_review VALUES (org,ch,ver,expected,session_user) ON CONFLICT DO NOTHING;
END $$;
CREATE FUNCTION a041.activate(org text,ch text,ver text,cmd text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE previous text; seen text; snapshot r041.release;
BEGIN
    PERFORM r041.authorize(org,'publish');
    PERFORM r041.release_lock(org,ch);
    SELECT * INTO STRICT snapshot FROM r041.release WHERE (organization,channel,version)=(org,ch,ver);
    IF NOT EXISTS (SELECT 1 FROM r041.release_review v
            WHERE (v.organization,v.channel,v.version,v.digest)=(org,ch,ver,snapshot.digest))
       OR EXISTS (SELECT 1 FROM r041.release_revoked v WHERE (v.organization,v.channel,v.version)=(org,ch,ver))
       OR snapshot.digest IS DISTINCT FROM r041.manifest_digest(org,ch,snapshot.policy_version,snapshot.components)
       THEN RAISE EXCEPTION 'release review missing, obsolete or revoked'; END IF;
    SELECT version INTO seen FROM r041.release_event e WHERE (e.organization,e.channel,e.command)=(org,ch,cmd);
    IF FOUND THEN
        IF seen IS DISTINCT FROM ver THEN RAISE EXCEPTION 'activation replay conflict'; END IF;
        RETURN seen;
    END IF;
    SELECT version INTO previous FROM r041.release_head WHERE organization=org AND channel=ch;
    INSERT INTO r041.release_head VALUES (org,ch,ver)
        ON CONFLICT (organization,channel) DO UPDATE SET version=excluded.version;
    INSERT INTO r041.release_event VALUES (org,ch,cmd,previous,ver,session_user);
    RETURN ver;
END $$;
CREATE FUNCTION a041.revoke_release(org text,ch text,ver text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'review');
    PERFORM r041.release_lock(org,ch);
    INSERT INTO r041.release_revoked VALUES (org,ch,ver,session_user) ON CONFLICT DO NOTHING;
    DELETE FROM r041.release_head h WHERE (h.organization,h.channel,h.version)=(org,ch,ver);
END $$;
CREATE FUNCTION a041.emit_release(org text,ch text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE live text;
BEGIN
    PERFORM r041.authorize(org,'read');
    PERFORM pg_advisory_xact_lock_shared(hashtextextended(jsonb_build_array('release',org,ch)::text,0));
    SELECT h.version INTO live FROM r041.release_head h JOIN r041.release r USING (organization,channel,version)
        JOIN r041.policy_head p ON (p.organization,p.channel,p.version)=(r.organization,r.channel,r.policy_version)
        WHERE (h.organization,h.channel)=(org,ch);
    IF ch='academic' AND live IS NOT NULL THEN PERFORM r043.authorize_sides(org,live,session_user); END IF;
    RETURN live;
END $$;
