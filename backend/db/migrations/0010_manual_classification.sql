BEGIN;
CREATE TABLE manual_classification (
    purchase_line_id bigint PRIMARY KEY REFERENCES purchase_line(id) ON DELETE CASCADE,
    category text NOT NULL CHECK (category IN ('cat1','cat2','cat3','cat4','cat5','cat6','cat7','scope12','undecided')),
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    modified_by text NOT NULL CHECK (btrim(modified_by) <> ''),
    modified_at timestamptz NOT NULL DEFAULT now()
);
COMMIT;
