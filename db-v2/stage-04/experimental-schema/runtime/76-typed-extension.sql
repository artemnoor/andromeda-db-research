CREATE TABLE r042.extension_definition (
    organization text REFERENCES r041.organization NOT NULL,
    property text NOT NULL CHECK(property ~ '^local[.][a-z][a-z0-9_]*$'),
    context_version text NOT NULL, owner name NOT NULL,
    applies_kind text NOT NULL CHECK(applies_kind IN ('program','plan','pool','tuition','rule')),
    value_kind text NOT NULL CHECK(value_kind IN ('text','numeric','boolean','relation')),
    relation_kind text CHECK(relation_kind IN ('program','plan','pool','tuition','rule')),
    unit text CHECK(unit IN ('hours','credits','rubles')),
    single_value boolean NOT NULL,
    PRIMARY KEY (organization,property,context_version),
    UNIQUE (organization,property,context_version,applies_kind,value_kind,single_value),
    CHECK ((value_kind='numeric')=(unit IS NOT NULL)),
    CHECK ((value_kind='relation')=(relation_kind IS NOT NULL))
);
CREATE TABLE r042.extension_retired (
    organization text, property text, context_version text,
    PRIMARY KEY (organization,property,context_version),
    FOREIGN KEY (organization,property,context_version) REFERENCES r042.extension_definition
);
CREATE TABLE r042.extension_value (
    organization text, publication text, property text, context_version text, effective daterange,
    applies_kind text NOT NULL, value_kind text NOT NULL, single_value boolean NOT NULL,
    unit text, words text, amount numeric, flag boolean, related_component text, value_key text NOT NULL,
    PRIMARY KEY (organization,publication,property,context_version,effective,value_key),
    FOREIGN KEY (organization,publication) REFERENCES r042.publication,
    FOREIGN KEY (organization,related_component) REFERENCES r042.publication,
    FOREIGN KEY (organization,property,context_version,applies_kind,value_kind,single_value)
        REFERENCES r042.extension_definition (organization,property,context_version,applies_kind,value_kind,single_value),
    CHECK(NOT isempty(effective) AND NOT lower_inf(effective)),
    CHECK(num_nonnulls(words,amount,flag,related_component)=1),
    CHECK (CASE value_kind WHEN 'text' THEN words IS NOT NULL WHEN 'numeric' THEN amount IS NOT NULL
       WHEN 'boolean' THEN flag IS NOT NULL WHEN 'relation' THEN related_component IS NOT NULL END),
    EXCLUDE USING gist (organization public.gist_text_ops WITH =, publication public.gist_text_ops WITH =,
        property public.gist_text_ops WITH =, context_version public.gist_text_ops WITH =, effective WITH &&)
        WHERE (single_value),
    EXCLUDE USING gist (organization public.gist_text_ops WITH =, publication public.gist_text_ops WITH =,
        property public.gist_text_ops WITH =, context_version public.gist_text_ops WITH =,
        value_key public.gist_text_ops WITH =, effective WITH &&)
);
DO $$
DECLARE relation_name text;
BEGIN
    FOREACH relation_name IN ARRAY ARRAY['extension_definition','extension_retired','extension_value'] LOOP
        EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON r042.%I
                        FOR EACH ROW EXECUTE FUNCTION r041.immutable()',relation_name);
    END LOOP;
END $$;

CREATE FUNCTION a041.put_typed_extension(org text, requested_component text, prop text, ctx text, valid_for daterange,
        quantity numeric, scale text, words text, flag boolean, related text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE d r042.extension_definition; entity_kind text; target_kind text;
BEGIN
    PERFORM r041.authorize(org,'edit');
    SELECT * INTO STRICT d FROM r042.extension_definition x
        WHERE (x.organization,x.property,x.context_version)=(org,prop,ctx)
        FOR SHARE;
    IF d.owner<>session_user THEN RAISE insufficient_privilege; END IF;
    IF EXISTS (SELECT 1 FROM r042.extension_retired x WHERE (x.organization,x.property,x.context_version)=(org,prop,ctx)) THEN
        RAISE EXCEPTION 'retired extension context' USING ERRCODE='23514';
    END IF;
    SELECT r.kind INTO STRICT entity_kind FROM r042.publication p JOIN r042.revision r
        ON (p.organization,p.revision)=(r.organization,r.id) WHERE (p.organization,p.component)=(org,requested_component);
    IF related IS NOT NULL THEN
        SELECT r.kind INTO STRICT target_kind FROM r042.publication p JOIN r042.revision r
            ON (p.organization,p.revision)=(r.organization,r.id) WHERE (p.organization,p.component)=(org,related);
    END IF;
    IF (entity_kind,scale,target_kind) IS DISTINCT FROM (d.applies_kind,d.unit,d.relation_kind) THEN
        RAISE EXCEPTION 'extension scope, unit or target mismatch' USING ERRCODE='23514';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        jsonb_build_array('typed-extension',org,requested_component,prop,ctx)::text,0));
    INSERT INTO r042.extension_value VALUES(org,requested_component,prop,ctx,valid_for,entity_kind,d.value_kind,
        d.single_value,scale,words,quantity,flag,related,
        r041.digest(jsonb_build_array(words,trim_scale(quantity),flag,related)));
END $$;
CREATE FUNCTION r042.lock_extension_retirement() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM 1 FROM r042.extension_definition d WHERE (d.organization,d.property,d.context_version)=
        (NEW.organization,NEW.property,NEW.context_version) FOR UPDATE;
    RETURN NEW;
END $$;
CREATE TRIGGER retirement_serialized BEFORE INSERT ON r042.extension_retired
FOR EACH ROW EXECUTE FUNCTION r042.lock_extension_retirement();
