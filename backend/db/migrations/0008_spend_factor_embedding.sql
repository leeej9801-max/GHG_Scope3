CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE spend_factor_embedding (
    spend_factor_id bigint NOT NULL REFERENCES spend_factor(id) ON DELETE CASCADE,
    model_name text NOT NULL,
    text_hash text NOT NULL,
    embedding vector(1024) NOT NULL,
    PRIMARY KEY (spend_factor_id, model_name)
);
