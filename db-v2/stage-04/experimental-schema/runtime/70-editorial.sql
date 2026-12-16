CREATE TABLE r041.proposal (
    organization text, id text, subject text NOT NULL, predicate text NOT NULL, version text NOT NULL,
    proposer name NOT NULL, digest text NOT NULL, previous text,
    PRIMARY KEY (organization,id),
    FOREIGN KEY (organization,subject,predicate,version) REFERENCES r041.fact_version
);
CREATE TABLE r041.proposal_decision (
    organization text, proposal text, reviewer name NOT NULL,
    decision text NOT NULL CHECK(decision IN ('approve','reject')),
    decided_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (organization,proposal),
    FOREIGN KEY (organization,proposal) REFERENCES r041.proposal
);
CREATE TABLE r041.proposal_application (
    organization text, proposal text, editor name NOT NULL,
    PRIMARY KEY (organization,proposal),
    FOREIGN KEY (organization,proposal) REFERENCES r041.proposal_decision
);
CREATE TRIGGER proposal_append_only BEFORE UPDATE OR DELETE ON r041.proposal
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TRIGGER proposal_decision_append_only BEFORE UPDATE OR DELETE ON r041.proposal_decision
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TRIGGER proposal_application_append_only BEFORE UPDATE OR DELETE ON r041.proposal_application
FOR EACH ROW EXECUTE FUNCTION r041.immutable();

CREATE FUNCTION a041.propose_fact(org text,pid text,subj text,pred text,ver text,
                                  expected text,prior text DEFAULT NULL) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actual text;
BEGIN
    PERFORM r041.authorize(org,'edit');
    SELECT r041.digest(f.value) INTO STRICT actual FROM r041.fact_version f
        WHERE (f.organization,f.subject,f.predicate,f.version)=(org,subj,pred,ver);
    IF actual IS DISTINCT FROM expected THEN RAISE EXCEPTION 'proposal digest mismatch' USING ERRCODE='23514'; END IF;
    INSERT INTO r041.proposal VALUES (org,pid,subj,pred,ver,session_user,actual,prior) ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r041.proposal p WHERE
        (p.organization,p.id,p.subject,p.predicate,p.version,p.digest,p.proposer,p.previous) IS NOT DISTINCT FROM
        (org,pid,subj,pred,ver,actual,session_user,prior)) THEN
        RAISE EXCEPTION 'proposal replay conflict' USING ERRCODE='23514';
    END IF;
    RETURN actual;
END $$;

CREATE FUNCTION a041.decide_proposal(org text,pid text,choice text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE owner name;
BEGIN
    PERFORM r041.authorize(org,'review');
    SELECT proposer INTO STRICT owner FROM r041.proposal p WHERE (p.organization,p.id)=(org,pid);
    IF owner=session_user THEN RAISE insufficient_privilege USING MESSAGE='separate reviewer required'; END IF;
    INSERT INTO r041.proposal_decision(organization,proposal,reviewer,decision)
        VALUES (org,pid,session_user,choice) ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r041.proposal_decision d WHERE (d.organization,d.proposal,d.reviewer,d.decision)
                   =(org,pid,session_user,choice)) THEN
        RAISE EXCEPTION 'decision replay conflict' USING ERRCODE='23514';
    END IF;
    RETURN choice;
END $$;

CREATE FUNCTION a041.apply_proposal(org text,pid text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p r041.proposal; checksum text;
BEGIN
    PERFORM r041.authorize(org,'edit');
    SELECT v.* INTO STRICT p FROM r041.proposal v JOIN r041.proposal_decision d
       ON (d.organization,d.proposal)=(v.organization,v.id)
       WHERE (v.organization,v.id,d.decision)=(org,pid,'approve');
    checksum:=a041.accept_fact(org,p.subject,p.predicate,p.version,p.digest,p.previous);
    INSERT INTO r041.proposal_application VALUES (org,pid,session_user) ON CONFLICT DO NOTHING;
    RETURN checksum;
END $$;
