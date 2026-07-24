from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全局环境配置类，自动从项目根目录.env文件加载环境变量，未配置使用默认值"""
    app_name: str = "全球舆情风险管理系统"
    database_url: str = "sqlite:///./data/public_opinion.db"
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://www.cfgpu.com/userapi/v1/model/v1"
    deepseek_model: str = "deepseek/deepseek-v4-pro"
    # DeepSeek 兼容 OpenAI 接口，temperature 取值范围 0~2：
    #   0   ~ 0.3  适合事实抽取、风险评分、结构化 JSON 输出（默认 0.1，最稳定）
    #   0.4 ~ 0.8  适合摘要、应对建议等需要少量发挥的场景
    #   0.9 ~ 1.5  适合头脑风暴、多角度推演
    #   >1.5       发散性强，慎用，可能影响 JSON 解析
    deepseek_temperature: float = 0.1
    deepseek_max_tokens: int = 1024
    deepseek_timeout: int = 60
    alert_risk_threshold: int = 70
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    alert_email_to: str = ""
    alert_webhook_url: str = ""

    # 配置：加载.env文件，忽略.env内未定义的多余字段
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    """单例缓存获取配置实例，全局复用，避免重复读取文件与实例化"""
    return Settings()


# 运行时可热更新参数字段白名单，仅这些字段允许通过接口动态修改
ADJUSTABLE_FIELDS = {
    "deepseek_temperature",
    "deepseek_max_tokens",
    "deepseek_timeout",
    "alert_risk_threshold",
}


def update_settings(patch: dict) -> Settings:
    """在运行时更新可调参数（仅内存生效，不写回 .env 文件，服务重启失效）。"""
    settings = get_settings()
    # 只对白名单内字段进行赋值过滤
    for key, value in patch.items():
        if key in ADJUSTABLE_FIELDS and value is not None:
            setattr(settings, key, value)
    return settings