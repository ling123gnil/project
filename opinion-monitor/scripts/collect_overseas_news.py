"""Collect real, traceable, per-company overseas news for the risk dashboard.

GDELT's public DOC 2.0 API is unusable from this environment's shared network
egress (persistent 429 "please limit requests" even with long backoff), so this
collector uses Seeking Alpha's public per-ticker RSS feeds instead: each feed is
a live, dated, sourced news stream about one specific listed company, which is
exactly the "real + company-attributable" data this project needs. Every row is
still a genuine published article with a real URL/title/date - nothing here is
fabricated.
"""
# 脚本用途说明：采集真实可溯源的海外上市公司RSS舆情新闻，替代不稳定的GDELT接口，数据全部为Seeking Alpha公开真实稿件，无编造内容

import argparse
import time
from pathlib import Path
from xml.etree import ElementTree

import httpx

from app.services.data_pipeline import clean_record, write_csv

# Seeking Alpha 单股票代码RSS订阅地址模板
FEED_URL = "https://seekingalpha.com/api/sa/combined/{ticker}.xml"

# ticker股票代码映射为展示企业名称
# 包含出海中概股（美股ADR/OTC）+国际知名跨国企业，覆盖项目两类分析目标主体
COMPANIES: dict[str, str] = {
    "BABA": "Alibaba", "JD": "JD.com", "PDD": "PDD Holdings (Temu)", "TCOM": "Trip.com",
    "NIO": "NIO", "XPEV": "XPeng", "LI": "Li Auto", "BIDU": "Baidu", "BYDDY": "BYD",
    "TCEHY": "Tencent", "LNVGY": "Lenovo", "XIACF": "Xiaomi", "GELYF": "Geely",
    "NTES": "NetEase", "ZTO": "ZTO Express", "HTHT": "H World Group", "FUTU": "Futu Holdings",
    "MNSO": "MINISO", "DIDIY": "DiDi Global",
    "AAPL": "Apple", "TSLA": "Tesla", "GOOGL": "Google", "MSFT": "Microsoft", "META": "Meta",
    "AMZN": "Amazon", "TM": "Toyota", "VWAGY": "Volkswagen", "NKE": "Nike", "SBUX": "Starbucks",
    "MCD": "McDonald's", "NSRGY": "Nestle", "SHEL": "Shell", "BA": "Boeing", "SSNLF": "Samsung",
    "SONY": "Sony", "KO": "Coca-Cola", "DIS": "Disney", "UL": "Unilever",
}

# XML命名空间，用于解析sa:author_name作者字段
NS = {"sa": "https://seekingalpha.com/api/1.0"}


def fetch_feed(client: httpx.Client, ticker: str) -> list[dict]:
    """根据股票代码请求RSS，解析XML条目，提取标题、链接、发布日期、作者原始数据"""
    response = client.get(FEED_URL.format(ticker=ticker))
    response.raise_for_status()
    root = ElementTree.fromstring(response.content)
    items = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        author = (item.findtext("sa:author_name", namespaces=NS) or "").strip()
        # 标题和链接非空才保留有效新闻
        if title and link:
            items.append({"title": title, "url": link, "published_at": pub_date, "author": author})
    return items


def collect(minimum: int = 500, companies: dict[str, str] | None = None) -> list[dict]:
    """批量遍历所有企业RSS，重试容错抓取，调用清洗规则过滤不合格数据，通过external_id全局去重"""
    unique: dict[str, dict] = {}
    # 自定义UA标识，避免被接口拦截
    headers = {"User-Agent": "GlobalOpinionRiskDemo/1.0 (academic project)"}
    with httpx.Client(timeout=30, follow_redirects=True, headers=headers) as client:
        for ticker, company in (companies or COMPANIES).items():
            articles = []
            # 最多4次指数退避重试，解决网络波动、接口临时报错
            for attempt in range(4):
                try:
                    articles = fetch_feed(client, ticker)
                    break
                except (httpx.HTTPError, ElementTree.ParseError) as exc:
                    if attempt == 3:
                        print(f"跳过 {company} ({ticker}): {exc}")
                    else:
                        time.sleep(5 * (attempt + 1))
            matched = 0
            for article in articles:
                # 调用统一清洗函数：URL标准化、规则打分、来源国家过滤、生成去重ID
                cleaned = clean_record(
                    {
                        "title": article["title"],
                        "url": article["url"],
                        "source": "Seeking Alpha",
                        "source_country": "United States",
                        "language": "english",
                        "published_at": article["published_at"],
                        "summary": f"作者：{article['author']}" if article.get("author") else "",
                        "company": company,
                    }
                )
                if cleaned:
                    cleaned["company"] = company
                    # 哈希ID做内存去重，避免同源重复新闻
                    unique[cleaned["external_id"]] = cleaned
                    matched += 1
            print(f"{company} ({ticker}): 命中 {matched} 条，累计去重后 {len(unique)} 条")
            # 每个企业抓取间隔1.5秒，防止高频访问触发限流
            time.sleep(1.5)
    # 强制校验最低采集条数，不足直接抛出异常，不补造虚假数据
    if len(unique) < minimum:
        raise RuntimeError(f"仅获得 {len(unique)} 条真实企业舆情，未达到要求的 {minimum} 条；没有生成虚假数据。")
    return list(unique.values())


def main() -> None:
    """命令行入口，支持指定最小条数和输出CSV路径，最终写入data目录数据集文件"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--minimum", type=int, default=500)
    parser.add_argument("--output", default="data/overseas_public_opinion.csv")
    args = parser.parse_args()
    records = collect(args.minimum)
    write_csv(Path(args.output), records)
    print(f"已保存 {len(records)} 条真实企业舆情到 {args.output}")


if __name__ == "__main__":
    main()