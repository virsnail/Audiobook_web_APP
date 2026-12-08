import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import Depends, HTTPException, status, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.utils.media_ticket import MEDIA_SCOPE, read_ticket
from app.utils.security import decode_token

security = HTTPBearer()
log = logging.getLogger(__name__)


def legacy_url_token(token: Optional[str], now: Optional[datetime] = None) -> Optional[str]:
    """The login JWT passed in a URL (`?token=`), honoured only before LEGACY_URL_TOKEN_UNTIL.

    After that UTC date it is ignored, as if absent (media tickets `?t=` replace it). Each use is
    logged so the switch-off can be checked against real traffic.
    """
    if not token:
        return None
    if (now or datetime.now(timezone.utc)).date() >= settings.LEGACY_URL_TOKEN_UNTIL:
        return None
    log.warning("legacy ?token= media URL used (accepted until %s)", settings.LEGACY_URL_TOKEN_UNTIL)
    return token


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db)
) -> User:
    """获取当前登录用户"""
    token = credentials.credentials
    user_id = decode_token(token)
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的认证凭据",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的用户 ID",
        )
    
    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="用户已被禁用",
        )
    
    return user


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(HTTPBearer(auto_error=False)),
    db: AsyncSession = Depends(get_db)
) -> Optional[User]:
    """获取当前用户（可选，无需登录）"""
    if not credentials:
        return None
    
    token = credentials.credentials
    user_id = decode_token(token)
    
    if not user_id:
        return None
    
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        return None
    
    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    
    return user if user and user.is_active else None


async def get_current_user_optional_token_or_query(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(HTTPBearer(auto_error=False)),
    token: Optional[str] = Query(None),
    t: Optional[str] = Query(None, description="media ticket from GET /auth/media-ticket"),
    db: AsyncSession = Depends(get_db)
) -> Optional[User]:
    """获取当前用户（可选，支持 Header Bearer、媒体票据 t，或旧的 Query Param token，无凭据时返回 None）"""
    access_token = None
    
    if credentials:
        access_token = credentials.credentials
    elif t:
        ticket_user = read_ticket(t, MEDIA_SCOPE)
        user_id = str(ticket_user) if ticket_user else None
    elif token:
        access_token = legacy_url_token(token)  # legacy login JWT in the URL, until the cut-off
    
    if not access_token and not t:
        return None
    
    if access_token:
        user_id = decode_token(access_token)
    if not user_id:
        return None
    
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        return None
    
    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    
    return user if user and user.is_active else None


async def get_current_user_token_or_query(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(HTTPBearer(auto_error=False)),
    token: Optional[str] = Query(None),
    t: Optional[str] = Query(None, description="media ticket from GET /auth/media-ticket"),
    db: AsyncSession = Depends(get_db)
) -> User:
    """获取当前用户（支持 Header Bearer、媒体票据 t，或旧的 Query Param token）"""
    access_token = None
    
    if credentials:
        access_token = credentials.credentials
    elif t:
        ticket_user = read_ticket(t, MEDIA_SCOPE)
        user_id = str(ticket_user) if ticket_user else None
    elif token:
        access_token = legacy_url_token(token)  # legacy login JWT in the URL, until the cut-off
        
    if not access_token and not t:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="需要认证",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if access_token:
        user_id = decode_token(access_token)
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的认证凭据",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的用户 ID",
        )
    
    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="用户已被禁用",
        )
    
    return user
