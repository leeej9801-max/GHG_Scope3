BEGIN;
CREATE TABLE supplier_transport (
    report_year integer NOT NULL,
    supplier_id text NOT NULL CHECK (btrim(supplier_id) <> ''),
    transport_party text NOT NULL DEFAULT '' CHECK (transport_party IN ('','own','third')),
    cost_payer text NOT NULL DEFAULT '' CHECK (cost_payer IN ('','self')),
    PRIMARY KEY (report_year,supplier_id)
);
ALTER TABLE purchase_line ADD COLUMN classification jsonb;
ALTER TABLE line_review DROP CONSTRAINT line_review_status_check;
ALTER TABLE line_review ADD CONSTRAINT line_review_status_check
    CHECK (status IN ('needs_form','needs_naics','needs_review','reviewed','excluded_error','excluded_category'));
COMMIT;
