from floodsmart import is_high_risk


def test_high_risk_zones():
    assert is_high_risk("AE")
    assert is_high_risk(" ve ")


def test_low_risk_and_missing():
    assert not is_high_risk("X")
    assert not is_high_risk(None)