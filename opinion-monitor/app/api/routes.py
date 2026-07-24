import io
from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Alert, Opinion
from app.schemas import AgentRequest, CompanyRequest, OpinionOut, OpinionPage, SettingsUpdate
from app.services.alerts import trigger_alerts
from app.services.analysis import analyze_batch, analyze_opinion
from app.services.company_report import build_report
from app.services.risk_agent import generate_briefing
from app.config import ADJUSTABLE_FIELDS, get_settings, update_settings

router = APIRouter(prefix="/api")


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    return {"status": "ok", "records": db.scalar(select(func.count(Opinion.id))) or 0}


@router.get("/opinions", response_model=OpinionPage)
def list_opinions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str = "",
    company: str = "",
    language: str = "",
    sentiment: str = "",
    category: str = "",
    min_risk: float = Query(0, ge=0, le=100),
    db: Session = Depends(get_db),
) -> OpinionPage:
    conditions = [Opinion.risk_score >= min_risk]
    if keyword:
        conditions.append(or_(Opinion.title.ilike(f"%{keyword}%"), Opinion.summary.ilike(f"%{keyword}%")))
    if company:
        conditions.append(Opinion.company == company)
    if language:
        conditions.append(Opinion.language == language)
    if sentiment:
        conditions.append(Opinion.sentiment == sentiment)
    if category:
        conditions.append(Opinion.risk_category == category)
    total = db.scalar(select(func.count(Opinion.id)).where(*conditions)) or 0
    items = db.scalars(
        select(Opinion)
        .where(*conditions)
        .order_by(desc(Opinion.risk_score), desc(Opinion.published_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return OpinionPage(total=total, page=page, page_size=page_size, items=items)


@router.get("/opinions/{opinion_id}", response_model=OpinionOut)
def get_opinion(opinion_id: int, db: Session = Depends(get_db)) -> Opinion:
    opinion = db.get(Opinion, opinion_id)
    if not opinion:
        raise HTTPException(404, "舆情记录不存在")
    return opinion


@router.post("/opinions/{opinion_id}/analyze", response_model=OpinionOut)
def run_analysis(opinion_id: int, use_llm: bool = True, db: Session = Depends(get_db)) -> Opinion:
    opinion = db.get(Opinion, opinion_id)
    if not opinion:
        raise HTTPException(404, "舆情记录不存在")
    try:
        result = analyze_opinion(db, opinion, use_llm=use_llm)
        trigger_alerts(db, result)
        return result
    except Exception as exc:
        raise HTTPException(502, f"模型分析失败：{exc}") from exc


@router.post("/analysis/batch")
def run_batch(limit: int = Query(20, ge=1, le=100), use_llm: bool = True, db: Session = Depends(get_db)) -> dict:
    try:
        opinions = analyze_batch(db, limit, use_llm=use_llm)
        alert_count = sum(len(trigger_alerts(db, item)) for item in opinions)
        return {"analyzed": len(opinions), "alerts": alert_count, "ids": [item.id for item in opinions]}
    except Exception as exc:
        raise HTTPException(502, f"批量分析失败：{exc}") from exc


@router.get("/stats")
def stats(db: Session = Depends(get_db)) -> dict:
    total = db.scalar(select(func.count(Opinion.id))) or 0
    high_risk = db.scalar(select(func.count(Opinion.id)).where(Opinion.risk_score >= 70)) or 0
    negative = db.scalar(select(func.count(Opinion.id)).where(Opinion.sentiment == "negative")) or 0
    companies = db.scalar(select(func.count(func.distinct(Opinion.company))).where(Opinion.company != "")) or 0

    def grouped(column, limit: int = 12, exclude_blank: bool = False) -> list[dict]:
        query = select(column, func.count(Opinion.id)).group_by(column).order_by(desc(func.count(Opinion.id))).limit(limit)
        if exclude_blank:
            query = query.where(column != "")
        rows = db.execute(query).all()
        return [{"name": str(name or "Unknown"), "value": count} for name, count in rows]

    since = datetime.utcnow() - timedelta(days=30)
    trend_rows = db.execute(
        select(func.date(Opinion.published_at), func.count(Opinion.id), func.avg(Opinion.risk_score))
        .where(Opinion.published_at >= since)
        .group_by(func.date(Opinion.published_at))
        .order_by(func.date(Opinion.published_at))
    ).all()
    trend = [{"date": day, "count": count, "risk": round(float(avg or 0), 1)} for day, count, avg in trend_rows]
    recent = trend[-7:]
    base_risk = recent[-1]["risk"] if recent else 0
    risk_slope = (recent[-1]["risk"] - recent[0]["risk"]) / max(1, len(recent) - 1) if recent else 0
    base_count = sum(item["count"] for item in recent) / max(1, len(recent))
    last_day = (
        datetime.strptime(recent[-1]["date"], "%Y-%m-%d") if recent
        else datetime.utcnow()
    )
    forecast = [
        {
            "date": (last_day + timedelta(days=offset)).strftime("%Y-%m-%d"),
            "count": round(base_count),
            "risk": round(max(0, min(100, base_risk + risk_slope * offset)), 1),
        }
        for offset in range(1, 8)
    ]
    return {
        "summary": {"total": total, "high_risk": high_risk, "negative": negative, "companies": companies},
        "companies": grouped(Opinion.company, 10, exclude_blank=True),
        "languages": grouped(Opinion.language, 10),
        "sentiments": grouped(Opinion.sentiment, 5),
        "categories": grouped(Opinion.risk_category, 8),
        "trend": trend,
        "forecast": forecast,
    }


@router.get("/filters")
def filters(db: Session = Depends(get_db)) -> dict:
    return {
        "countries": db.scalars(select(Opinion.source_country).distinct().order_by(Opinion.source_country)).all(),
        "languages": db.scalars(select(Opinion.language).distinct().order_by(Opinion.language)).all(),
        "categories": db.scalars(select(Opinion.risk_category).distinct().order_by(Opinion.risk_category)).all(),
    }


@router.get("/company/list")
def company_list(db: Session = Depends(get_db)) -> list[str]:
    names = db.scalars(
        select(Opinion.company).where(Opinion.company != "").distinct().order_by(Opinion.company)
    ).all()
    return list(names)


@router.get("/alerts")
def list_alerts(limit: int = Query(30, ge=1, le=100), db: Session = Depends(get_db)) -> list[dict]:
    alerts = db.scalars(select(Alert).order_by(desc(Alert.created_at)).limit(limit)).all()
    return [
        {
            "id": item.id, "opinion_id": item.opinion_id, "level": item.level,
            "channel": item.channel, "status": item.status, "message": item.message,
            "created_at": item.created_at,
        }
        for item in alerts
    ]


@router.post("/agent/briefing")
def briefing(payload: AgentRequest) -> dict:
    try:
        return {"answer": generate_briefing(payload.question, payload.keyword)}
    except Exception as exc:
        raise HTTPException(503, f"智能体暂不可用：{exc}") from exc


@router.post("/company/report")
def company_report(payload: CompanyRequest, db: Session = Depends(get_db)) -> dict:
    return build_report(db, payload.name)


@router.get("/company/export.xlsx")
def company_export_excel(
    name: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    from openpyxl import Workbook

    report = build_report(db, name)
    workbook = Workbook()
    overview_sheet = workbook.active
    overview_sheet.title = "企业概览"
    overview_sheet.append(["企业名称", "生成时间"])
    overview_sheet.append([name, report.get("generated_at", "")])
    overview_sheet.append([])
    overview_sheet.append(["舆情摘要"])
    overview_sheet.append([report.get("summary_text", "")])

    if report.get("found"):
        overview_sheet.append([])
        overview_sheet.append(["总条数", "平均风险分", "风险舆情等级", "主要情感", "主要风险类别"])
        overview_sheet.append([
            report["overview"]["total"],
            report["risk"]["average_score"],
            report["risk"]["level"],
            report["sentiment"]["dominant_label"],
            report["risk"]["top_category"],
        ])

        alerts = report.get("alerts", {})
        alert_sheet = workbook.create_sheet("风险预警")
        alert_sheet.append(["预警等级", alerts.get("level_label", "")])
        alert_sheet.append(["预警条数", alerts.get("count", 0)])
        alert_sheet.append(["AI/规则简报", alerts.get("briefing", "")])
        alert_sheet.append([])
        alert_sheet.append(["标题", "风险分", "风险类别", "危机信号", "应对建议", "发布时间"])
        for item in alerts.get("items", []):
            alert_sheet.append([
                item["title"], item["risk_score"], item["risk_category"],
                item["crisis_signal"], item["recommendation"], item["published_at"],
            ])

        keyword_sheet = workbook.create_sheet("关键词")
        keyword_sheet.append(["关键词", "出现次数"])
        for item in report.get("keywords", []):
            keyword_sheet.append([item["word"], item["count"]])

        trend_sheet = workbook.create_sheet("趋势")
        trend_sheet.append(["日期", "数量", "平均风险分"])
        for item in report.get("trend", []):
            trend_sheet.append([item["date"], item["count"], item["risk"]])

        detail_sheet = workbook.create_sheet("舆情明细")
        detail_sheet.append(["标题", "来源", "国家/地区", "情感", "风险分", "风险类别", "发布时间", "链接"])
        for item in report.get("top_opinions", []):
            detail_sheet.append([
                item["title"], item["source"], item["source_country"], item["sentiment"],
                item["risk_score"], item["risk_category"], item["published_at"], item["url"],
            ])

    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    filename = quote(f"{name}_企业舆情分析报告.xlsx")
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.get("/settings")
def get_runtime_settings() -> dict:
    """返回当前可调系统参数及 DeepSeek 是否就绪。"""
    settings = get_settings()
    return {
        "adjustable": {field: getattr(settings, field) for field in ADJUSTABLE_FIELDS},
        "deepseek": {
            "configured": bool(settings.deepseek_api_key),
            "model": settings.deepseek_model,
            "base_url": settings.deepseek_base_url,
        },
        "adjustable_fields": sorted(ADJUSTABLE_FIELDS),
    }


@router.post("/settings")
def patch_runtime_settings(payload: SettingsUpdate) -> dict:
    """热更新运行时参数，仅内存生效，无需重启服务。"""
    patch = payload.model_dump(exclude_none=True)
    if not patch:
        raise HTTPException(400, "未提供可更新字段")
    settings = update_settings(patch)
    return {"status": "ok", "adjustable": {field: getattr(settings, field) for field in ADJUSTABLE_FIELDS}}


@router.get("/help/faq")
def help_faq() -> dict:
    """返回常见问题与系统使用说明，供前端帮助与支持界面渲染。"""
    faqs = [
        {
            "q": "如何配置 DeepSeek 大模型？",
            "a": "在项目根目录的 .env 文件中填写 DEEPSEEK_API_KEY、DEEPSEEK_BASE_URL、DEEPSEEK_MODEL 三项。"
                 "DEEPSEEK_BASE_URL 必须填写到 OpenAI 兼容 API 根路径，LangChain 会自动追加 /chat/completions。"
                 "密钥不会写入数据库、日志或版本库。未配置密钥时系统自动降级为规则引擎。",
        },
        {
            "q": "DeepSeek 的温度（temperature）参数有什么作用？该如何调节？",
            "a": "temperature 控制 LLM 输出的随机性，取值范围 0~2：0~0.3 适合风险评分、结构化 JSON 等需要稳定可复现的场景（默认 0.1）；"
                 "0.4~0.8 适合摘要、应对建议等需要少量发挥；0.9~1.5 适合多角度推演；大于 1.5 发散性强，可能影响 JSON 解析，慎用。"
                 "可在“系统设置”面板拖动滑块实时调节，立即生效，无需重启服务。",
        },
        {
            "q": "未配置 API Key 时还能用吗？",
            "a": "可以。系统会自动走“规则引擎”降级路径，依据关键词与风险词表给出可解释的情感、风险类别和风险分，"
                 "完整流程均可验证；配置 Key 后再次运行“智能分析”即可获得大模型深度研判结果。",
        },
        {
            "q": "“运行智能分析”按钮做了什么？",
            "a": "该按钮调用 /api/analysis/batch 接口，从数据库中选取尚未被 LLM 分析过的高风险舆情（默认 10 条），"
                 "调用 DeepSeek 重新生成中文摘要、情感、风险类别、0-100 风险分、危机信号与应对建议，并写回数据库、触发预警。",
        },
        {
            "q": "企业分析报告可以导出和分享吗？",
            "a": "可以。企业分析结果页提供三个按钮：导出 Excel（含概览/风险预警/关键词/趋势/明细五个工作表）、"
                 "导出 PDF（浏览器打印对话框可直接保存为 PDF）、分享到微博（自动拼接摘要文案并跳转到微博分享页）。",
        },
        {
            "q": "单条舆情详情可以分享吗？",
            "a": "可以。点击舆情监控表格中的任意一行打开详情弹窗，底部“分享到微博”按钮会把该条舆情的标题、风险分、"
                 "危机信号与原文链接自动拼接成微博文案并跳转到微博分享页。",
        },
        {
            "q": "预警阈值如何修改？",
            "a": "在“系统设置”面板修改“高风险预警阈值（0-100）”，点击保存即生效；超过该阈值的新分析结果会触发站内告警，"
                 "若在 .env 中配置了 SMTP 或 Webhook，还会同步推送邮件/第三方渠道告警。",
        },
        {
            "q": "数据来源是否真实？",
            "a": "所有舆情均来自 Seeking Alpha 等公开 RSS，标题、链接、发布时间均来自源站，可点击“查看原始报道”溯源；"
                 "模型生成结论与事实来源严格分离，不会把生成内容伪装成采集数据。",
        },
        {
            "q": "如何重新采集数据？",
            "a": "执行 `python -m scripts.collect_overseas_news --minimum 500` 抓取最新报道，"
                 "再执行 `python -m scripts.init_db` 重建数据库索引。COMPANIES 字典维护了 ticker 到企业名的映射。",
        },
        {
            "q": "企业分析里的“风险预警”是怎么生成的？",
            "a": "点击“分析”后，系统会从检索到的舆情中筛选风险分≥预警阈值（默认 70，可在系统设置调整）的记录，"
                 "直接在报告内展示预警等级、命中条数与危机信号/应对建议；若已配置 DEEPSEEK_API_KEY，"
                 "还会基于这些预警舆情生成一段 AI 研判简报，未配置或调用失败时自动降级为规则引擎生成的简报，预警与报告不再分离。",
        },
    ]
    guide = [
        {"step": "1", "title": "配置模型", "desc": "在 .env 中填写 DEEPSEEK_API_KEY（可选，未配置则用规则引擎）。"},
        {"step": "2", "title": "初始化数据", "desc": "执行 python -m scripts.init_db 导入真实舆情数据集。"},
        {"step": "3", "title": "启动服务", "desc": "执行 ./run.sh 或 uvicorn app.main:app --reload，访问 http://127.0.0.1:8000。"},
        {"step": "4", "title": "查看态势", "desc": "在“态势总览”查看总量、高风险、情感分布、风险议题构成与未来 7 日预测。"},
        {"step": "5", "title": "运行智能分析", "desc": "点击右上角“运行智能分析”对高风险舆情调用 DeepSeek 重新研判。"},
        {"step": "6", "title": "企业分析与预警", "desc": "在“企业分析”输入企业名称（如 Alibaba/Tesla/BYD）点击分析，报告内会直接给出风险预警、情感极性、关键词、趋势并可导出。"},
        {"step": "7", "title": "调节参数", "desc": "在“系统设置”调节温度、最大 token、超时、预警阈值，立即生效。"},
    ]
    return {"faq": faqs, "guide": guide}


@router.get("/share/weibo")
def share_weibo(opinion_id: int, db: Session = Depends(get_db)) -> dict:
    """根据舆情 ID 生成微博分享链接，供单条舆情详情页一键分享。"""
    opinion = db.get(Opinion, opinion_id)
    if not opinion:
        raise HTTPException(404, "舆情记录不存在")
    text = (
        f"【全球舆情预警·风险分{int(opinion.risk_score)}】{opinion.title}\n"
        f"类别：{opinion.risk_category or '未分类'} · "
        f"情感：{opinion.sentiment}\n"
        f"危机信号：{opinion.crisis_signal or '暂未发现明确危机信号'}\n"
        f"原文：{opinion.url}"
    )
    share_url = (
        "https://service.weibo.com/share/share.php?"
        f"title={quote(text)}&url={quote(opinion.url)}"
    )
    return {"share_url": share_url, "text": text}
