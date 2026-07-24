# 全球舆情风险管理系统

面向中国企业出海场景的课程实战项目。系统采集真实海外公开新闻，使用规则引擎和 LangChain + DeepSeek 完成多语言舆情分析、风险评分、危机建议与预警，并通过 FastAPI 提供可视化监控平台。

## 已实现功能

- 真实数据集：`data/overseas_public_opinion.csv` 包含 1,058 条去重后的真实企业舆情，每条都标注了所属企业（`company` 字段），覆盖 38 家中国出海企业与全球知名跨国企业，并保留原始 URL 以便溯源。
- 数据处理：来源过滤、标题内容去重（同一事件被多个媒体转载时只保留一条）、时间规范化（含 RFC 822 日期）、风险主题初筛、CSV 与 SQLite 入库。
- 智能分析：DeepSeek 输出中文摘要、情感、风险类别、0–100 分、危机信号、实体和应对建议；未配置密钥时使用可解释规则引擎。
- 企业分析：按企业名称检索该企业全部相关舆情，输出情感极性（正/中/负 + 颜色编码）、平均风险分与情绪强度、关键词提取、近期趋势图和高风险舆情明细；支持导出 Excel 报告、生成可打印 PDF 报告、一键分享到微博。
- LangChain 智能体：支持两种模式——输入具体舆情标题/关键词时，精确检索该条舆情并给出针对性分析；留空时基于全库高风险记录生成管理层危机简报。工具查询使用独立数据库连接，避免多线程下的 SQLite 冲突。
- 可视化：风险趋势、情感分布、来源国家、风险议题、高风险舆情、关键词筛选和详情。
- 预警：阈值去重、站内告警、SMTP 邮件和通用 Webhook（可对接短信供应商）。
- API：分页检索、统计、单条/批量分析、企业分析报告/导出、告警及智能简报，Swagger 地址为 `/docs`。

## 快速启动

建议使用 Python 3.11 或更高版本。

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m scripts.init_db
uvicorn app.main:app --reload
```

打开 <http://127.0.0.1:8000>，API 文档位于 <http://127.0.0.1:8000/docs>。也可执行 `chmod +x run.sh && ./run.sh`。

## 配置 DeepSeek

编辑 `.env`：

```dotenv
DEEPSEEK_API_KEY=你的密钥
DEEPSEEK_BASE_URL=https://www.cfgpu.com/userapi/v1/model/v1
DEEPSEEK_MODEL=deepseek/deepseek-v4-pro
```

`DEEPSEEK_BASE_URL` 必须填写到 OpenAI 兼容 API 根路径，LangChain 会追加 `/chat/completions`。密钥不会写入数据库、日志或版本库。

批量分析示例：

```bash
curl -X POST "http://127.0.0.1:8000/api/analysis/batch?limit=10&use_llm=true"
```

未配置密钥时可验证完整流程：

```bash
curl -X POST "http://127.0.0.1:8000/api/analysis/batch?limit=10&use_llm=false"
```

## 重新采集真实数据

采集器优先尝试 GDELT DOC 公共接口按“企业名称 + 风险关键词”检索；但该接口在共享出口 IP 环境下会被持续限流（`429 Please limit requests to one every 5 seconds`），因此当前默认改为拉取 **Seeking Alpha 公开的按上市公司代码（ticker）分发的新闻 RSS**——每条都是真实发布、可点击溯源的原文（标题、链接、发布时间均来自源站），仅用于个人/学术演示，不做任何内容篡改：

```bash
python -m scripts.collect_overseas_news --minimum 500
python -m scripts.init_db
```

`scripts/collect_overseas_news.py` 中的 `COMPANIES` 字典维护了「ticker → 企业名称」映射，覆盖中国出海企业（阿里巴巴、京东、拼多多/Temu、蔚来、小鹏、理想、百度、比亚迪、腾讯、联想、小米、吉利、网易、中通、华住、富途、名创优品、滴滴等，通过其美股 ADR/OTC 代码）与全球知名跨国企业（苹果、特斯拉、谷歌、微软、Meta、亚马逊、丰田、大众、耐克、星巴克、麦当劳、雀巢、壳牌、波音、三星、索尼、可口可乐、迪士尼、联合利华等）。每家企业抓取约 30 条最新报道，按标题去重后写回 `company` 字段；若真实记录不足 `--minimum`，脚本会直接报错，不会用合成数据补足。

## 邮件与 Webhook 预警

在 `.env` 中按需配置：

```dotenv
ALERT_RISK_THRESHOLD=70
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=alert@example.com
SMTP_PASSWORD=密码
ALERT_EMAIL_TO=manager@example.com
ALERT_WEBHOOK_URL=https://your-sms-or-chat-provider.example/webhook
```

Webhook 请求体包含 `text`、`risk_score` 和 `opinion_id`，可接入企业微信、钉钉或短信供应商的转换服务。

## 主要目录

```text
app/
  api/routes.py              FastAPI 接口
  services/data_pipeline.py  清洗、去重与规则分析
  services/llm.py            LangChain DeepSeek 适配
  services/risk_agent.py     数据库工具型智能体
  services/company_report.py 企业维度舆情聚合分析
  services/alerts.py         邮件/Webhook 告警
  templates/                 可视化页面
data/                        真实 CSV 数据集与 SQLite 数据库
scripts/                     数据采集和初始化脚本
tests/                       单元与接口测试
```

## 测试

```bash
pytest -q
```

测试中的模型调用不消耗额度；DeepSeek 响应解析使用固定 JSON，接口分析测试使用规则降级路径。

## 答辩说明

系统采用“规则筛查 + 大模型深度研判”的两级架构：规则层低成本处理全量信息，大模型优先分析高风险记录；风险结果写回数据库后，预警服务按阈值和渠道去重。所有新闻均可追溯到公开原始链接，模型生成结论与事实来源分离，避免将生成内容伪装成采集数据。
