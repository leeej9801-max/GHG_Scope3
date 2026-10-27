BEGIN;
ALTER TABLE factor ADD COLUMN reference_year integer;
ALTER TABLE factor ADD COLUMN geography text;
ALTER TABLE factor ADD COLUMN tech_description text;
COMMIT;
