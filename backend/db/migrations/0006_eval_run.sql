BEGIN;
CREATE TABLE eval_run (
    id serial PRIMARY KEY,
    created_at timestamptz DEFAULT now(),
    label text,
    seeds integer[],
    b1_seeds integer[],
    basis text NOT NULL,
    report jsonb NOT NULL
);
CREATE INDEX eval_run_created_at ON eval_run(created_at DESC, id DESC);
COMMIT;
