# 1688 商品搜索爬虫

使用 Playwright 在 1688 搜索商品，抓取第一页的标题、价格、销量，并保存为 JSON。

## 功能

- 打开 1688 搜索页，搜索指定关键词（默认：`化妆包`）
- 提取商品标题、价格、销量
- 结果保存为 `output/products.json`

## 环境要求

- Python 3.10+
- Chromium（由 Playwright 自动安装）

## 安装

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

## 使用

```bash
# 默认搜索「化妆包」
python main.py

# 自定义关键词与输出路径
python main.py -k 化妆包 -o output/products.json

# 有界面模式（调试用）
python main.py --headed
```

## 输出格式

```json
{
  "keyword": "化妆包",
  "count": 20,
  "products": [
    {
      "title": "商品标题",
      "price": "12.50",
      "sales": "近30天成交5823件"
    }
  ]
}
```

## 说明

1688 对部分地区或数据中心 IP 有反爬限制。脚本会优先从搜索页提取数据；若页面被拦截，会自动通过 Playwright 调用 1688 内部 API 获取结果。
