from pydantic import BaseModel, EmailStr, ConfigDict
from datetime import datetime
from typing import Optional, List


class UserCreate(BaseModel):
    """회원가입 요청"""
    email: EmailStr
    password: str
    name: str


class UserCreateByAdmin(BaseModel):
    """관리자가 사용자 등록"""
    email: EmailStr
    password: str
    name: str
    is_active: bool = True
    is_admin: bool = False


class UserUpdate(BaseModel):
    """사용자 정보 수정"""
    name: Optional[str] = None
    is_active: Optional[bool] = None
    is_admin: Optional[bool] = None


class UserLogin(BaseModel):
    """로그인 요청"""
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    """사용자 정보 응답"""
    id: int
    email: str
    name: str
    created_at: datetime
    is_active: bool
    is_admin: bool = False

    # Pydantic v2: allow parsing from ORM/attributes
    model_config = ConfigDict(from_attributes=True)


class UserListResponse(BaseModel):
    """사용자 목록 응답"""
    total: int
    users: List[UserResponse]


class Token(BaseModel):
    """JWT 토큰 응답"""
    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    """토큰 데이터"""
    user_id: Optional[int] = None
    email: Optional[str] = None
