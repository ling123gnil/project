from app.services.data_pipeline import canonical_url, clean_record, external_id, rule_analysis
from app.services.llm import parse_json_response


def test_clean_record_and_deduplication_key():
    """测试记录清洗逻辑、URL标准化、去重ID生成、风险类别自动归类"""
    record = clean_record(
        {
            "title": "  Company faces privacy investigation  ",
            "url": "HTTPS://Example.com/news/1?utm_source=x",
            "sourcecountry": "United States",
            "language": "English",
            "seendate": "20260714T010000Z",
        }
    )
    assert record is not None
    # 协议域名小写、去除追踪参数
    assert record["url"] == "https://example.com/news/1"
    # 校验去重指纹ID一致
    assert record["external_id"] == external_id(record["url"], record["title"])
    # 关键词命中自动归类为数据隐私
    assert record["risk_category"] == "数据隐私"


def test_china_source_is_filtered():
    """测试来源为中国的记录直接被过滤丢弃"""
    assert clean_record({"title": "News", "url": "https://example.com/a", "sourcecountry": "China"}) is None


def test_rule_score_is_bounded():
    """测试规则引擎风险分数被约束在0~100区间，高危关键词得分≥50"""
    result = rule_analysis("cyberattack data breach privacy crisis investigation")
    assert 0 <= result["risk_score"] <= 100
    assert result["risk_score"] >= 50


def test_parse_deepseek_json_with_fence():
    """测试兼容解析被```markdown代码块包裹的LLM返回JSON"""
    content = """```json
{"chinese_summary":"摘要","language":"English","sentiment":"negative",
"risk_category":"数据隐私","risk_score":88,"crisis_signal":"泄露",
"recommendation":"核验并响应","entities":["Example"]}
```"""
    parsed = parse_json_response(content)
    assert parsed["risk_score"] == 88
    assert parsed["entities"] == ["Example"]


def test_canonical_url_drops_tracking_query():
    """测试URL归一化自动移除utm追踪参数、锚点，域名协议统一小写"""
    assert canonical_url("https://EXAMPLE.com/a/?utm=x#top") == "https://example.com/a"