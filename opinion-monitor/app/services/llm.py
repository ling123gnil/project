import json
import re
from typing import Any

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from app.config import get_settings

# 大模型系统提示词：限定角色、固定返回JSON结构、约束建议文案禁止情感定性
SYSTEM_PROMPT = """你是跨国企业全球舆情风险分析专家。只根据输入新闻判断，不补充未经证实的事实。
必须返回一个 JSON 对象，字段为：
chinese_summary(中文摘要), language(语言), sentiment(positive/neutral/negative),
risk_category(合规监管/产品安全/劳工人权/数据隐私/地缘政治/品牌声誉/市场与经营),
risk_score(0到100数字), crisis_signal(危机信号), recommendation(具体应对建议),
entities(企业、组织、国家名称数组)。不要输出 Markdown。
注意：sentiment 单独承担情感判断；recommendation 只写可执行的应对动作（如核验来源、跟踪进展、准备回应），
不要对舆情做正面/负面/中性定性，不要出现「正面舆情」「负面舆情」等措辞。"""


def get_chat_model() -> ChatOpenAI:
    """初始化兼容OpenAI协议的DeepSeek模型实例，无密钥直接抛出运行时异常"""
    settings = get_settings()
    if not settings.deepseek_api_key:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY")
    return ChatOpenAI(
        model=settings.deepseek_model,
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        temperature=settings.deepseek_temperature,
        max_tokens=settings.deepseek_max_tokens,
        timeout=settings.deepseek_timeout,
        max_retries=2,  # 接口调用失败自动重试2次
    )


def parse_json_response(content: str) -> dict[str, Any]:
    """清洗模型返回内容，兼容```json代码块包裹，校验必填字段并做数据兜底修复"""
    text = content.strip()
    # 正则提取markdown代码块内JSON
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    # 没有代码块则直接抓取大括号包裹内容
    elif not text.startswith("{"):
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            text = match.group(0)
    data = json.loads(text)

    # 强制校验所有必填字段完整性
    required = {"chinese_summary", "language", "sentiment", "risk_category", "risk_score",
                "crisis_signal", "recommendation", "entities"}
    missing = required - data.keys()
    if missing:
        raise ValueError(f"模型响应缺少字段: {', '.join(sorted(missing))}")

    # 数值边界约束 0-100
    data["risk_score"] = max(0.0, min(100.0, float(data["risk_score"])))
    # 情感标签非法值兜底为中性
    if data["sentiment"] not in {"positive", "neutral", "negative"}:
        data["sentiment"] = "neutral"
    # 实体数组非列表类型强制转为空数组
    if not isinstance(data["entities"], list):
        data["entities"] = []
    return data


def analyze_text(title: str, summary: str = "", source_country: str = "") -> dict[str, Any]:
    """单条舆情调用DeepSeek大模型完整分析链路：提示词编排→模型调用→结果清洗解析"""
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            ("user", "来源国家：{country}\n标题：{title}\n摘要：{summary}"),
        ]
    )
    # LangChain链式调用：提示词 -> LLM -> 字符串输出
    chain = prompt | get_chat_model() | StrOutputParser()
    raw_result = chain.invoke({"country": source_country, "title": title, "summary": summary})
    return parse_json_response(raw_result)