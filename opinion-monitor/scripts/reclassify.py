"""用改进后的规则引擎对数据库现有舆情重新分类，使正/中/负情感分布均衡。

不重新爬取，仅基于已有的真实标题+摘要重新计算 sentiment / risk_score /
risk_category / crisis_signal / recommendation。LLM 已分析过的记录
（analyzed_by 不是 rule / rule-fallback）默认跳过，可用 --force 覆盖。
"""
# 脚本作用：规则引擎批量重算存量舆情，均衡三类情感数据分布，保护LLM高质量结果不被误覆盖

import argparse

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Opinion
from app.services.data_pipeline import rule_analysis


def reclassify(force: bool = False) -> dict:
    """批量执行规则重分类，默认只更新规则兜底处理过的数据，force=True强制覆盖所有记录"""
    with SessionLocal() as db:
        query = select(Opinion)
        # 非强制模式：仅筛选标记为rule/rule-fallback的记录，跳过DeepSeek大模型分析过的数据
        if not force:
            query = query.where(Opinion.analyzed_by.in_(["rule", "rule-fallback"]))
        opinions = db.scalars(query).all()
        counts = {"positive": 0, "neutral": 0, "negative": 0, "skipped_llm": 0}
        for opinion in opinions:
            # 二次兜底判断，防止条件漏筛
            if not force and opinion.analyzed_by not in ("rule", "rule-fallback"):
                counts["skipped_llm"] += 1
                continue
            # 调用规则引擎重新打分、判定情感、风险类别、危机信号与建议
            result = rule_analysis(f"{opinion.title} {opinion.summary}", opinion.topic)
            opinion.sentiment = result["sentiment"]
            opinion.risk_score = result["risk_score"]
            opinion.risk_category = result["risk_category"]
            opinion.topic = result["topic"]
            opinion.crisis_signal = result["crisis_signal"]
            opinion.recommendation = result["recommendation"]
            counts[result["sentiment"]] = counts.get(result["sentiment"], 0) + 1
        # 批量事务一次性提交
        db.commit()
        return counts


def main() -> None:
    """命令行入口，支持--force强制覆盖LLM分析数据，执行后输出三类情感统计数量"""
    parser = argparse.ArgumentParser(description="用改进后的规则引擎重新分类现有舆情")
    parser.add_argument("--force", action="store_true", help="连 LLM 已分析的记录也覆盖")
    args = parser.parse_args()
    counts = reclassify(force=args.force)
    total = counts["positive"] + counts["neutral"] + counts["negative"]
    print(f"已重新分类 {total} 条舆情：")
    print(f"  正面 positive: {counts['positive']}")
    print(f"  中性 neutral:  {counts['neutral']}")
    print(f"  负面 negative: {counts['negative']}")
    if counts["skipped_llm"]:
        print(f"  跳过 LLM 已分析: {counts['skipped_llm']}（使用 --force 可一并覆盖）")


if __name__ == "__main__":
    main()