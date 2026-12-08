import logging
import aiosmtplib
from email.message import EmailMessage
from app.config import settings

logger = logging.getLogger(__name__)

def from_header() -> str:
    """SMTP_FROM may be an address or just a display name (the server's .env has a name);
    either way the header gets a real address (SMTP_USER)."""
    sender = settings.SMTP_FROM or ""
    if "@" in sender:
        return f"{settings.APP_NAME} <{sender}>"
    return f"{sender or settings.APP_NAME} <{settings.SMTP_USER}>"


async def send_email(to_email: str, subject: str, content: str, is_html: bool = False) -> bool:
    """
    发送邮件
    :param to_email: 收件人邮箱
    :param subject: 邮件主题
    :param content: 邮件内容
    :param is_html: 是否为 HTML 内容
    :return: None
    """
    if not settings.SMTP_HOST or not settings.SMTP_USER:
        logger.warning("邮件服务未配置，无法发送邮件")
        return False

    message = EmailMessage()
    message["From"] = from_header()
    message["To"] = to_email
    message["Subject"] = subject

    if is_html:
        message.add_alternative(content, subtype="html")
    else:
        message.set_content(content)

    try:
        if settings.DEBUG:
            logger.info(f"正在尝试连接 SMTP 服务器: {settings.SMTP_HOST}:{settings.SMTP_PORT}")

        await aiosmtplib.send(
            message,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USER,
            password=settings.SMTP_PASSWORD,
            use_tls=False,  # 大多数服务 (如 Mailgun, Gmail) 使用 STARTTLS (port 587)
            start_tls=True, # 启用 STARTTLS
        )
        logger.info(f"邮件已成功发送给: {to_email}")
        return True
    except Exception as e:
        logger.error(f"发送邮件失败: {str(e)}")
        return False
