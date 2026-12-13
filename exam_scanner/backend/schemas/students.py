from pydantic import BaseModel, Field


class StudentOut(BaseModel):
    id: int
    full_name: str
    student_code: str | None
    telegram_id: int | None
    phone: str | None


class StudentListOut(BaseModel):
    total: int
    items: list[StudentOut]


class StudentCreateIn(BaseModel):
    full_name: str = Field(min_length=3, max_length=100)
    student_code: str | None = Field(default=None, pattern=r"^[1-9][0-9]{3}$")


class AssignCodeIn(BaseModel):
    student_code: str | None = Field(default=None, pattern=r"^[1-9][0-9]{3}$")
