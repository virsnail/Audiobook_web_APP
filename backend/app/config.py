from pydantic_settings import BaseSettings
from functools import lru_cache
from datetime import date
from typing import List


class Settings(BaseSettings):
    """应用配置"""
    
    APP_NAME: str = "AudioBook Reader"
    DEBUG: bool = False
    
    # 数据库
    DATABASE_URL: str
    
    # 安全
    SECRET_KEY: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 天
    # Q15: the login JWT in a media URL (?token=) is accepted before this UTC date only; media
    # tickets (?t=) replace it. Decided 2026-12-09, two weeks for tabs opened before the change.
    LEGACY_URL_TOKEN_UNTIL: date = date(2026, 12, 22)
    ALGORITHM: str = "HS256"
    
    # CORS
    CORS_ORIGINS: str = ""
    
    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
    
    # 媒体
    MEDIA_PATH: str = "/app/media"
    MAX_UPLOAD_SIZE: int = 1517 * 1024 * 1024  # 1517MB
    ALLOWED_AUDIO_TYPES: List[str] = ["audio/mpeg", "audio/wav", "audio/ogg"]
    
    # 邮件
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    
    # 管理员
    ADMIN_EMAIL: str = ""
    # Where failure alerts go (failed HearYoutube jobs, worker problems, failed scheduled tasks);
    # empty = ADMIN_EMAIL. Author's rule Q20, 2026-12-09.
    ALERT_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    
    # HearYoutube (home worker pulls jobs; see docs/contracts.md)
    HYT_WORKER_TOKEN: str = ""  # empty = worker API disabled
    HYT_STORAGE_CAP_GB: float = 15.0  # new URLs are refused above this
    HYT_MIN_DISK_FREE_GB: float = 20.0  # uploads are refused below this (VPS rule D06)
    HYT_MAX_HEIGHT: int = 480

    # 邀请码
    INVITATION_CODE_LENGTH: int = 8
    INITIAL_INVITATION_CODES: int = 5
    
    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
