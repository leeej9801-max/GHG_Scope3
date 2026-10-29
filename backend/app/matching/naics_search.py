"""업종(NAICS) 한글 검색: 제목이 영어뿐이라 다국어 임베딩으로 찾는다. python -m app.matching.naics_search 로 색인."""
import psycopg

from app.db.connection import conninfo
from app.matching.embedder import OllamaEmbedder
from app.matching.indexer import text_hash, vector_literal


def index_naics(conn, embedder):
    rows = conn.execute(
        "SELECT s.id, s.title, e.text_hash FROM spend_factor s "
        "LEFT JOIN spend_factor_embedding e ON e.spend_factor_id = s.id AND e.model_name = %s ORDER BY s.id",
        (embedder.model_name,)).fetchall()
    pending = [(sid, title) for sid, title, stored in rows if stored != text_hash(title)]
    for offset in range(0, len(pending), 32):
        batch = pending[offset:offset + 32]
        vectors = embedder.embed([title for _, title in batch])
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO spend_factor_embedding (spend_factor_id, model_name, text_hash, embedding) "
                "VALUES (%s, %s, %s, %s::vector) ON CONFLICT (spend_factor_id, model_name) "
                "DO UPDATE SET text_hash = EXCLUDED.text_hash, embedding = EXCLUDED.embedding",
                [(sid, embedder.model_name, text_hash(title), vector_literal(vec))
                 for (sid, title), vec in zip(batch, vectors)])
    return len(pending)


def search_naics(conn, embedder, query, limit=20):
    """영어·코드는 부분 일치를 먼저 쓰고, 결과가 없으면 임베딩 거리순으로 낸다."""
    exact = conn.execute(
        "SELECT naics_code, title FROM spend_factor WHERE title ILIKE %s OR naics_code LIKE %s ORDER BY title LIMIT %s",
        (f"%{query}%", f"{query}%", limit)).fetchall()
    if exact:
        return [{"naics_code": code, "title": title} for code, title in exact]
    vector = vector_literal(embedder.embed([query])[0])
    rows = conn.execute(
        "SELECT s.naics_code, s.title FROM spend_factor s JOIN spend_factor_embedding e ON e.spend_factor_id = s.id "
        "WHERE e.model_name = %s ORDER BY e.embedding <=> %s::vector LIMIT %s",
        (embedder.model_name, vector, limit)).fetchall()
    return [{"naics_code": code, "title": title} for code, title in rows]


def main():
    with psycopg.connect(conninfo()) as conn:
        print(f"업종 임베딩 갱신 {index_naics(conn, OllamaEmbedder())}건")


if __name__ == "__main__":
    main()
