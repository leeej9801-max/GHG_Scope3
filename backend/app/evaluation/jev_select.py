"""Evaluation-only TypeSafe selector. Never imported by the application matcher."""
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

URL = "https://api.typesafe.ai/v1/systemone"


def request_body(state, candidates):
    if not 1 <= len(candidates) <= 255:
        raise ValueError("criteria는 1~255개여야 합니다")
    return {
        "model": "jev-latest", "state": state,
        "questions": {"m": {
            "type": "choice",
            "instructions": "구매 품목에 가장 적합한 제품 배출계수를 하나 선택하세요.",
            "criteria": {str(i): name for i, name in enumerate(candidates)},
        }},
    }


def request_hash(body):
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def select(body, *, client, api_key, cache_dir, sleep=time.sleep):
    """Store full request/response and metadata; identical requests reuse the file."""
    digest = request_hash(body)
    path = Path(cache_dir) / f"{digest}.json"
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["request"] != body or saved["request_hash"] != digest:
            raise ValueError("캐시 요청 해시 불일치")
        return saved
    for attempt in range(4):
        response = client.post(URL, headers={"Authorization": f"Bearer {api_key}"}, json=body)
        if response.status_code != 429 or attempt == 3:
            response.raise_for_status()
            break
        try:
            delay = float(response.headers.get("Retry-After", 2 ** attempt))
        except ValueError:
            delay = 2 ** attempt
        sleep(min(60, max(0, delay)))
    raw = response.json()
    answer = raw["answers"]["m"]
    choice = str(answer["choice"])
    if choice not in body["questions"]["m"]["criteria"]:
        raise ValueError("응답 choice가 후보에 없습니다")
    saved = {
        "request_hash": digest, "request": body, "response": raw,
        "model": raw.get("model", body["model"]),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "choice": choice, "confidence": answer["confidence"],
        "probabilities": answer["probabilities"],
        "input_tokens": raw["usage"]["input_tokens"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return saved
