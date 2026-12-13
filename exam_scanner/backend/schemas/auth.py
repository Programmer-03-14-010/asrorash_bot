from pydantic import BaseModel, Field


class TelegramAuthIn(BaseModel):
    init_data: str = Field(min_length=1, max_length=4096)


class ProfileOut(BaseModel):
    telegram_id: int
    full_name: str
    phone: str | None
    student_code: str | None
    is_admin: bool
    is_owner: bool = False


class AuthOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    profile: ProfileOut
