from copy import deepcopy

import pytest
import test_adm

lab = test_adm.lab


@pytest.mark.parametrize("index,value", [(0, True), (2, None)])
def test_bad_proposed_identity_is_rejected_by_postgresql(lab, index, value):
    lab.ready()
    _, plan = lab.editor.prepare()
    assert lab.editor.certify(plan)["status"] == "certified"
    bad = deepcopy(plan)
    bad["projection"][0][index] = value
    assert lab.editor.certify(bad)["status"] == "projection_mismatch"
