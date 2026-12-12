from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.db import service_connection
from app.core.deps import CurrentUser, get_current_user
from app.core.security import create_access_token, create_refresh_token
from app.modules.auth import service
from app.modules.auth.schemas import (
    AuthResponse,
    EmailRequestOtpRequest,
    EmailVerifyOtpRequest,
    GoogleAuthRequest,
    ProfileCompleteRequest,
    UserOut,
)

router = APIRouter(tags=["auth"])


def _set_web_cookies_if_requested(request: Request, response: Response, access_token: str, refresh_token: str) -> None:
    if request.headers.get("x-client-type") == "web":
        response.set_cookie("access_token", access_token, httponly=True, samesite="lax")
        response.set_cookie("refresh_token", refresh_token, httponly=True, samesite="lax")


def _auth_response(user_row, access_token: str, refresh_token: str) -> AuthResponse:
    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        profile_complete=service.is_profile_complete(user_row),
        user=service.row_to_user_out(user_row),
    )


@router.post("/v1/auth/google", response_model=AuthResponse)
async def auth_google(body: GoogleAuthRequest, request: Request, response: Response):
    claims = service.verify_google_id_token(body.id_token)
    async with service_connection() as conn:
        user_row = await service.upsert_google_user(conn, claims)

    access_token = create_access_token(str(user_row["id"]), user_row["role"])
    refresh_token = create_refresh_token(str(user_row["id"]))
    _set_web_cookies_if_requested(request, response, access_token, refresh_token)
    return _auth_response(user_row, access_token, refresh_token)


@router.post("/v1/auth/email/request-otp")
async def auth_email_request_otp(body: EmailRequestOtpRequest):
    async with service_connection() as conn:
        otp = await service.request_email_otp(conn, body.email)
    await service.send_otp_email(body.email, otp)
    return {"detail": "OTP sent"}


@router.post("/v1/auth/email/verify-otp", response_model=AuthResponse)
async def auth_email_verify_otp(body: EmailVerifyOtpRequest, request: Request, response: Response):
    async with service_connection() as conn:
        user_row = await service.verify_email_otp(conn, body.email, body.otp)

    access_token = create_access_token(str(user_row["id"]), user_row["role"])
    refresh_token = create_refresh_token(str(user_row["id"]))
    _set_web_cookies_if_requested(request, response, access_token, refresh_token)
    return _auth_response(user_row, access_token, refresh_token)


@router.post("/v1/auth/logout")
async def auth_logout(response: Response):
    response.delete_cookie("access_token")
    response.delete_cookie("refresh_token")
    return {"detail": "Logged out"}


@router.get("/v1/users/me", response_model=UserOut)
async def get_me(current_user: CurrentUser = Depends(get_current_user)):
    async with service_connection() as conn:
        row = await service.get_user_by_id(conn, current_user.user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    return service.row_to_user_out(row)


@router.patch("/v1/users/me", response_model=AuthResponse)
async def patch_me(body: ProfileCompleteRequest, current_user: CurrentUser = Depends(get_current_user)):
    async with service_connection() as conn:
        row = await service.update_profile(
            conn,
            current_user.user_id,
            body.first_name,
            body.middle_name,
            body.last_name,
            body.date_of_birth,
            body.mobile_number,
        )
    access_token = create_access_token(str(row["id"]), row["role"])
    refresh_token = create_refresh_token(str(row["id"]))
    return _auth_response(row, access_token, refresh_token)
