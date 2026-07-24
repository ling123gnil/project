from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class OpinionOut(BaseModel):
    """单条舆情详情返回模型，ORM对象直接自动映射"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    summary: str
    url: str
    source: str
    company: str
    source_country: str
    language: str
    published_at: datetime
    topic: str
    sentiment: str
    risk_score: float
    risk_category: str
    chinese_summary: str
    crisis_signal: str
    recommendation: str
    analyzed_by: str


class OpinionPage(BaseModel):
    """舆情分页列表返回包装模型"""
    total: int
    page: int
    page_size: int
    items: list[OpinionOut]


class AgentRequest(BaseModel):
    """智能问答Agent入参模型，限制问题长度与检索关键词长度"""
    question: str = Field(min_length=2, max_length=1000)
    keyword: str = Field(default="", max_length=100)


class CompanyRequest(BaseModel):
    """企业分析接口请求体，校验企业名称非空及长度"""
    name: str = Field(min_length=1, max_length=100)


class SettingsUpdate(BaseModel):
    """系统运行时热更新配置入参模型，仅白名单可调字段，带数值范围校验"""
    deepseek_temperature: float | None = Field(default=None, ge=0, le=2)
    deepseek_max_tokens: int | None = Field(default=None, ge=128, le=8192)
    deepseek_timeout: int | None = Field(default=None, ge=10, le=300)
    alert_risk_threshold: int | None = Field(default=None, ge=0, le=100)