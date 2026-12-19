-- Only the historical synthetic Campus fixture. No blanket domain exemption.
SET ROLE andromeda_db2_owner;
INSERT INTO ext.structural_field(kind,field_key) VALUES
  ('ext_venue','site'), ('ext_venue','room'),
  ('ext_event','title'), ('ext_event','club'), ('ext_event','organizer'),
  ('ext_event','speaker'), ('ext_event','start'), ('ext_event','end');
RESET ROLE;
