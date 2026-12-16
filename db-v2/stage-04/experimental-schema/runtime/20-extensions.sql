CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;
CREATE TABLE r041.extension_definition (
    organization text REFERENCES r041.organization NOT NULL, property text NOT NULL,
    context_version text NOT NULL, PRIMARY KEY (organization,property,context_version)
);
CREATE TRIGGER extension_definition_immutable BEFORE UPDATE OR DELETE ON r041.extension_definition
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.extension_value (
    organization text NOT NULL, subject text NOT NULL, property text NOT NULL,
    context_version text NOT NULL, revision text NOT NULL, effective daterange NOT NULL,
    value numeric NOT NULL, predecessor text, actor name NOT NULL,
    PRIMARY KEY (organization,subject,property,context_version,revision),
    FOREIGN KEY (organization,subject) REFERENCES r041.subject,
    FOREIGN KEY (organization,property,context_version) REFERENCES r041.extension_definition,
    FOREIGN KEY (organization,subject,property,context_version,predecessor) REFERENCES r041.extension_value,
    CHECK (NOT isempty(effective) AND NOT lower_inf(effective)),
    EXCLUDE USING gist (organization public.gist_text_ops WITH =, subject public.gist_text_ops WITH =,
        property public.gist_text_ops WITH =, context_version public.gist_text_ops WITH =, effective WITH &&)
);
CREATE FUNCTION a041.replace_extension(org text, subj text, prop text, ctx text, rev text, prev text,
                                       start_on date, numeric_value numeric)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE existing r041.extension_value;
BEGIN
    PERFORM r041.authorize(org,'edit');
    PERFORM pg_advisory_xact_lock(hashtextextended(
        jsonb_build_array('extension',org,subj,prop,ctx)::text,0));
    SELECT * INTO existing FROM r041.extension_value v
        WHERE (v.organization,v.subject,v.property,v.context_version,v.revision)=(org,subj,prop,ctx,rev);
    IF FOUND THEN
        IF (existing.predecessor,lower(existing.effective),existing.value)
            IS DISTINCT FROM (prev,start_on,numeric_value) THEN
            RAISE EXCEPTION 'extension replay conflict' USING ERRCODE='23514';
        END IF;
        RETURN rev;
    END IF;
    IF prev IS NOT NULL THEN
        UPDATE r041.extension_value v SET effective=daterange(lower(v.effective),start_on)
            WHERE (v.organization,v.subject,v.property,v.context_version,v.revision)=(org,subj,prop,ctx,prev)
                AND upper_inf(v.effective) AND lower(v.effective) < start_on;
        IF NOT FOUND THEN RAISE EXCEPTION 'stale or invalid predecessor' USING ERRCODE='23514'; END IF;
    END IF;
    INSERT INTO r041.extension_value VALUES
        (org,subj,prop,ctx,rev,daterange(start_on,NULL),numeric_value,prev,session_user);
    RETURN rev;
END $$;
