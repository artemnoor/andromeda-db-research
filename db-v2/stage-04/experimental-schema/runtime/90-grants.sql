REVOKE ALL ON ALL FUNCTIONS IN SCHEMA r041,a041 FROM PUBLIC;
REVOKE ALL ON SCHEMA a041,r041 FROM PUBLIC;
REVOKE ALL ON SCHEMA r042 FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA r042 FROM PUBLIC;
GRANT USAGE ON SCHEMA r042 TO s041_owner;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA r042 TO s041_owner;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA r042 TO s041_owner;
GRANT USAGE ON SCHEMA a041 TO s041_import,s041_editor,s041_review,s041_publish,s041_reader,s041_project;
-- SECURITY DEFINER routines run as a non-login role distinct from cluster administration.
GRANT USAGE ON SCHEMA r041, a041, lab TO s041_owner;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA r041 TO s041_owner;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA r041 TO s041_owner;
DO $$
DECLARE entry record;
BEGIN
    FOR entry IN SELECT oid::regprocedure AS signature FROM pg_proc WHERE pronamespace='a041'::regnamespace
    LOOP
        EXECUTE format('ALTER FUNCTION %s OWNER TO s041_owner',entry.signature);
    END LOOP;
END $$;
GRANT EXECUTE ON FUNCTION a041.ingest_evidence(text,text,text,text,bytea,text),
    a041.import_fact(text,text,text,text,daterange,jsonb,text),
    a041.load_corpus(text,text,text,lab.admission_scope) TO s041_import;
GRANT EXECUTE ON FUNCTION a041.accept_fact(text,text,text,text,text,text),
    a041.replace_extension(text,text,text,text,text,text,date,numeric),
    a041.prepare_release(text,text,text,text[]),
    a041.propose_fact(text,text,text,text,text,text,text),a041.apply_proposal(text,text) TO s041_editor;
GRANT EXECUTE ON FUNCTION a041.confirm_corpus(text,text,text),a041.revoke_corpus(text,text),
    a041.review_release(text,text,text,text),a041.revoke_release(text,text,text),
    a041.decide_proposal(text,text,text) TO s041_review;
GRANT EXECUTE ON FUNCTION a041.activate(text,text,text,text) TO s041_publish;
GRANT EXECUTE ON FUNCTION a041.apply_projection(text,text,text),a041.rebuild_projection(text,text) TO s041_project;
GRANT EXECUTE ON FUNCTION a041.fact_at(text,text,text,date,timestamptz),a041.latest_fact(text,text,text,date),
    a041.calculate_seats(text,text,lab.admission_scope,text,text[],date,text),
    a041.emit_release(text,text), a041.deliver(text,text,text,text,text,int,int),
    a041.academic_plan(text,text,text,int),a041.joint_program(text,text,date),
    a041.saved_guidance(text,text) TO s041_reader;
GRANT USAGE ON TYPE lab.admission_scope TO s041_import,s041_reader;
-- Scope type resolution only. No relation or function privileges are granted to these groups.
GRANT USAGE ON SCHEMA lab TO s041_import,s041_reader;
GRANT EXECUTE ON FUNCTION a041.extract_typed(text,text,text,text,int,text,text) TO s041_import;
GRANT EXECUTE ON FUNCTION a041.inspect_typed(text,text),a041.review_typed(text,text,text,text) TO s041_review;
GRANT EXECUTE ON FUNCTION a041.accept_typed(text,text,text),a041.stage_typed(text,text,text[]) TO s041_editor;
GRANT EXECUTE ON FUNCTION a041.read_typed(text,text,int,int,text) TO s041_reader;
GRANT EXECUTE ON FUNCTION a041.attest_pool(text,text,int,text) TO s041_review;
GRANT EXECUTE ON FUNCTION a041.narrow_pool(text,text,text) TO s041_reader;
