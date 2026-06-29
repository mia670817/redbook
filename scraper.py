"""1688 商品搜索爬虫 - 使用 Playwright 抓取搜索结果。"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

SEARCH_BASE_URL = "https://s.1688.com/selloffer/offer_search.htm"
H5_ORIGIN = "https://h5.m.1688.com/"
MTOP_API = (
    "https://h5api.m.1688.com/h5/mtop.relationrecommend.wirelessrecommend.recommend/2.0/"
)
APP_KEY = "12574478"
APP_ID = "32517"
DEFAULT_KEYWORD = "化妆包"
DEFAULT_OUTPUT = Path("output/products.json")
ANTI_BOT_MARKERS = (
    "bixi.alicdn.com/punish",
    "cloud_ip_bl",
    "action=deny",
)


@dataclass
class Product:
    """商品信息。"""

    title: str
    price: str
    sales: str


@dataclass
class ScrapeResult:
    """抓取结果。"""

    keyword: str
    search_url: str
    products: list[Product]
    source: str
    warning: str | None = None


def _build_search_url(keyword: str) -> str:
    return f"{SEARCH_BASE_URL}?keywords={quote(keyword)}"


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = re.sub(r"<[^>]+>", "", str(value))
    return re.sub(r"\s+", " ", text).strip()


def _extract_price(offer: dict[str, Any]) -> str:
    price_info = offer.get("priceInfo") or {}
    price = price_info.get("price")
    if price:
        return _clean_text(price)

    price_range = price_info.get("priceRange") or []
    if price_range:
        return _clean_text(price_range[0])

    return _clean_text(offer.get("price") or offer.get("priceShow") or "未知")


def _extract_sales(offer: dict[str, Any]) -> str:
    trade_info = offer.get("tradeInfo") or {}
    trade_number = trade_info.get("tradeNumber")
    if trade_number is not None:
        unit = _clean_text(trade_info.get("unit") or "件")
        return f"近30天成交{trade_number}{unit}"

    month_sold = offer.get("monthSold")
    if month_sold is not None:
        return f"月销{month_sold}"

    sale_info = offer.get("saleInfo") or {}
    sale_count = sale_info.get("saleCount") or sale_info.get("saleQuantity")
    if sale_count is not None:
        return _clean_text(sale_count)

    booked_count = offer.get("bookedCount") or offer.get("soldQuantity")
    if booked_count is not None:
        return _clean_text(booked_count)

    return "未知"


def _normalize_offer(offer: dict[str, Any]) -> Product:
    title = _clean_text(
        offer.get("subject")
        or offer.get("title")
        or offer.get("information", {}).get("subject")
        or "未知"
    )
    return Product(
        title=title,
        price=_extract_price(offer),
        sales=_extract_sales(offer),
    )


def _is_anti_bot_page(url: str, content: str = "") -> bool:
    return any(marker in url or marker in content for marker in ANTI_BOT_MARKERS)


def _extract_offers_from_page(page: Page) -> list[dict[str, Any]]:
    """从页面全局数据或 DOM 中提取商品列表。"""
    offers = page.evaluate(
        """() => {
            const candidates = [
                window.data?.offerresultData?.offerList,
                window.data?.offerList,
                window.__INITIAL_STATE__?.offerList,
            ];
            for (const list of candidates) {
                if (Array.isArray(list) && list.length > 0) {
                    return list;
                }
            }
            return [];
        }"""
    )
    if offers:
        return offers

    dom_items = page.evaluate(
        """() => {
            const cards = document.querySelectorAll(
                '[data-offer-id], .offer-list-row, .space-offer-card-box, .sm-offer-item'
            );
            const results = [];
            cards.forEach((card) => {
                const titleNode = card.querySelector(
                    '.title, .offer-title, [class*="title"], a[title]'
                );
                const priceNode = card.querySelector(
                    '.price, [class*="price"], .mojar-element-price'
                );
                const salesNode = card.querySelector(
                    '.sale, [class*="sale"], [class*="booked"], [class*="trade"]'
                );
                const title = titleNode?.getAttribute('title')
                    || titleNode?.textContent?.trim()
                    || '';
                const price = priceNode?.textContent?.trim() || '';
                const sales = salesNode?.textContent?.trim() || '';
                if (title) {
                    results.push({
                        subject: title,
                        priceInfo: { price },
                        tradeInfo: { tradeNumber: sales },
                    });
                }
            });
            return results;
        }"""
    )
    return dom_items or []


def _compute_mtop_sign(token: str, timestamp: int, data: str) -> str:
    raw = f"{token}&{timestamp}&{APP_KEY}&{data}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _build_mtop_data(keyword: str, page_num: int = 1, page_size: int = 20) -> str:
    params = json.dumps(
        {
            "keywords": keyword,
            "beginPage": page_num,
            "pageSize": page_size,
            "method": "getOfferList",
            "verticalProductFlag": "pcmarket",
            "searchScene": "pcOfferSearch",
            "charset": "GBK",
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return json.dumps(
        {"appId": APP_ID, "params": params},
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _cookie_header(context: BrowserContext) -> str:
    return "; ".join(
        f"{cookie['name']}={cookie['value']}"
        for cookie in context.cookies()
        if "1688.com" in cookie.get("domain", "")
    )


def _bootstrap_mtop_token(context: BrowserContext) -> str:
    bootstrap_url = (
        f"{MTOP_API}?jsv=2.5.1&appKey={APP_KEY}&t={int(time.time() * 1000)}"
        f"&sign=x&api=mtop.relationrecommend.WirelessRecommend.recommend&v=2.0&data=%7B%7D"
    )
    context.request.get(
        bootstrap_url,
        headers={
            "Referer": H5_ORIGIN,
            "Origin": "https://h5.m.1688.com",
        },
        timeout=20000,
    )
    time.sleep(0.8)

    cookies = context.cookies("https://h5api.m.1688.com")
    token_cookie = next((c for c in cookies if c["name"] == "_m_h5_tk"), None)
    if not token_cookie:
        raise RuntimeError("无法获取 1688 API token，请稍后重试")

    return token_cookie["value"].split("_")[0]


def _fetch_via_mtop_api(context: BrowserContext, keyword: str) -> list[dict[str, Any]]:
    """通过 Playwright 请求 1688 mtop API 获取商品数据。"""
    token = _bootstrap_mtop_token(context)
    data = _build_mtop_data(keyword)
    timestamp = int(time.time() * 1000)
    sign = _compute_mtop_sign(token, timestamp, data)
    request_url = (
        f"{MTOP_API}?jsv=2.5.1&appKey={APP_KEY}&t={timestamp}&sign={sign}"
        f"&api=mtop.relationrecommend.WirelessRecommend.recommend&v=2.0"
        f"&data={quote(data)}"
    )

    headers = {
        "Referer": H5_ORIGIN,
        "Origin": "https://h5.m.1688.com",
        "Cookie": _cookie_header(context),
    }

    last_error = "未知错误"
    for attempt in range(3):
        response = context.request.get(request_url, headers=headers, timeout=20000)
        body = response.json()
        ret = body.get("ret") or []
        if ret and str(ret[0]).startswith("SUCCESS"):
            data_block = body.get("data", {}).get("data", {})
            return data_block.get("offerList") or []

        last_error = str(ret[0] if ret else response.status)
        if "FAIL_SYS_USER_VALIDATE" in last_error or "RGV587" in last_error:
            break
        time.sleep(1.5)

    raise RuntimeError(
        "1688 API 请求被拦截，请使用国内网络或住宅 IP 后重试。"
        f" 详情: {last_error}"
    )


def _scrape_from_search_page(
    page: Page,
    keyword: str,
    *,
    timeout_ms: int,
) -> tuple[list[dict[str, Any]], str | None]:
    search_url = _build_search_url(keyword)
    page.goto(search_url, wait_until="domcontentloaded", timeout=timeout_ms)

    if _is_anti_bot_page(page.url, page.content()):
        return [], "搜索页被反爬拦截，已切换 API 方式"

    page.wait_for_timeout(3000)
    offers = _extract_offers_from_page(page)
    if offers:
        return offers, None
    return [], "搜索页未加载到商品数据，已切换 API 方式"


def scrape_1688(
    keyword: str = DEFAULT_KEYWORD,
    *,
    headless: bool = True,
    timeout_ms: int = 30000,
) -> ScrapeResult:
    """搜索 1688 并返回第一页商品列表。"""
    search_url = _build_search_url(keyword)
    warning: str | None = None

    with sync_playwright() as playwright:
        browser: Browser = playwright.chromium.launch(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            locale="zh-CN",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1440, "height": 900},
        )
        page = context.new_page()

        try:
            offers: list[dict[str, Any]] = []
            source = "search_page"

            try:
                offers, page_warning = _scrape_from_search_page(
                    page,
                    keyword,
                    timeout_ms=timeout_ms,
                )
                warning = page_warning
            except Exception as exc:
                warning = f"搜索页访问失败: {exc}"

            if not offers:
                source = "mtop_api"
                page.goto(H5_ORIGIN, wait_until="domcontentloaded", timeout=timeout_ms)
                offers = _fetch_via_mtop_api(context, keyword)

            products = [_normalize_offer(offer) for offer in offers]
            return ScrapeResult(
                keyword=keyword,
                search_url=search_url,
                products=products,
                source=source,
                warning=warning,
            )
        finally:
            browser.close()


def save_result(
    result: ScrapeResult,
    output_path: Path = DEFAULT_OUTPUT,
) -> Path:
    """将抓取结果保存为 JSON 文件。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "keyword": result.keyword,
        "search_url": result.search_url,
        "source": result.source,
        "warning": result.warning,
        "count": len(result.products),
        "products": [asdict(product) for product in result.products],
    }
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output_path
