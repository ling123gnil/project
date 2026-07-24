import csv
import hashlib
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Opinion

# 六大风险议题关键词词库，用于规则自动归类风险类别
RISK_TERMS = {
    "合规监管": ("regulation", "regulatory", "sanction", "antitrust", "ban", "compliance", "fine"),
    "产品安全": ("recall", "defect", "safety", "injury", "explosion", "unsafe"),
    "劳工人权": ("labor", "worker", "strike", "human rights", "forced labour", "protest"),
    "数据隐私": ("privacy", "data breach", "cyberattack", "hack", "surveillance", "security"),
    "地缘政治": ("tariff", "trade war", "geopolitical", "export control", "blacklist"),
    "品牌声誉": ("boycott", "controversy", "backlash", "misleading", "fraud", "scandal"),
}
# 负面情绪关键词库，用于风险分加权上涨
NEGATIVE_TERMS = (
    "crisis", "risk", "warn", "lawsuit", "investigation", "accused", "concern",
    "decline", "loss", "illegal", "criticism", "threat", "dispute", "violation",
    "miss", "fall", "plunge", "downgrade", "bearish", "sell", "drop", "cut",
    "weak", "bankruptcy", "collapse", "fired", "probe", "sued", "charge",
    "antitrust", "recall", "defect", "hack", "breach", "fraud", "scandal",
    "down", "red", "bloodbath", "slump", "tumble", "crash", "halt", "suspend",
)
# 正面情绪关键词库，用于风险分扣减下调
POSITIVE_TERMS = (
    "beat", "surge", "record", "profit", "growth", "upgrade", "bullish",
    "outperform", "rally", "jump", "gain", "rise", "boost", "strong",
    "exceed", "top", "winner", "rebound", "soar", "buy", "hold", "gain",
    "high", "pop", "soar", "skyrocket", "breakthrough", "innovate", "win",
    "lead", "dominate", "expand", "launch", "partner", "approve", "clear",
    "up", "green", "boom", "thrive", "robust", "solid", "raise", "hike",
    "bull", "overweight", "accumulate", "outlook", "opportunity", "milestone",
)


def canonical_url(url: str) -> str:
    """URL标准化：协议、域名小写，去除路径末尾斜杠、追踪参数、锚点，用于去重判定"""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


def external_id(url: str, title: str) -> str:
    """生成全局唯一指纹ID：优先归一化标题哈希，避免同一新闻不同链接被判定为多条重复数据"""
    normalized_title = re.sub(r"\s+", " ", title.strip().lower())
    raw = normalized_title or canonical_url(url)
    # SHA256取前32位作为入库唯一索引
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def infer_topic(text: str) -> str:
    """根据文本命中风险词数量自动匹配六大风险议题，无匹配则归类为「市场与经营」"""
    lowered = text.lower()
    scores = {name: sum(term in lowered for term in terms) for name, terms in RISK_TERMS.items()}
    topic, score = max(scores.items(), key=lambda item: item[1])
    return topic if score else "市场与经营"


def rule_analysis(text: str, topic: str | None = None) -> dict:
    """规则引擎核心算法：关键词打分、风险类别判定、情感三分类、危机信号与处置建议生成"""
    lowered = text.lower()
    negative_hits = sum(term in lowered for term in NEGATIVE_TERMS)
    positive_hits = sum(term in lowered for term in POSITIVE_TERMS)
    category = topic or infer_topic(text)
    category_hits = sum(term in lowered for term in RISK_TERMS.get(category, ()))

    # 风险分数计算公式：基础分25 + 负面词加分 + 风险类别词加分 - 正面词减分，约束区间8~95
    raw_score = 25 + negative_hits * 14 + category_hits * 10 - positive_hits * 4
    score = max(8, min(95, raw_score))
    # 无任何关键词命中保底12分
    if negative_hits == 0 and category_hits == 0 and positive_hits == 0:
        score = 12

    # 情感判定规则：风险分≥50强制负面；正负词数量对比判定中性/正面
    if score >= 50 or negative_hits > positive_hits:
        sentiment = "negative"
    elif positive_hits > negative_hits and positive_hits > 0:
        sentiment = "positive"
    else:
        sentiment = "neutral"

    is_risky = score >= 50
    return {
        "topic": category,
        "sentiment": sentiment,
        "risk_score": float(score),
        "risk_category": category,
        "crisis_signal": f"规则引擎发现 {negative_hits + category_hits} 个风险词" if is_risky else "",
        # 建议文案只保留可执行动作，剔除情感定性描述，避免和高风险+正面舆情逻辑冲突
        "recommendation": (
            "核验信息来源，持续跟踪并准备区域化回应。"
            if is_risky
            else "持续监测舆情动态，保持信息渠道畅通。"
        ),
    }


# 需要过滤的情感定性冗余文案列表
_SENTIMENT_QUALIFIERS = ("正面舆情", "负面舆情", "中性舆情", "正面报道", "负面报道")


def sanitize_recommendation(text: str | None, *, risky: bool = True) -> str:
    """清洗研判建议字段：剔除带有正面/负面定性的文字，统一替换为标准化行动话术"""
    value = (text or "").strip()
    if not value or any(marker in value for marker in _SENTIMENT_QUALIFIERS):
        return (
            "核验信息来源，持续跟踪并准备区域化回应。"
            if risky
            else "持续监测舆情动态，保持信息渠道畅通。"
        )
    return value


def parse_datetime(value: str) -> datetime:
    """多格式日期兼容解析：RSS标准格式、ISO格式、RFC邮件日期格式，解析失败返回当前UTC时间"""
    value = (value or "").strip()
    # 优先尝试三种常用日期格式
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    # 兜底解析RSS pubDate标准格式
    try:
        return parsedate_to_datetime(value).replace(tzinfo=None)
    except (TypeError, ValueError):
        pass
    return datetime.utcnow()


def clean_record(record: dict) -> dict | None:
    """单条原始记录清洗过滤：字段归一、来源国家过滤、规则打分、长度截断，不符合条件直接丢弃"""
    title = re.sub(r"\s+", " ", str(record.get("title", "")).strip())
    url = canonical_url(str(record.get("url", "")))
    # 兼容两种不同CSV字段名 source_country / sourcecountry
    country = str(record.get("source_country") or record.get("sourcecountry") or "Unknown").strip()
    # 标题、链接为空 或 来源为中国直接过滤，不入库
    if not title or not url or country.lower() in {"china", "中国"}:
        return None
    # 标题+摘要送入规则引擎分析
    analysis = rule_analysis(f"{title} {record.get('summary', '')}")
    return {
        "external_id": external_id(url, title),
        "title": title,
        "summary": re.sub(r"\s+", " ", str(record.get("summary", "")).strip()),
        "url": url,
        # 来源字段兼容多key，兜底从域名提取
        "source": str(record.get("source") or record.get("domain") or urlsplit(url).netloc)[:255],
        "company": str(record.get("company") or "")[:80],
        "source_country": country[:80],
        "language": str(record.get("language") or "unknown")[:32],
        "published_at": parse_datetime(str(record.get("published_at") or record.get("seendate") or "")),
        **analysis,
    }


def import_records(db: Session, records: list[dict]) -> tuple[int, int]:
    """批量导入数据库：先查询已存在external_id集合做内存去重，事务批量提交，返回新增条数、跳过条数"""
    existing = set(db.scalars(select(Opinion.external_id)).all())
    added = skipped = 0
    for raw in records:
        item = clean_record(raw)
        # 清洗不合格 或 已存在指纹ID则跳过
        if not item or item["external_id"] in existing:
            skipped += 1
            continue
        db.add(Opinion(**item))
        existing.add(item["external_id"])
        added += 1
    db.commit()
    return added, skipped


def load_csv(path: str | Path) -> list[dict]:
    """读取CSV初始数据集，返回字典列表，兼容UTF-8带BOM编码"""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: str | Path, records: list[dict]) -> None:
    """导出清洗后合规数据为CSV，只保留指定字段，自动创建父目录，忽略多余字段"""
    fields = ["external_id", "title", "summary", "url", "source", "company", "source_country", "language",
              "published_at", "topic", "sentiment", "risk_score", "risk_category",
              "crisis_signal", "recommendation"]
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for raw in records:
            item = clean_record(raw)
            if item:
                writer.writerow(item)