from pathlib import Path

import pytest

from app.pipeline.run import import_lines


def test_import_rejects_answer_key_columns_before_database_writes():
    path=Path(__file__).parent/"fixtures/pipeline_item_key.csv"

    class NoWrites:
        def execute(self,*args):
            raise AssertionError("DB에 쓰면 안 됩니다")

    with pytest.raises(ValueError,match="item_key"):
        import_lines(NoWrites(),path,"cat1",2024)
