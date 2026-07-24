from langchain.agents import create_agent
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.tools import tool
from sqlalchemy import desc, func, select

from app.database import SessionLocal
from app.models import Opinion
from app.services.data_pipeline import sanitize_recommendation
from app.services.llm import get_chat_model

# 情感字段英文值映射前端展示中文标签
_SENTIMENT_LABELS = {"positive": "正面", "neutral": "中性", "negative": "负面", "pending": "待分析"}


def _format_opinion(item: Opinion) -> str:
    """将单条舆情对象格式化为可读文本，作为大模型上下文输入"""
    return (
        f"标题：{item.title}\n"
        f"来源：{item.source_country} / {item.source}　发布时间：{item.published_at:%Y-%m-%d}\n"
        f"情感：{_SENTIMENT_LABELS.get(item.sentiment, item.sentiment)}　"
        f"风险分：{item.risk_score:.0f}　类别：{item.risk_category}\n"
        f"中文摘要：{item.chinese_summary or item.summary or '无'}\n"
        f"危机信号：{item.crisis_signal or '无'}\n"
        f"已有应对建议：{sanitize_recommendation(item.recommendation) or '无'}\n"
        f"原文链接：{item.url}"
    )


def database_snapshot(keyword: str = "") -> str:
    """Query the local opinion database and return a text snapshot for grounding the agent.

    Opens its own short-lived session on every call so it is safe to invoke from any
    thread; LangGraph may dispatch tool calls off the FastAPI request thread, and SQLite
    connections are not safe to share across threads.
    """
    # 每次调用新建独立数据库会话，解决SQLite跨线程连接不安全问题
    with SessionLocal() as db:
        conditions = []
        if keyword:
            conditions.append(Opinion.title.ilike(f"%{keyword}%"))
        total = db.scalar(select(func.count(Opinion.id)).where(*conditions)) or 0
        if keyword and total == 0:
            return f"未在数据库中检索到标题包含“{keyword}”的舆情，请换用更短或更常见的关键词重新检索。"
        high = db.scalar(select(func.count(Opinion.id)).where(*conditions, Opinion.risk_score >= 70)) or 0
        matches = db.scalars(
            select(Opinion)
            .where(*conditions)
            .order_by(desc(Opinion.risk_score), desc(Opinion.published_at))
            .limit(5)
        ).all()
        details = "\n\n".join(_format_opinion(item) for item in matches)

    if keyword:
        header = f"匹配舆情 {total} 条，其中高风险（风险分≥70）{high} 条。"
        return f"{header}\n\n检索到的舆情详情：\n\n{details or '无'}"
    header = f"数据库共有舆情 {total} 条，其中高风险（风险分≥70）{high} 条。"
    return f"{header}\n\n当前最高风险记录：\n\n{details or '无'}"


def generate_briefing(question: str, keyword: str = "") -> str:
    """Run a tool-using LangChain analyst grounded by the local opinion database.

    When ``keyword`` matches a specific opinion title or phrase, the agent focuses its
    analysis on the retrieved records instead of the overall dataset.
    """

    @tool
    def search_public_opinion(search_keyword: str = "") -> str:
        """按标题关键词检索舆情数据库，返回匹配数量、风险统计以及每条舆情的摘要、危机信号和已有建议。"""
        # 外部传入的keyword优先级高于模型自行生成的检索词，保证精准定位指定舆情
        return database_snapshot(keyword or search_keyword)

    agent = create_agent(
        model=get_chat_model(),
        tools=[search_public_opinion],
        system_prompt=(
            "你是企业出海舆情风险智能体。必须先调用数据库查询工具，再基于工具返回的真实数据回答，不得编造事实。"
            "如果用户提供了具体的舆情标题或关键词，应优先针对检索到的舆情逐条分析：事件概述、情感与风险判断、"
            "潜在影响、应对建议；如果工具提示未检索到匹配舆情，需明确告知用户并建议更换关键词。"
            "如果没有提供具体标题，则基于当前整体高风险舆情输出：态势判断、重点风险、建议动作、需进一步核验事项。"
            "应对建议只写可执行动作，不要对舆情做正面/负面/中性定性。"
        ),
    )
    user_message = (
        f'用户提供的检索标题/关键词："{keyword}"。请调用数据库查询工具进行检索，并基于检索结果回答：\n{question}'
        if keyword
        else question
    )
    result = agent.invoke({"messages": [{"role": "user", "content": user_message}]})
    return str(result["messages"][-1].content)


def rule_based_alert_briefing(name: str, threshold: float, alerted: list[Opinion]) -> str:
    """Deterministic fallback used when DeepSeek is unavailable or fails."""
    """规则引擎兜底生成预警简报，大模型调用失败时降级使用"""
    categories = sorted({item.risk_category for item in alerted if item.risk_category})
    signals = [item.crisis_signal for item in alerted if item.crisis_signal][:3]
    actions = [
        sanitize_recommendation(item.recommendation)
        for item in alerted
        if item.recommendation
    ][:2]
    top = alerted[0]
    parts = [
        f"「{name}」监测到 {len(alerted)} 条风险分≥{threshold:.0f} 的预警舆情，"
        f"最高风险分 {top.risk_score:.0f}（{top.risk_category}），涉及风险类别：{'、'.join(categories) or '未分类'}。"
    ]
    if signals:
        parts.append("危机信号：" + "；".join(signals))
    parts.append("应对建议：" + ("；".join(actions) if actions else "核验信息来源，持续跟踪并准备区域化回应。"))
    return " ".join(parts)


def generate_company_alert_briefing(name: str, threshold: float, alerted: list[Opinion]) -> tuple[str, str]:
    """Return (briefing_text, source) for the company's high-risk opinions.

    Tries DeepSeek first for a richer narrative, grounded strictly in the passed-in
    opinions (no extra retrieval, so results always match what the report already
    shows); falls back to a deterministic rule-based summary on any failure so the
    alert panel is never empty when there is something to alert on.
    """
    """企业风险预警简报生成，优先调用DeepSeek，异常自动降级规则版本，返回文案与来源标识"""
    if not alerted:
        return "", "rule"
    context = "\n\n".join(_format_opinion(item) for item in alerted[:6])
    try:
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "你是企业出海风险预警分析师，只依据用户提供的舆情内容研判，不得编造未提及的事实。"
                    "请输出：风险等级判断、核心风险点（1-3条）、潜在影响、应对建议，总字数控制在220字以内，不使用Markdown标题。"
                    "应对建议只写可执行的风险处置动作，不要对舆情做正面/负面/中性定性，不要出现「正面舆情」「负面舆情」等措辞。",
                ),
                ("user", "企业：{name}\n以下是该企业近期触发预警阈值（风险分≥{threshold}）的舆情：\n\n{context}"),
            ]
        )
        chain = prompt | get_chat_model() | StrOutputParser()
        text = chain.invoke({"name": name, "threshold": f"{threshold:.0f}", "context": context}).strip()
        return (text or rule_based_alert_briefing(name, threshold, alerted)), "ai"
    except Exception:
        return rule_based_alert_briefing(name, threshold, alerted), "rule"