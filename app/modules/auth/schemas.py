from datetime import date

from pydantic import BaseModel, EmailStr


class GoogleAuthRequest(BaseModel):
    id_token: str


class EmailRequestOtpRequest(BaseModel):
    email: EmailStr


class EmailVerifyOtpRequest(BaseModel):
    email: EmailStr
    otp: str


class ProfileCompleteRequest(BaseModel):
    first_name: str
    middle_name: str | None = None
    last_name: str
    date_of_birth: date
    mobile_number: str


class UserOut(BaseModel):
    id: str
    email: str
    first_name: str | None
    middle_name: str | None
    last_name: str | None
    date_of_birth: date | None
    mobile_number: str | None
    role: str


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    profile_complete: bool
    user: UserOut
