"""Build or refresh product-factor embeddings: python -m app.matching.indexer."""
import hashlib

import psycopg

from app.db.connection import conninfo
from app.matching.embedder import OllamaEmbedder


def search_text(name, category_minor):
    return " ".join(part.strip() for part in (name, category_minor) if part and part.strip())


def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def vector_literal(vector):
    if len(vector) != 1024:
        raise ValueError("pgvector 저장에는 1024차원 벡터가 필요합니다")
    return "[" + ",".join(format(value, ".9g") for value in vector) + "]"


def index(conn, embedder):
    rows = conn.execute(
        "SELECT f.id, f.name, f.category_minor, e.text_hash "
        "FROM factor f LEFT JOIN factor_embedding e ON e.factor_id = f.id AND e.model_name = %s "
        "WHERE f.scope = 'product' AND f.kgco2e IS NOT NULL "
        "AND f.source IN ('keiti_2021', 'kr_lci') ORDER BY f.id",
        (embedder.model_name,),
    ).fetchall()
    pending = [(factor_id, text_hash(search_text(name, minor)), search_text(name, minor))
               for factor_id, name, minor, stored_hash in rows
               if stored_hash != text_hash(search_text(name, minor))]
    for offset in range(0, len(pending), 32):
        batch = pending[offset:offset + 32]
        vectors = embedder.embed([entry[2] for entry in batch])
        if len(vectors) != len(batch):
            raise ValueError("임베더가 요청 수와 다른 벡터 수를 반환했습니다")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO factor_embedding (factor_id, model_name, text_hash, embedding) "
                "VALUES (%s, %s, %s, %s::vector) ON CONFLICT (factor_id, model_name) "
                "DO UPDATE SET text_hash = EXCLUDED.text_hash, embedding = EXCLUDED.embedding",
                [(entry[0], embedder.model_name, entry[1], vector_literal(vector))
                 for entry, vector in zip(batch, vectors)],
            )
    return len(pending)


def main():
    with psycopg.connect(conninfo()) as conn:
        print(f"임베딩 갱신 {index(conn, OllamaEmbedder())}건")


if __name__ == "__main__":
    main()
