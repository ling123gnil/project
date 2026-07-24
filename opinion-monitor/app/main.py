from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from app.api.routes import router
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models import Opinion
from app.services.data_pipeline import import_records, load_csv

# 定位当前文件向上两级为项目根目录
ROOT = Path(__file__).resolve().parent.parent


@asynccontextmanager
async def lifespan(_: FastAPI):
    """服务生命周期启动钩子：创建数据表，空库自动导入初始CSV舆情数据"""
    # 执行DDL创建所有ORM映射数据表
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        # 判断舆情表是否为空
        if not (db.scalar(select(func.count(Opinion.id))) or 0):
            dataset = ROOT / "data" / "overseas_public_opinion.csv"
            # 存在初始数据集文件则执行批量导入
            if dataset.exists():
                import_records(db, load_csv(dataset))
    yield
    # 服务关闭时可在此释放资源


settings = get_settings()
# 实例化FastAPI主应用，绑定生命周期事件
app = FastAPI(
    title=settings.app_name,
    description="基于 LangChain 与国产 DeepSeek 大模型的企业出海舆情风险管理系统",
    version="1.0.0",
    lifespan=lifespan,
)
# 挂载所有业务接口路由
app.include_router(router)
# 挂载静态资源目录（css、js等前端静态文件）
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
# 初始化Jinja2模板引擎，用于渲染后台首页页面
templates = Jinja2Templates(directory=ROOT / "app" / "templates")


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    """根路径首页路由，渲染可视化看板模板，注入系统名称变量到前端"""
    return templates.TemplateResponse(request, "dashboard.html", {"app_name": settings.app_name})