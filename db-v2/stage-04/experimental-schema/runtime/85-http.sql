CREATE ROLE s042_http NOLOGIN;
CREATE TABLE r042.http_identity (
    token_digest text PRIMARY KEY CHECK(token_digest ~ '^[0-9a-f]{64}$'),
    principal name NOT NULL, expires_at timestamptz NOT NULL
);
CREATE FUNCTION a041.web_emit(token_hash text, org text, ver text)
RETURNS name LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE caller name;
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' OR org IS NULL THEN
        RAISE EXCEPTION 'invalid delivery context' USING ERRCODE='22023';
    END IF;
    SELECT i.principal INTO caller FROM r042.http_identity i
        WHERE i.token_digest=token_hash AND i.expires_at>clock_timestamp() FOR SHARE;
    IF caller IS NULL THEN RAISE insufficient_privilege; END IF;
    PERFORM pg_advisory_xact_lock_shared(hashtextextended('a041-access:' || org,0));
    IF NOT EXISTS (SELECT 1 FROM r041.access a WHERE (a.actor,a.organization,a.capability)=(caller,org,'read')
        AND a.validity @> clock_timestamp()) OR NOT EXISTS (
          SELECT 1 FROM r042.http_identity i WHERE i.token_digest=token_hash AND i.expires_at>clock_timestamp()) THEN
        RAISE insufficient_privilege;
    END IF;
    PERFORM r043.authorize_sides(org,ver,caller);
    RETURN caller;
END $$;

CREATE FUNCTION a041.web_read(token_hash text, org text, ver text, start_at int, limit_rows int, search text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE caller name;
BEGIN
    IF ver IS NULL OR start_at IS NULL OR start_at<0 OR limit_rows IS NULL
      OR limit_rows NOT BETWEEN 1 AND 100 OR search IS NULL THEN
        RAISE EXCEPTION 'invalid delivery context' USING ERRCODE='22023';
    END IF;
    caller:=a041.web_emit(token_hash,org,ver);
    RETURN r042.snapshot(org,ver,start_at,limit_rows,search,caller);
END $$;
