"""Adapted from C:\\dev\\LCA\\LCA_LCI-DB-matching-system, commit aa77e7a."""
import os
from psycopg.conninfo import make_conninfo

def conninfo() -> str:
    password = os.environ.get("POSTGRES_PASSWORD")
    if not password:
        raise RuntimeError("POSTGRES_PASSWORD가 없습니다. .env를 확인하세요")
    return make_conninfo(host=os.environ.get("POSTGRES_HOST", "127.0.0.1"), port=os.environ.get("POSTGRES_PORT", "5433"), dbname=os.environ.get("POSTGRES_DB", "ghg"), user=os.environ.get("POSTGRES_USER", "ghg"), password=password, connect_timeout=os.environ.get("POSTGRES_CONNECT_TIMEOUT", "5"))
