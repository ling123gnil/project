import json
from collections import Counter
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Opinion
from app.services.data_pipeline import sanitize_recommendation
from app.services.risk_agent import generate_company_alert_briefing

# 情感英文映射前端展示中文与对应图表颜色
SENTIMENT_LABELS = {"positive": "正面", "neutral": "中立", "negative": "负面"}
SENTIMENT_COLORS = {"positive": "#22c55e", "neutral": "#94a3b8", "negative": "#ef4444"}
# 预警等级前端文案
ALERT_LEVEL_LABELS = {"critical": "紧急预警", "high": "高危预警", "none": "暂无预警"}
# 停用词过滤，关键词提取时剔除无意义虚词
STOPWORDS = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "with", "at", "by", "china", "chinese"}


def _risk_level(score: float, high_threshold: float | None = None) -> str:
    """根据平均分判定整体风险等级，中等阈值按高危阈值 4/7 比例换算，保持比例一致性"""
    high = float(high_threshold if high_threshold is not None else get_settings().alert_risk_threshold)
    medium = high * 40 / 70 if high > 0 else 0.0
    if score >= high:
        return "高危"
    if score >= medium:
        return "中等"
    return "低风险"


def find_opinions(db: Session, name: str) -> list[Opinion]:
    """企业名称检索：先精确匹配company字段，无结果再模糊匹配企业名/标题/摘要"""
    name = name.strip()
    # 先精确等于查询
    exact = db.scalars(
        select(Opinion).where(Opinion.company.ilike(name)).order_by(Opinion.published_at.desc())
    ).all()
    if exact:
        return list(exact)
    # 多字段模糊兜底查询
    pattern = f"%{name}%"
    return list(
        db.scalars(
            select(Opinion)
            .where(or_(Opinion.company.ilike(pattern), Opinion.title.ilike(pattern), Opinion.summary.ilike(pattern)))
            .order_by(Opinion.published_at.desc())
        ).all()
    )


def extract_keywords(opinions: list[Opinion], top_n: int = 12) -> list[dict]:
    """提取高频关键词：优先LLM识别的实体entities，实体为空则从标题分词兜底，过滤停用词"""
    counter: Counter[str] = Counter()
    for item in opinions:
        try:
            entities = json.loads(item.entities or "[]")
        except (json.JSONDecodeError, TypeError):
            entities = []
        # 优先统计模型抽取的实体名词
        for entity in entities:
            word = str(entity).strip()
            if word and word.lower() not in STOPWORDS:
                counter[word] += 1
    # 实体为空降级为标题分词统计
    if not counter:
        for item in opinions:
            for word in item.title.split():
                cleaned = word.strip(".,;:!?()\"'").lower()
                if len(cleaned) > 3 and cleaned not in STOPWORDS:
                    counter[cleaned] += 1
    # 返回TopN高频词
    return [{"word": word, "count": count} for word, count in counter.most_common(top_n)]


def build_trend(opinions: list[Opinion]) -> list[dict]:
    """按自然日聚合，统计每日舆情数量、当日平均风险分，只返回最近30天数据用于图表"""
    buckets: dict[str, list[Opinion]] = {}
    for item in opinions:
        key = item.published_at.strftime("%Y-%m-%d") if item.published_at else "unknown"
        buckets.setdefault(key, []).append(item)
    trend = []
    for day in sorted(buckets):
        items = buckets[day]
        avg_risk = sum(o.risk_score for o in items) / len(items)
        trend.append({"date": day, "count": len(items), "risk": round(avg_risk, 1)})
    # 截断只保留近30日
    return trend[-30:]


def build_alerts(name: str, opinions: list[Opinion]) -> dict:
    """筛选超过预警阈值的高危舆情，调用AI/规则生成研判简报，封装报告预警模块数据"""
    threshold = get_settings().alert_risk_threshold
    # 按风险分+发布时间倒序取前8条高危舆情
    alerted = sorted(
        (o for o in opinions if o.risk_score >= threshold),
        key=lambda o: (o.risk_score, o.published_at),
        reverse=True,
    )[:8]
    # 无高危舆情返回空预警结构
    if not alerted:
        return {
            "threshold": threshold,
            "count": 0,
            "level": "none",
            "level_label": ALERT_LEVEL_LABELS["none"],
            "items": [],
            "briefing": f"当前监测数据中「{name}」未出现风险分≥{threshold:.0f}的舆情，风险总体可控。",
            "source": "rule",
        }
    # 调用工具生成AI简报，失败自动降级规则文案
    briefing, source = generate_company_alert_briefing(name, threshold, alerted)
    level = "critical" if alerted[0].risk_score >= 85 else "high"
    return {
        "threshold": threshold,
        "count": len(alerted),
        "level": level,
        "level_label": ALERT_LEVEL_LABELS[level],
        "items": [
            {
                "id": o.id,
                "title": o.title,
                "url": o.url,
                "risk_score": o.risk_score,
                "risk_category": o.risk_category,
                "crisis_signal": o.crisis_signal,
                "recommendation": sanitize_recommendation(o.recommendation, risky=True),
                "published_at": o.published_at.isoformat(),
            }
            for o in alerted
        ],
        "briefing": briefing,
        "source": source,
    }


def build_report(db: Session, name: str) -> dict:
    """核心入口：根据企业名称检索舆情，计算全部指标并组装前端完整企业分析报告JSON结构"""
    opinions = find_opinions(db, name)
    total = len(opinions)
    generated_at = datetime.utcnow().isoformat()

    # 无匹配舆情返回空报告结构
    if total == 0:
        return {
            "company": {"name": name},
            "found": False,
            "generated_at": generated_at,
            "summary_text": f"未在现有舆情库中检索到与「{name}」相关的报道，建议扩大关键词或补充采集数据源。",
        }

    # 统计情感分布、平均风险分、主要风险类别
    sentiment_counts = Counter(o.sentiment for o in opinions)
    dominant, dominant_count = sentiment_counts.most_common(1)[0]
    avg_score = sum(o.risk_score for o in opinions) / total
    category_counts = Counter(o.risk_category for o in opinions)
    top_category, _ = category_counts.most_common(1)[0]
    period_start = min(o.published_at for o in opinions)
    period_end = max(o.published_at for o in opinions)

    # 高风险置顶舆情、预警模块、整体风险等级
    top_opinions = sorted(opinions, key=lambda o: (o.risk_score, o.published_at), reverse=True)[:8]
    alerts = build_alerts(name, opinions)
    level = _risk_level(avg_score, alerts["threshold"])

    # 生成报告概述文本
    summary_text = (
        f"过去 {period_start.strftime('%Y-%m-%d')} 至 {period_end.strftime('%Y-%m-%d')} 期间，"
        f"共监测到 {total} 条与「{name}」相关的海外舆情。其中负面 {sentiment_counts.get('negative', 0)} 条、"
        f"中立 {sentiment_counts.get('neutral', 0)} 条、正面 {sentiment_counts.get('positive', 0)} 条，"
        f"整体舆情倾向为「{SENTIMENT_LABELS.get(dominant, dominant)}」。主要风险类别为「{top_category}」，"
        f"平均风险评分 {avg_score:.1f} 分（{level}），触发预警 {alerts['count']} 条。"
    )

    # 完整报告大字典返回，直接供给前端渲染所有图表与面板
    return {
        "company": {"name": name},
        "found": True,
        "generated_at": generated_at,
        "period": {"start": period_start.isoformat(), "end": period_end.isoformat()},
        "overview": {"total": total, "risk_topics": len(category_counts)},
        "alerts": alerts,
        "sentiment": {
            "positive": sentiment_counts.get("positive", 0),
            "neutral": sentiment_counts.get("neutral", 0),
            "negative": sentiment_counts.get("negative", 0),
            "dominant": dominant,
            "dominant_label": SENTIMENT_LABELS.get(dominant, dominant),
            "color": SENTIMENT_COLORS.get(dominant, "#94a3b8"),
        },
        "risk": {
            "average_score": round(avg_score, 1),
            "level": level,
            "threshold": alerts["threshold"],
            "intensity_percent": round(min(100, avg_score), 1),
            "top_category": top_category,
        },
        "categories": [{"name": name_, "value": count} for name_, count in category_counts.most_common(8)],
        "keywords": extract_keywords(opinions),
        "trend": build_trend(opinions),
        "top_opinions": [
            {
                "id": o.id,
                "title": o.title,
                "url": o.url,
                "source": o.source,
                "source_country": o.source_country,
                "sentiment": o.sentiment,
                "risk_score": o.risk_score,
                "risk_category": o.risk_category,
                "published_at": o.published_at.isoformat(),
            }
            for o in top_opinions
        ],
        "summary_text": summary_text,
    }