"""Adapted from C:\\dev\\LCA\\LCA_LCI-DB-matching-system, commit aa77e7a."""
import hashlib
import re
import sys
from pathlib import Path
import psycopg
from app.db.connection import conninfo

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"
CREATE_TABLE = "CREATE TABLE IF NOT EXISTS schema_migration (filename text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())"

def load_migrations(directory: Path) -> list[tuple[str, bytes]]:
    files = sorted(Path(directory).glob("*.sql"))
    numbers = []
    for file in files:
        match = re.match(r"(\d{4})_.+\.sql$", file.name)
        if not match:
            raise SystemExit(f"마이그레이션 파일 이름이 '0001_이름.sql' 형식이 아닙니다: {file.name}")
        numbers.append(int(match[1]))
    if numbers != list(range(1, len(numbers) + 1)):
        raise SystemExit(f"마이그레이션 번호가 1부터 빠짐없이 이어져야 합니다: {numbers}")
    result = []
    for file in files:
        data = file.read_bytes()
        if any(byte > 127 for line in data.split(b"\n") for byte in line):
            raise SystemExit(f"{file.name}: 마이그레이션 파일은 ASCII만 허용합니다")
        result.append((file.name, data))
    return result

def _applied(conn) -> dict[str, str]:
    if conn.execute("SELECT to_regclass('schema_migration')").fetchone()[0] is None:
        return {}
    return dict(conn.execute("SELECT filename, checksum FROM schema_migration").fetchall())

def migrate(dsn: str, directory: Path = MIGRATIONS) -> tuple[int, int]:
    files = load_migrations(directory)
    applied = skipped = 0
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(CREATE_TABLE)
        done = _applied(conn)
        for name, data in files:
            checksum = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
            if name in done:
                if done[name] != checksum:
                    raise SystemExit(f"이미 적용된 {name}이 바뀌었습니다. 새 번호로 추가하세요")
                skipped += 1
                continue
            try:
                conn.execute(data.decode("ascii"))
            except psycopg.Error as exc:
                raise SystemExit(f"{name} 적용 실패: {exc}") from exc
            conn.execute("INSERT INTO schema_migration (filename, checksum) VALUES (%s, %s)", (name, checksum))
            applied += 1
    return applied, skipped

def main(argv: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        n, skipped = migrate(conninfo())
        print(f"적용 {n}개, 건너뜀 {skipped}개")
    except psycopg.OperationalError as exc:
        raise SystemExit(f"DB에 접속하지 못했습니다: {exc}") from exc

if __name__ == "__main__":
    main(sys.argv[1:])
