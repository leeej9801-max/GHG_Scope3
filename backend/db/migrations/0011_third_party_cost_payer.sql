BEGIN;
ALTER TABLE supplier_transport DROP CONSTRAINT supplier_transport_cost_payer_check;
ALTER TABLE supplier_transport ADD CONSTRAINT supplier_transport_cost_payer_check
    CHECK (cost_payer IN ('','self','third'));
COMMIT;
