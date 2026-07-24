from pathlib import Path

from app.database import Base, SessionLocal, engine
from app.services.data_pipeline import import_records, load_csv


def main() -> None:
    """初始化脚本：创建全部数据库表结构，存在CSV初始文件则批量导入舆情数据"""
    # 根据ORM模型自动执行建表DDL语句
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        path = Path("data/overseas_public_opinion.csv")
        if path.exists():
            # 加载CSV并执行清洗、去重、入库
            added, skipped = import_records(db, load_csv(path))
            print(f"数据库初始化完成：新增 {added} 条，跳过 {skipped} 条")
        else:
            print("数据库表已创建；未找到 CSV，未导入舆情数据。")


if __name__ == "__main__":
    main()