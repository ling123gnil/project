from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Opinion
from app.services.alerts import trigger_alerts


def test_system_alert_is_deduplicated():
    """单元测试：验证同一条舆情重复调用预警函数不会重复插入记录，依靠Alert表(opinion_id+channel)联合唯一约束去重"""
    # 创建内存SQLite临时数据库
    engine = create_engine("sqlite://")
    # 自动建表
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        # 构造一条高分高危测试舆情
        opinion = Opinion(
            external_id="test-high-risk",
            title="Company faces major recall investigation",
            url="https://example.com/risk",
            source="example.com",
            source_country="United States",
            language="English",
            published_at=datetime.utcnow(),
            risk_score=88,
            risk_category="产品安全",
            recommendation="立即核查",
        )
        db.add(opinion)
        db.commit()
        db.refresh(opinion)
        # 连续两次触发预警推送函数
        first = trigger_alerts(db, opinion)
        second = trigger_alerts(db, opinion)
    # 断言两次返回是同一条数据库记录，证明已做重复拦截
    assert len(first) == 1
    assert first[0].id == second[0].id