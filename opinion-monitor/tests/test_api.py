from fastapi.testclient import TestClient

from app.main import app


def test_dashboard_and_health():
    """测试首页模板渲染正常 + 健康检查接口可正常返回数据总量"""
    with TestClient(app) as client:
        page = client.get("/")
        health = client.get("/api/health")
    assert page.status_code == 200
    assert "全球舆情态势" in page.text
    assert health.status_code == 200
    assert health.json()["records"] >= 500


def test_opinion_filters_and_stats():
    """测试舆情分页筛选接口、大盘统计接口返回结构与数据量合规"""
    with TestClient(app) as client:
        opinions = client.get("/api/opinions", params={"page_size": 5, "min_risk": 50})
        stats = client.get("/api/stats")
    assert opinions.status_code == 200
    assert len(opinions.json()["items"]) <= 5
    assert stats.json()["summary"]["total"] >= 500
    assert len(stats.json()["categories"]) > 1


def test_rule_batch_analysis_does_not_need_key():
    """验证关闭LLM后纯规则批量分析无需DeepSeek密钥，可正常执行兜底分析"""
    with TestClient(app) as client:
        response = client.post("/api/analysis/batch", params={"limit": 1, "use_llm": "false"})
    assert response.status_code == 200
    assert response.json()["analyzed"] == 1


def test_company_list_and_report():
    """测试企业下拉列表接口、存在企业完整报告、不存在企业空报告返回逻辑"""
    with TestClient(app) as client:
        names = client.get("/api/company/list")
        assert names.status_code == 200
        assert len(names.json()) > 10
        company = names.json()[0]
        report = client.post("/api/company/report", json={"name": company})
        missing = client.post("/api/company/report", json={"name": "不存在的企业名称ZZZ"})
    assert report.status_code == 200
    body = report.json()
    assert body["found"] is True
    assert body["company"]["name"] == company
    assert body["overview"]["total"] > 0
    assert "sentiment" in body and "risk" in body and "keywords" in body and "trend" in body
    assert "alerts" in body and "briefing" in body["alerts"]
    assert missing.status_code == 200
    assert missing.json()["found"] is False


def test_company_excel_export():
    """测试企业分析报告Excel导出接口，校验返回文件MIME类型正确"""
    with TestClient(app) as client:
        names = client.get("/api/company/list").json()
        response = client.get("/api/company/export.xlsx", params={"name": names[0]})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")