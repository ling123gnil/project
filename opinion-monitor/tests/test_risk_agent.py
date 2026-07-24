from sqlalchemy import select

from app.database import SessionLocal
from app.models import Opinion
from app.services.risk_agent import database_snapshot


def test_database_snapshot_reports_no_match_for_unknown_keyword():
    """测试Agent数据库检索工具：传入不存在关键词，返回未检索到提示文案"""
    result = database_snapshot("zzz_definitely_not_a_real_opinion_zzz")
    assert "未在数据库中检索到" in result


def test_database_snapshot_finds_matching_title_and_details():
    """测试关键词模糊匹配标题可命中对应舆情，并返回单条详情文本"""
    with SessionLocal() as db:
        opinion = db.scalars(select(Opinion)).first()
    assert opinion is not None
    keyword = opinion.title.split()[0]
    result = database_snapshot(keyword)
    assert "匹配舆情" in result
    assert "检索到的舆情详情" in result


def test_database_snapshot_without_keyword_uses_overall_stats():
    """测试空关键词时返回全局统计数据与库内最高风险单条记录"""
    result = database_snapshot("")
    assert "数据库共有舆情" in result
    assert "当前最高风险记录" in result