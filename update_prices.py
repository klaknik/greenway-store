import json
import re
import time
import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://greenwayglobal.com/",
}

COOKIES = {
    "country": "RU",
    "currency": "RUB",
    "site_locale": "ru",
}


def strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def extract_code(item: dict) -> str | None:
    for key in ("code", "sku", "article"):
        val = item.get(key)
        if val:
            return str(val).strip()
    url = item.get("gw_url") or ""
    match = re.search(r"/(\d{4,6})/?$", url.strip())
    return match.group(1) if match else None


def fetch_product_json(session: requests.Session, code: str, referer_url: str | None):
    # Подставь точный URL из Request URL во вкладке Headers этого запроса, если он отличается
    candidates = [
        f"https://greenwayglobal.com/api/shop/products/{code}/",
        f"https://greenwayglobal.com/shop/api/products/{code}/",
    ]
    headers = dict(HEADERS)
    if referer_url:
        headers["Referer"] = referer_url

    for url in candidates:
        try:
            resp = session.get(url, headers=headers, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict) and "data" in data and isinstance(data["data"], dict):
                    data = data["data"]
                if isinstance(data, dict) and "stock_product" in data:
                    return data
        except Exception:
            continue
    return None


def main():
    with open("products.json", "r", encoding="utf-8") as f:
        products = json.load(f)

    session = requests.Session()
    session.headers.update(HEADERS)
    session.cookies.update(COOKIES)

    updated_count = 0
    failed_count = 0
    checked_count = 0

    for item in products:
        if item.get("is_perfume_banner") or item.get("is_custom_request"):
            continue

        code = extract_code(item)
        if not code:
            continue

        checked_count += 1
        data = fetch_product_json(session, code, item.get("gw_url"))
        if not data:
            failed_count += 1
            print(f"[SKIP] {item.get('title')} ({code}) -> JSON не получен")
            continue

        stock = data.get("stock_product") or {}
        raw_price = stock.get("price")
        price = int(round(float(raw_price))) if raw_price is not None else None

        desc = strip_html(data.get("short_description") or "")

        changed = False
        if price is not None and price != item.get("price"):
            print(f"[UPDATE] {item.get('title')}: {item.get('price')} -> {price} ₽")
            item["price"] = price
            changed = True

        if desc and desc != item.get("full_desc"):
            print(f"[DESC] {item.get('title')}: описание обновлено")
            item["full_desc"] = desc
            changed = True

        if changed:
            updated_count += 1

        time.sleep(0.3)

    print(f"Проверено: {checked_count}, обновлено: {updated_count}, ошибок: {failed_count}")

    if updated_count > 0:
        with open("products.json", "w", encoding="utf-8") as f:
            json.dump(products, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
