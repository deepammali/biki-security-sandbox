"""Feature 8: the permission check, case by case from docs/PERMISSIONS.md.

Pure logic, no database: each case is (actor, action, resource) → allowed?
Actors mirror the seed data (STU-001 in CLS-001/SCH-001, TCH-001 teaches
CLS-001, GRD-001's verified children are STU-001 and STU-017, ADM-001 runs
SCH-001).
"""

import pytest

from app.services.policy import PERMISSIONS, Actor, Resource, can, role_allows

STU_001 = Actor("STU-001", "student", school_id="SCH-001", class_id="CLS-001")
TCH_001 = Actor("TCH-001", "teacher", school_id="SCH-001", class_ids=frozenset({"CLS-001"}))
GRD_001 = Actor("GRD-001", "guardian", child_ids=frozenset({"STU-001", "STU-017"}))
ADM_001 = Actor("ADM-001", "school_admin", school_id="SCH-001")
PLT_001 = Actor("PLT-001", "platform_admin")


def report(student_id, school_id="SCH-001", class_id="CLS-001"):
    return Resource("report", f"LIR-of-{student_id}", school_id=school_id, class_id=class_id,
                    student_id=student_id)


STU_001_REPORT = report("STU-001")
STU_011_REPORT = report("STU-011", school_id="SCH-002", class_id="CLS-003")  # School 2
STU_002_REPORT = report("STU-002", class_id="CLS-002")  # same school, other class
ASSESSMENT_CLS_001 = Resource("assessment", "ASM-001", school_id="SCH-001", class_id="CLS-001")
ASSESSMENT_CLS_003 = Resource("assessment", "ASM-007", school_id="SCH-002", class_id="CLS-003")

CASES = [
    # id, actor, action, resource, allowed
    ("student reads own report", STU_001, "view_report", STU_001_REPORT, True),
    ("INC-001 student reads another student's report", STU_001, "view_report", STU_011_REPORT, False),
    ("student reads same-school student's report", STU_001, "view_report", STU_002_REPORT, False),
    ("student submits in own class", STU_001, "submit_assessment", ASSESSMENT_CLS_001, True),
    ("student submits in another class", STU_001, "submit_assessment", ASSESSMENT_CLS_003, False),
    ("student cannot correct marks", STU_001, "correct_mark", STU_001_REPORT, False),
    ("student cannot see answer keys", STU_001, "view_answer_keys", ASSESSMENT_CLS_001, False),
    ("teacher reads own class report", TCH_001, "view_report", STU_001_REPORT, True),
    ("INC-002 teacher reads School 2 student", TCH_001, "view_student_profile", STU_011_REPORT, False),
    ("teacher reads same-school other class", TCH_001, "view_report", STU_002_REPORT, False),
    ("teacher corrects own class mark", TCH_001, "correct_mark", STU_001_REPORT, True),
    ("teacher cannot read AI chats (P4)", TCH_001, "view_ai_conversations", STU_001_REPORT, False),
    ("guardian reads verified child", GRD_001, "view_report", STU_001_REPORT, True),
    ("guardian reads unrelated child", GRD_001, "view_report", STU_002_REPORT, False),
    ("guardian changes child's consent", GRD_001, "change_consent", STU_001_REPORT, True),
    ("guardian cannot see raw answers (P2)", GRD_001, "view_submission_answers", STU_001_REPORT, False),
    ("school admin reads own school", ADM_001, "view_report", STU_002_REPORT, True),
    ("school admin reads other school", ADM_001, "view_report", STU_011_REPORT, False),
    ("school admin cannot correct marks (P3)", ADM_001, "correct_mark", STU_001_REPORT, False),
    ("school admin cannot see answer keys (P1)", ADM_001, "view_answer_keys", ASSESSMENT_CLS_001, False),
    ("platform admin no routine child access", PLT_001, "view_report", STU_001_REPORT, False),
    ("platform admin can change roles", PLT_001, "change_role", Resource("user", "TCH-001"), True),
    ("unknown action is denied", ADM_001, "delete_everything", STU_002_REPORT, False),
]


@pytest.mark.parametrize("case_id,actor,action,resource,allowed", CASES, ids=[c[0] for c in CASES])
def test_permission_matrix(case_id, actor, action, resource, allowed):
    assert can(actor, action, resource) is allowed


def test_resource_without_attributes_is_never_matched():
    """A missing attribute must deny, never accidentally match (None == None)."""
    bare = Resource("report", "LIR-X")
    no_class_student = Actor("STU-X", "student")
    assert not can(no_class_student, "view_assessment", bare)
    assert not can(ADM_001, "view_report", bare)


def test_unknown_role_has_no_permissions():
    assert not role_allows(Actor("X-001", "hacker"), "view_report")
    assert set(PERMISSIONS) == {"student", "teacher", "guardian", "school_admin", "platform_admin"}
