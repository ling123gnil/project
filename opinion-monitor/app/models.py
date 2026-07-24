from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Opinion(Base):
    """舆情主数据表，存储单条海外新闻完整信息、LLM/规则分析结果"""
    __tablename__ = "opinions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 全局唯一指纹ID，用于重复舆情去重，建立唯一约束+索引
    external_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(255), index=True)
    company: Mapped[str] = mapped_column(String(80), index=True, default="")
    source_country: Mapped[str] = mapped_column(String(80), index=True, default="Unknown")
    language: Mapped[str] = mapped_column(String(32), index=True, default="unknown")
    published_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    topic: Mapped[str] = mapped_column(String(80), index=True, default="general")
    sentiment: Mapped[str] = mapped_column(String(16), index=True, default="pending")
    risk_score: Mapped[float] = mapped_column(Float, index=True, default=0)
    risk_category: Mapped[str] = mapped_column(String(80), default="待分析")
    chinese_summary: Mapped[str] = mapped_column(Text, default="")
    crisis_signal: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[str] = mapped_column(Text, default="")
    # JSON字符串存储抽取的实体关键词数组
    entities: Mapped[str] = mapped_column(Text, default="[]")
    # 标记分析来源：模型名称 / rule-fallback 规则兜底
    analyzed_by: Mapped[str] = mapped_column(String(80), default="rule")
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # 一对多关联：一条舆情可生成多条不同渠道预警记录
    alerts: Mapped[list["Alert"]] = relationship(back_populates="opinion")


class Alert(Base):
    """风险预警记录表，记录站内、邮件、Webhook推送记录，联合唯一约束防止同一舆情同一渠道重复生成预警"""
    __tablename__ = "alerts"
    # 联合唯一索引：opinion_id + channel 组合唯一，避免重复推送
    __table_args__ = (UniqueConstraint("opinion_id", "channel", name="uq_alert_opinion_channel"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # 外键关联舆情主表
    opinion_id: Mapped[int] = mapped_column(ForeignKey("opinions.id"), index=True)
    # 预警等级 critical / high
    level: Mapped[str] = mapped_column(String(16))
    # 推送渠道 system / email / webhook
    channel: Mapped[str] = mapped_column(String(24), default="system")
    # 推送状态 created / sent / failed:xxx
    status: Mapped[str] = mapped_column(String(24), default="created")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # 多对一回溯关联所属舆情
    opinion: Mapped[Opinion] = relationship(back_populates="alerts")