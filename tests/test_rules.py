from decimal import Decimal as D

from app.models import RuleType
from app.rules import RuleInput, State, evaluate, fmt_tl


def ev(rules, old, new):
    return evaluate(rules, old, new, "Ürün")


def test_target_price_fires_once_and_resets():
    rule = RuleInput(1, RuleType.TARGET_PRICE, D("1000"))
    t, flags = ev([rule], State(D("1100"), True), State(D("990"), True))
    assert len(t) == 1 and t[0].new_is_triggered is True

    rule.is_triggered = True
    t, flags = ev([rule], State(D("990"), True), State(D("980"), True))
    assert t == []  # tekrar göndermez

    t, flags = ev([rule], State(D("980"), True), State(D("1050"), True))
    assert t == [] and flags == {1: False}  # eşik üstüne çıkınca sıfırlanır


def test_target_price_on_first_check():
    t, _ = ev([RuleInput(1, RuleType.TARGET_PRICE, D("1000"))], None, State(D("900"), True))
    assert len(t) == 1


def test_percent_drop_and_rise():
    rules = [RuleInput(1, RuleType.PERCENT_DROP, D("10")), RuleInput(2, RuleType.PERCENT_RISE, D("10"))]
    t, _ = ev(rules, State(D("1000"), True), State(D("850"), True))
    assert [x.rule_id for x in t] == [1]
    assert "-15.0%" in t[0].message

    t, _ = ev(rules, State(D("1000"), True), State(D("1120"), True))
    assert [x.rule_id for x in t] == [2]

    t, _ = ev(rules, State(D("1000"), True), State(D("950"), True))
    assert t == []


def test_change_rules_need_previous_state():
    t, _ = ev([RuleInput(1, RuleType.ANY_CHANGE, None)], None, State(D("100"), True))
    assert t == []


def test_stock_rules():
    rules = [RuleInput(1, RuleType.BACK_IN_STOCK, None), RuleInput(2, RuleType.OUT_OF_STOCK, None)]
    t, _ = ev(rules, State(D("100"), False), State(D("100"), True))
    assert [x.rule_id for x in t] == [1]
    t, _ = ev(rules, State(D("100"), True), State(D("100"), False))
    assert [x.rule_id for x in t] == [2]
    t, _ = ev(rules, State(D("100"), None), State(D("100"), True))
    assert t == []


def test_fmt_tl():
    assert fmt_tl(D("1234567.5")) == "1.234.567,50 TL"
