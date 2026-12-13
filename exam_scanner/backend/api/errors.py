from __future__ import annotations

from fastapi import HTTPException

_STATUS = {
    "exam_not_found": 404, "result_not_found": 404, "scan_not_found": 404, "file_not_found": 404,
    "invalid_code": 422, "invalid_answer": 422, "invalid_override": 422, "unknown_student_id": 422,
    "student_required": 422, "force_note_required": 422, "bad_setting": 422, "bad_kind": 422,
    "bad_question_count": 422, "invalid_reference": 422, "reference_without_key": 422, "invalid_label": 422,
    "not_enough_results": 409, "answer_key_incomplete": 409,
    "no_student_id": 409, "already_submitted": 409, "scan_in_progress": 409, "attempt_limit": 429,
}


def http_error(exc: Exception) -> HTTPException:
    """ExamError / ScanError ni HTTP javobiga aylantiradi: detail = {"code": ..., ...extra}."""
    code = getattr(exc, "code", str(exc))
    extra = getattr(exc, "extra", {}) or {}
    return HTTPException(_STATUS.get(code, 409), {"code": code, **extra})
