import enum


class ExamStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    FINISHED = "finished"
    ARCHIVED = "archived"


class ScanStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    AUTO_OK = "AUTO_OK"            # hamma javob + ID aniq, sifat yaxshi
    NEEDS_REVIEW = "NEEDS_REVIEW"  # noaniq javob / ID / ism mos kelmadi
    INVALID_IMAGE = "INVALID_IMAGE"
    CONFIRMED = "CONFIRMED"        # admin yoki o'quvchi tasdiqlagan
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class AnswerStatus(str, enum.Enum):
    ANSWERED = "ANSWERED"
    BLANK = "BLANK"
    MULTIPLE_MARK = "MULTIPLE_MARK"
    UNCERTAIN = "UNCERTAIN"


def sql_in(enum_cls: type[enum.Enum]) -> str:
    return ", ".join(f"'{m.value}'" for m in enum_cls)
