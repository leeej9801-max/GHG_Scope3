CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE factor_embedding (
    factor_id bigint NOT NULL REFERENCES factor(id) ON DELETE CASCADE,
    model_name text NOT NULL,
    text_hash text NOT NULL,
    embedding vector(1024) NOT NULL,
    PRIMARY KEY (factor_id, model_name)
);
