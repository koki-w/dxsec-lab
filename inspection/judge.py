"""測定値が基準内かどうかを判定するプログラム"""
from inspection.messages import NG, OK, UNKNOWN
from inspection.thresholds import THRESHOLDS


def is_within(item: str, value: float) -> bool:
    """測定値が基準内なら True、基準外なら False を返します"""
    if item not in THRESHOLDS:
        raise KeyError(item)
    low, high, _unit = THRESHOLDS[item]
    if low is not None and value < low:
        return False
    if high is not None and value > high:
        return False
    return True


def judge(item: str, value: float) -> str:
    """測定値を判定し、画面に表示する文言を返します"""
    if item not in THRESHOLDS:
        return UNKNOWN
    return OK if is_within(item, value) else NG
