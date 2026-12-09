"""判定が正しいかを確かめるテスト"""
from inspection.judge import is_within, judge


def test_振動速度が上限以下なら基準内():
    assert is_within("振動速度", 4.5) is True


def test_振動速度が上限を超えると基準外():
    assert is_within("振動速度", 9.8) is False


def test_軸受温度が上限を超えると基準外():
    assert is_within("軸受温度", 85.0) is False


def test_絶縁抵抗が下限を下回ると基準外():
    assert is_within("絶縁抵抗", 0.5) is False


def test_油圧は範囲の中なら基準内():
    assert is_within("油圧", 0.42) is True


def test_油圧が範囲の外なら基準外():
    assert is_within("油圧", 0.55) is False


def test_登録されていない項目は案内を返す():
    assert "登録されていない" in judge("騒音", 60)
