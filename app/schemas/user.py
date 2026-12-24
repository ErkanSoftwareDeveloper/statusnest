from pydantic import BaseModel, EmailStr, Field, model_validator

from app.core.password_policy import check_new_password


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(max_length=1024)

    @model_validator(mode="after")
    def password_is_strong_enough(self):
        check_new_password(self.password, self.email)
        return self


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
