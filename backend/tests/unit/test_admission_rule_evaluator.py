from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.modules.academic.schemas import AdmissionRuleSetIn
from app.modules.academic.service import AdmissionRuleEvaluator, RuleDecision


def rule(expression):
    return AdmissionRuleSetIn.model_validate(
        {
            "requirement_id": str(uuid.uuid4()),
            "version": "synthetic",
            "source_reference": "synthetic test only",
            "expression": expression,
        }
    )


def leaf(name):
    return {"kind": "QUALIFICATION", "qualification": name}


@pytest.mark.parametrize(
    ("kind", "count", "values", "expected"),
    [
        ("ALL", None, "TT", "SATISFIED"),
        ("ALL", None, "TU", "INDETERMINATE"),
        ("ALL", None, "FU", "NOT_SATISFIED"),
        ("ANY", None, "TF", "SATISFIED"),
        ("ANY", None, "FU", "INDETERMINATE"),
        ("ANY", None, "FF", "NOT_SATISFIED"),
        ("AT_LEAST", 2, "TTU", "SATISFIED"),
        ("AT_LEAST", 2, "TUU", "INDETERMINATE"),
        ("AT_LEAST", 2, "FFU", "NOT_SATISFIED"),
    ],
)
def test_three_valued_group_semantics(kind, count, values, expected):
    expression = {"kind": kind, "children": [leaf(str(index)) for index in range(len(values))]}
    if count is not None:
        expression["count"] = count
    decisions = {
        str(index): RuleDecision({"T": "SATISFIED", "F": "NOT_SATISFIED", "U": "INDETERMINATE"}[value])
        for index, value in enumerate(values)
    }
    evaluator = AdmissionRuleEvaluator(lambda node: decisions[node.qualification])
    assert evaluator.evaluate(rule(expression)) == RuleDecision(expected)


def test_default_and_manual_review_are_indeterminate():
    expression = {"kind": "ALL", "children": [leaf("A"), {"kind": "MANUAL_REVIEW", "note": "review"}]}
    assert AdmissionRuleEvaluator().evaluate(rule(expression)) == RuleDecision.INDETERMINATE
    assert (
        AdmissionRuleEvaluator(lambda _: RuleDecision.SATISFIED).evaluate(rule(expression))
        == RuleDecision.INDETERMINATE
    )


def test_overlapping_subject_conditions_are_not_double_counted():
    subject = str(uuid.uuid4())
    expression = {
        "kind": "AT_LEAST",
        "count": 2,
        "children": [
            {"kind": "SUBJECT_GRADE", "subject_id": subject, "scheme": "EXAMPLE", "grade": "A"},
            {"kind": "SUBJECT_GRADE", "subject_id": subject, "scheme": "EXAMPLE", "grade": "B"},
        ],
    }
    assert (
        AdmissionRuleEvaluator(lambda _: RuleDecision.SATISFIED).evaluate(rule(expression))
        == RuleDecision.INDETERMINATE
    )


def test_invalid_resolver_result_is_rejected():
    with pytest.raises(ValueError):
        AdmissionRuleEvaluator(lambda _: True).evaluate(rule(leaf("A")))


def test_mutated_rule_is_revalidated_before_evaluation():
    item = rule({"kind": "ALL", "children": [leaf("A")]})
    item.expression.children.clear()
    with pytest.raises(ValidationError):
        AdmissionRuleEvaluator().evaluate(item)


def test_nested_groups_evaluate_without_grade_assumptions():
    expression = {"kind": "ALL", "children": [leaf("A"), {"kind": "ANY", "children": [leaf("B"), leaf("C")]}]}
    decisions = {"A": RuleDecision.SATISFIED, "B": RuleDecision.NOT_SATISFIED, "C": RuleDecision.SATISFIED}
    assert (
        AdmissionRuleEvaluator(lambda node: decisions[node.qualification]).evaluate(rule(expression))
        == RuleDecision.SATISFIED
    )
