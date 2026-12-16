CREATE TABLE r042.test_version (
    organization text REFERENCES r041.organization NOT NULL, id text NOT NULL, question_count int NOT NULL CHECK(question_count>0),
    PRIMARY KEY(organization,id)
);
CREATE TABLE r042.test_option (
    organization text, test_version text, question int CHECK(question>0), choice text, weight int NOT NULL,
    PRIMARY KEY(organization,test_version,question,choice),
    FOREIGN KEY(organization,test_version) REFERENCES r042.test_version
);
CREATE TABLE r042.sealed_test_version (
    organization text, test_version text,
    PRIMARY KEY (organization,test_version),
    FOREIGN KEY (organization,test_version) REFERENCES r042.test_version
);
CREATE FUNCTION r042.test_version_boundary() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
DECLARE expected int; discovered int;
BEGIN
    SELECT question_count INTO STRICT expected FROM r042.test_version v
        WHERE (v.organization,v.id)=(NEW.organization,NEW.test_version) FOR UPDATE;
    IF TG_TABLE_NAME='test_option' THEN
        IF NEW.question>expected OR EXISTS (SELECT 1 FROM r042.sealed_test_version v
            WHERE (v.organization,v.test_version)=(NEW.organization,NEW.test_version)) THEN
            RAISE EXCEPTION 'option outside open test version' USING ERRCODE='23514';
        END IF;
    ELSE
        SELECT count(DISTINCT question) INTO discovered FROM r042.test_option v
            WHERE (v.organization,v.test_version)=(NEW.organization,NEW.test_version);
        IF discovered<>expected THEN RAISE EXCEPTION 'incomplete question roster' USING ERRCODE='23514'; END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER option_within_open_version BEFORE INSERT ON r042.test_option
FOR EACH ROW EXECUTE FUNCTION r042.test_version_boundary();
CREATE TRIGGER test_version_complete BEFORE INSERT ON r042.sealed_test_version
FOR EACH ROW EXECUTE FUNCTION r042.test_version_boundary();

CREATE TABLE r042.algorithm_version (
    organization text REFERENCES r041.organization NOT NULL, id text NOT NULL, threshold int NOT NULL,
    PRIMARY KEY(organization,id)
);
CREATE TABLE r042.classification (
    organization text, algorithm text, channel text, release text, classification text,
    component text NOT NULL,
    PRIMARY KEY(organization,algorithm,channel,release,classification),
    FOREIGN KEY(organization,algorithm) REFERENCES r042.algorithm_version,
    FOREIGN KEY(organization,channel,release) REFERENCES r041.release,
    FOREIGN KEY(organization,component) REFERENCES r042.publication
);
CREATE TABLE r042.guidance_attempt (
    organization text, id text, actor name NOT NULL, test_version text NOT NULL, algorithm text NOT NULL,
    channel text NOT NULL CHECK(channel='academic'), release text NOT NULL, classification text NOT NULL,
    answers_digest text NOT NULL, score int NOT NULL, revoked boolean NOT NULL DEFAULT false,
    PRIMARY KEY(organization,id),
    FOREIGN KEY(organization,test_version) REFERENCES r042.test_version,
    FOREIGN KEY(organization,algorithm,channel,release,classification) REFERENCES r042.classification
);
DO $$
DECLARE relation text;
BEGIN
    FOREACH relation IN ARRAY ARRAY['test_version','test_option','sealed_test_version','algorithm_version','classification'] LOOP
        EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON r042.%I
                        FOR EACH ROW EXECUTE FUNCTION r041.immutable()',relation);
    END LOOP;
END $$;
CREATE FUNCTION r042.classification_scope() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM r041.release r WHERE (r.organization,r.channel,r.version)=
        (NEW.organization,NEW.channel,NEW.release) AND NEW.component=ANY(r.components)) THEN
        RAISE EXCEPTION 'recommendation must belong to pinned release' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER classification_scope BEFORE INSERT ON r042.classification FOR EACH ROW EXECUTE FUNCTION r042.classification_scope();

CREATE FUNCTION a041.take_guidance(org text, attempt text, test text, method text, ver text,
                                   answers text[], expected text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actual text; points int; matched int; needed int; chosen text;
BEGIN
    PERFORM r041.authorize(org,'read');
    IF r042.snapshot(org,ver,0,1,'')->>'status'<>'ok' THEN RAISE EXCEPTION 'release unavailable'; END IF;
    actual:=r041.digest(to_jsonb(answers));
    IF actual IS NULL OR actual IS DISTINCT FROM expected THEN
        RAISE EXCEPTION 'answer digest mismatch' USING ERRCODE='23514';
    END IF;
    SELECT question_count INTO STRICT needed FROM r042.test_version v JOIN r042.sealed_test_version s
        ON (v.organization,v.id)=(s.organization,s.test_version) WHERE (v.organization,v.id)=(org,test);
    SELECT count(*),sum(z.weight) INTO matched,points FROM unnest(answers) WITH ORDINALITY AS x(choice,pos)
        JOIN r042.test_option z ON (z.organization,z.test_version,z.question,z.choice)=(org,test,x.pos,x.choice);
    IF needed<>matched OR needed<>cardinality(answers) THEN RAISE EXCEPTION 'incomplete question answers' USING ERRCODE='23514'; END IF;
    SELECT CASE WHEN points>=v.threshold THEN 'technical' ELSE 'general' END INTO STRICT chosen
        FROM r042.algorithm_version v WHERE (v.organization,v.id)=(org,method);
    INSERT INTO r042.guidance_attempt(organization,id,actor,test_version,algorithm,channel,release,classification,answers_digest,score)
        VALUES(org,attempt,session_user,test,method,'academic',ver,chosen,actual,points) ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r042.guidance_attempt x WHERE
        (x.organization,x.id,x.actor,x.test_version,x.algorithm,x.release,x.answers_digest)
        =(org,attempt,session_user,test,method,ver,actual) AND NOT x.revoked) THEN
        RAISE EXCEPTION 'attempt replay conflict' USING ERRCODE='23514';
    END IF;
    RETURN jsonb_build_object('classification',chosen,'version',ver,'score',points);
END $$;

CREATE FUNCTION a041.read_guidance(org text, attempt text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'read');
    RETURN (SELECT jsonb_build_object('classification',g.classification,'version',g.release,'test',g.test_version,
              'algorithm',g.algorithm,'score',g.score,'recommendation',v.component)
        FROM r042.guidance_attempt g JOIN r042.classification v
          USING(organization,algorithm,channel,release,classification)
        WHERE (g.organization,g.id,g.actor)=(org,attempt,session_user) AND NOT g.revoked);
END $$;
CREATE FUNCTION a041.remove_guidance(org text, attempt text, erase boolean) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'read');
    IF erase IS TRUE THEN
        DELETE FROM r042.guidance_attempt g WHERE (g.organization,g.id,g.actor)=(org,attempt,session_user);
    ELSE
        UPDATE r042.guidance_attempt g SET revoked=true WHERE (g.organization,g.id,g.actor)=(org,attempt,session_user);
    END IF;
    RETURN FOUND;
END $$;
