# 快速开始（Quickstart）

全球舆情风险管理系统 —— 5 分钟从零跑起来。

## 1. 环境要求

- Python 3.11 及以上
- 可访问互联网（安装依赖、可选调用 DeepSeek API）
- 系统已自带真实数据集 `data/overseas_public_opinion.csv`，无需额外下载数据即可体验完整功能

## 2. 克隆/进入项目并创建虚拟环境

```bash
cd 0714_zuoye
python -m venv .venv
source .venv/bin/activate      # Windows 使用 .venv\Scripts\activate
```

## 3. 安装依赖

```bash
pip install -r requirements.txt
```

## 4. 配置环境变量

```bash
cp .env.example .env
```

`.env` 中默认已经配置好可用的 DeepSeek 演示密钥和数据库路径，可直接使用；如果你有自己的 DeepSeek（或其他 OpenAI 兼容接口）密钥，编辑 `.env` 替换以下三项即可：

```dotenv
DEEPSEEK_API_KEY=你的密钥
DEEPSEEK_BASE_URL=https://www.cfgpu.com/userapi/v1/model/v1
DEEPSEEK_MODEL=deepseek/deepseek-v4-pro
```

> 未配置密钥也能跑通全部流程——系统会自动降级为规则引擎分析。

## 5. 初始化数据库

```bash
python -m scripts.init_db
```

该命令会创建 SQLite 表结构，并把 `data/overseas_public_opinion.csv` 中的真实舆情数据导入数据库（`data/public_opinion.db`）。重复执行是安全的，已入库的数据会被自动跳过。

## 6. 启动服务

任选一种方式：

```bash
# 方式一：直接用 uvicorn（默认端口 8000）
uvicorn app.main:app --reload

# 方式二：使用内置启动脚本（会自动初始化数据库，默认端口 8006，可用 PORT 环境变量覆盖）
chmod +x run.sh
./run.sh
```

## 7. 打开系统

- 可视化监控台：<http://127.0.0.1:8000>（或 `./run.sh` 对应的端口，如 <http://127.0.0.1:8006>）
- API 文档（Swagger）：在上面的地址后加 `/docs`，例如 <http://127.0.0.1:8000/docs>

首次打开首页即可看到：

- 态势总览：舆情总量、高风险事件数、负面舆情占比、覆盖企业数量，以及风险趋势/情感分布/企业分布/风险议题图表
- 舆情监控：可按关键词、企业、情感、风险分筛选分页浏览
- 企业分析：输入企业名称（如 `Alibaba` / `Tesla` / `BYD`）即可生成该企业的完整舆情分析报告，支持导出 Excel/PDF、分享到微博
- 系统设置：热更新 DeepSeek 推理参数与预警阈值
- 使用说明 / 帮助与支持：内置操作指南与常见问题

## 8. 快速验证接口（可选）

```bash
# 使用规则引擎批量分析 10 条（不消耗 DeepSeek 额度）
curl -X POST "http://127.0.0.1:8000/api/analysis/batch?limit=10&use_llm=false"

# 使用 DeepSeek 大模型批量分析 10 条
curl -X POST "http://127.0.0.1:8000/api/analysis/batch?limit=10&use_llm=true"
```

## 9. 运行测试（可选）

```bash
pytest -q
```

测试全部走规则降级路径或固定 JSON 响应，不会消耗 DeepSeek 额度。

## 常见问题

- **想重新采集最新真实舆情数据？** 参考 `README.md` 中的“重新采集真实数据”一节，运行 `python -m scripts.collect_overseas_news --minimum 500` 后再执行 `python -m scripts.init_db`。
- **想配置邮件/Webhook 预警？** 参考 `README.md` 中的“邮件与 Webhook 预警”一节，在 `.env` 中填写 SMTP 与 `ALERT_WEBHOOK_URL` 相关字段。
- **更多接口说明？** 直接查看运行中的 `/docs` Swagger 文档，或阅读 `app/api/routes.py`。
