#!/usr/bin/env python3
"""1688 商品搜索爬虫入口。"""

import argparse
import sys
from pathlib import Path

from scraper import DEFAULT_KEYWORD, DEFAULT_OUTPUT, save_result, scrape_1688


def main() -> None:
    parser = argparse.ArgumentParser(description="使用 Playwright 抓取 1688 搜索结果")
    parser.add_argument(
        "-k",
        "--keyword",
        default=DEFAULT_KEYWORD,
        help=f"搜索关键词（默认: {DEFAULT_KEYWORD}）",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"输出 JSON 文件路径（默认: {DEFAULT_OUTPUT}）",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="以有界面模式运行浏览器（调试用）",
    )
    args = parser.parse_args()

    print(f"正在搜索 1688 关键词: {args.keyword}", flush=True)
    try:
        result = scrape_1688(args.keyword, headless=not args.headed)
    except RuntimeError as exc:
        print(f"抓取失败: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)

    output_path = save_result(result, args.output)

    if result.warning:
        print(f"提示: {result.warning}")
    print(f"数据来源: {result.source}")
    print(f"共获取 {len(result.products)} 条商品，已保存至: {output_path}")

    for index, product in enumerate(result.products[:5], start=1):
        print(f"{index}. {product.title} | 价格: {product.price} | 销量: {product.sales}")
    if len(result.products) > 5:
        print(f"... 其余 {len(result.products) - 5} 条请查看 JSON 文件")


if __name__ == "__main__":
    main()
