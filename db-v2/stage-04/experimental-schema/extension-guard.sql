-- Local correction to the pinned prototype's experimental replacement path.
CREATE FUNCTION lab.check_extension_predecessor() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE predecessor proto.typed_extension_value;
BEGIN
    IF NEW.status='accepted' AND NEW.supersedes_ref IS NOT NULL THEN
        SELECT * INTO STRICT predecessor FROM proto.typed_extension_value
        WHERE id=NEW.supersedes_ref FOR SHARE;
        IF (predecessor.definition_id,predecessor.owner_component,predecessor.owner_row_ref)
            IS DISTINCT FROM (NEW.definition_id,NEW.owner_component,NEW.owner_row_ref)
           OR predecessor.status <> 'superseded'
           OR predecessor.valid_to IS DISTINCT FROM NEW.valid_from THEN
            RAISE EXCEPTION 'extension predecessor must be closed in the same scope';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER z_extension_predecessor BEFORE INSERT ON proto.typed_extension_value
    FOR EACH ROW EXECUTE FUNCTION lab.check_extension_predecessor();
