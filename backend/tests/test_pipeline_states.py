import pytest

from app.pipeline.states import StatusInput, decide_status


def test_status_gate_order():
    assert decide_status(StatusInput("matched",True,None,1,1,"average_data"))=="needs_form"
    assert decide_status(StatusInput("none",False,None,1,1,"spend_based"))=="needs_naics"
    assert decide_status(StatusInput("none",False,"311",None,1,"spend_based"))=="needs_review"
    assert decide_status(StatusInput("none",False,None,None,None,"none"))=="excluded_error"
    assert decide_status(StatusInput("none",False,None,1,None,"none"))=="excluded_error"


def test_review_transition_blocks_form_and_naics():
    from app.pipeline.review import mark_reviewed
    class Fake:
        def execute(self,*args): return self
        def fetchone(self): return ("needs_form",)
    with pytest.raises(ValueError): mark_reviewed(Fake(),1,"reviewer")
