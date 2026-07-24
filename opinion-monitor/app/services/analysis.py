import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Opinion
from app.services.data_pipeline import rule_analysis, sanitize_recommendation
from app.services.llm import analyze_text


def apply_result(opinion: Opinion, result: dict, analyzed_by: str) -> Opinion:
    """将LLM/规则引擎分析结果回写到舆情数据库模型字段，清洗长度、格式化实体数组、处理建议文案"""
    opinion.chinese_summary = str(result.get("chinese_summary", opinion.chinese_summary))
    opinion.language = str(result.get("language", opinion.language))[:32]
    opinion.sentiment = str(result.get("sentiment", opinion.sentiment))[:16]
    opinion.risk_category = str(result.get("risk_category", opinion.risk_category))[:80]
    opinion.topic = opinion.risk_category
    opinion.risk_score = float(result.get("risk_score", opinion.risk_score))
    opinion.crisis_signal = str(result.get("crisis_signal", ""))
    # 清洗建议文案，剔除情感定性描述，根据风险阈值判断高危标识
    opinion.recommendation = sanitize_recommendation(
        str(result.get("recommendation", "")),
        risky=opinion.risk_score >= get_settings().alert_risk_threshold,
    )
    # 实体列表转为JSON字符串入库
    opinion.entities = json.dumps(result.get("entities", []), ensure_ascii=False)
    # 标记分析来源与分析时间
    opinion.analyzed_by = analyzed_by
    opinion.analyzed_at = datetime.utcnow()
    return opinion


def analyze_opinion(db: Session, opinion: Opinion, use_llm: bool = True) -> Opinion:
    """单条舆情分析入口：优先DeepSeek大模型，无密钥强制降级规则引擎，结果入库"""
    settings = get_settings()
    if use_llm and settings.deepseek_api_key:
        # 调用LLM深度分析
        result = analyze_text(opinion.title, opinion.summary, opinion.source_country)
        analyzed_by = settings.deepseek_model
    else:
        # 规则引擎兜底，补齐规则缺失的字段
        result = rule_analysis(f"{opinion.title} {opinion.summary}", opinion.topic)
        result.update(
            chinese_summary=opinion.title,
            language=opinion.language,
            entities=[],
        )
        analyzed_by = "rule-fallback"
    # 写入模型字段并提交事务
    apply_result(opinion, result, analyzed_by)
    db.add(opinion)
    db.commit()
    db.refresh(opinion)
    return opinion


def analyze_batch(db: Session, limit: int = 20, use_llm: bool = True) -> list[Opinion]:
    """批量重分析：只筛选过往规则引擎处理过的数据，按风险分倒序批量执行分析，保护已有LLM高质量结果"""
    # 仅重跑标记为rule/rule-fallback的记录，避免覆盖大模型分析成果
    query = (
        select(Opinion)
        .where(Opinion.analyzed_by.in_(["rule", "rule-fallback"]))
        .order_by(Opinion.risk_score.desc())
        .limit(max(1, min(limit, 100)))
    )
    results = []
    for opinion in db.scalars(query):
        results.append(analyze_opinion(db, opinion, use_llm=use_llm))
    return results