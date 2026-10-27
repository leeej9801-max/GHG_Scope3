"""Adapted from C:\\dev\\LCA\\LCA_LCI-DB-matching-system\\Backend\\app\\embedder.py, commit aa77e7a."""
import math
import os
import time

import httpx

DIM = 1024
DEFAULT_HOST = "http://127.0.0.1:11434"
BATCH = 32
RETRY_DELAYS = (1, 3)
RETRYABLE = (httpx.ConnectError, httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError)


def _unit(vector):
    if len(vector) != DIM:
        raise ValueError(f"임베딩 차원은 {DIM}이어야 합니다: {len(vector)}")
    length = math.sqrt(sum(value * value for value in vector))
    if not length:
        raise ValueError("0 벡터는 사용할 수 없습니다")
    return [value / length for value in vector]


class OllamaEmbedder:
    def __init__(self, model="bge-m3", host=None, transport=None):
        host = host or os.environ.get("OLLAMA_HOST") or DEFAULT_HOST
        if "://" not in host:
            host = "http://" + host
        self.model = model
        self.model_name = f"ollama:{model}"
        self.client = httpx.Client(base_url=host, timeout=120, transport=transport)

    def embed(self, texts):
        output = []
        for offset in range(0, len(texts), BATCH):
            batch = texts[offset:offset + BATCH]
            response = self._post_embed(batch)
            response.raise_for_status()
            vectors = response.json().get("embeddings", [])
            if len(vectors) != len(batch):
                raise ValueError(f"임베딩 응답 수가 다릅니다: {len(batch)}개 요청, {len(vectors)}개 응답")
            output.extend(_unit(vector) for vector in vectors)
        return output

    def _post_embed(self, batch):
        for delay in (*RETRY_DELAYS, None):
            try:
                return self.client.post("/api/embed", json={"model": self.model, "input": batch})
            except RETRYABLE:
                if delay is None:
                    raise
                time.sleep(delay)


class FakeEmbedder:
    """Deterministic test embedder. Similarity is supplied by a stable text hash."""
    model_name = "fake:sha256-v1"

    def embed(self, texts):
        import hashlib

        result = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vector = [0.0] * DIM
            for index, byte in enumerate(digest):
                vector[index] = (byte + 1) / 256
            result.append(_unit(vector))
        return result
