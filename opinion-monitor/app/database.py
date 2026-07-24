from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

# SQLAlchemy ORM 模型基类，所有数据表模型继承此类
class Base(DeclarativeBase):
    pass


# 读取全局数据库连接配置
settings = get_settings()
# SQLite 必须添加 check_same_thread=False 解决FastAPI多线程访问数据库报错，其他数据库不需要
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
# 创建数据库引擎实例
engine = create_engine(settings.database_url, connect_args=connect_args)
# 会话工厂，expire_on_commit=False 提交后对象不自动过期，方便后续直接读取属性
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI依赖注入数据库会话生成器，请求结束自动关闭会话，避免连接泄漏"""
    db = SessionLocal()
    try:
        yield db
    finally:
        # 无论正常返回还是异常，最终都会关闭数据库会话
        db.close()