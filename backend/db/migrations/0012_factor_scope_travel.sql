BEGIN;
ALTER TABLE factor DROP CONSTRAINT factor_scope_check;
ALTER TABLE factor ADD CONSTRAINT factor_scope_check CHECK (scope IN ('product','process','fuel_use','transport','waste','travel','hotel'));
COMMIT;
