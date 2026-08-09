import pytest

from game_studio.domain.director import (
    WorkTaskReviewFinding,
    WorkTaskReviewResult,
    WorkTaskReviewSeverity,
    WorkTaskReviewVerdict,
)
from game_studio.services.work_task_reviewer import validate_review_result


def test_review_with_no_findings_must_be_approved() -> None:
    validate_review_result(
        WorkTaskReviewResult(
            verdict=WorkTaskReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_corrections=[],
        )
    )

    with pytest.raises(ValueError, match="no findings"):
        validate_review_result(
            WorkTaskReviewResult(
                verdict=WorkTaskReviewVerdict.CHANGES_REQUESTED,
                summary="No issues.",
                findings=[],
                requested_corrections=[],
            )
        )


def test_minor_only_review_findings_may_approve() -> None:
    validate_review_result(
        WorkTaskReviewResult(
            verdict=WorkTaskReviewVerdict.APPROVED,
            summary="Good with a small note.",
            findings=[
                WorkTaskReviewFinding(
                    severity=WorkTaskReviewSeverity.MINOR,
                    message="Clarify one heading.",
                )
            ],
            requested_corrections=[],
        )
    )


@pytest.mark.parametrize(
    "severity",
    [
        WorkTaskReviewSeverity.MEDIUM,
        WorkTaskReviewSeverity.MAJOR,
        WorkTaskReviewSeverity.CRITICAL,
    ],
)
def test_blocking_review_findings_require_changes(
    severity: WorkTaskReviewSeverity,
) -> None:
    with pytest.raises(ValueError, match="Blocking"):
        validate_review_result(
            WorkTaskReviewResult(
                verdict=WorkTaskReviewVerdict.APPROVED,
                summary="Looks fine.",
                findings=[
                    WorkTaskReviewFinding(
                        severity=severity,
                        message="Missing required content.",
                    )
                ],
                requested_corrections=[],
            )
        )
