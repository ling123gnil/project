import smtplib
from email.message import EmailMessage

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Alert, Opinion


def _create_once(db: Session, opinion: Opinion, channel: str, status: str, message: str) -> Alert:
    """内部工具函数：同一条舆情+同一渠道只创建一条预警，利用联合唯一约束去重"""
    # 查重：opinion_id + channel 唯一判定
    existing = db.scalar(
        select(Alert).where(Alert.opinion_id == opinion.id, Alert.channel == channel)
    )
    if existing:
        return existing
    # 风险分>=85标记为critical，其余高危为high
    level = "critical" if opinion.risk_score >= 85 else "high"
    alert = Alert(
        opinion_id=opinion.id,
        level=level,
        channel=channel,
        status=status,
        message=message,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def trigger_alerts(db: Session, opinion: Opinion) -> list[Alert]:
    """高危舆情统一触发多渠道预警：系统站内记录 + 邮件SMTP + Webhook推送，失败标记状态不中断流程"""
    settings = get_settings()
    # 低于预警阈值直接不触发任何告警
    if opinion.risk_score < settings.alert_risk_threshold:
        return []

    # 统一告警文案模板
    message = (
        f"舆情风险预警（{opinion.risk_score:.0f}分）\n{opinion.title}\n"
        f"国家：{opinion.source_country}\n类别：{opinion.risk_category}\n"
        f"建议：{opinion.recommendation}\n来源：{opinion.url}"
    )
    # 1. 强制写入系统站内预警记录
    alerts = [_create_once(db, opinion, "system", "created", message)]

    # 2. 配置了SMTP则尝试邮件推送，异常捕获仅标记失败状态
    if settings.smtp_host and settings.alert_email_to:
        try:
            email = EmailMessage()
            email["Subject"] = f"[舆情预警] {opinion.risk_score:.0f}分 {opinion.title[:40]}"
            email["From"] = settings.smtp_username
            email["To"] = settings.alert_email_to
            email.set_content(message)
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(email)
            alerts.append(_create_once(db, opinion, "email", "sent", message))
        except Exception as exc:
            alerts.append(_create_once(db, opinion, "email", f"failed: {exc}", message))

    # 3. 配置了Webhook地址则POST推送，失败同样记录异常信息
    if settings.alert_webhook_url:
        try:
            response = httpx.post(
                settings.alert_webhook_url,
                json={"text": message, "risk_score": opinion.risk_score, "opinion_id": opinion.id},
                timeout=15,
            )
            response.raise_for_status()
            alerts.append(_create_once(db, opinion, "webhook", "sent", message))
        except Exception as exc:
            alerts.append(_create_once(db, opinion, "webhook", f"failed: {exc}", message))

    return alerts