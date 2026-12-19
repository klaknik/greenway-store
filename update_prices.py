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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

COOKIES = {
    "country": "RU",
    "currency": "RUB",
    "site_locale": "ru",
}


def clean_text(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def parse_price_number(raw) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = int(round(raw))
        return val if 50 <= val <= 100000 else None
    text = str(raw).replace("\xa0", " ").replace("\u202f", " ").strip()
    match = re.search(r"(\d[\d\s]{0,6})(?:[.,]\d+)?", text)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(1))
    if not digits:
        return None
    val = int(digits)
    return val if 50 <= val <= 100000 else None


def extract_price_from_ld(data) -> int | None:
    if isinstance(data, dict):
        if "offers" in data:
            val = extract_price_from_ld(data["offers"])
            if val:
                return val
        if "price" in data:
            val = parse_price_number(data["price"])
            if val:
                return val
        for v in data.values():
            val = extract_price_from_ld(v)
            if val:
                return val
    elif isinstance(data, list):
        for item in data:
            val = extract_price_from_ld(item)
            if val:
                return val
    return None


def scrape_product_info(session: requests.Session, url: str, title: str):
    try:
        res = session.get(url, timeout=20, allow_redirects=True)
        if res.status_code != 200:
            return None, None, f"HTTP {res.status_code} (final: {res.url})"

        html = res.text
        soup = BeautifulSoup(html, "html.parser")

        # 1. Цена: meta-теги
        price = None
        for selector, attr in [
            ("meta[property='product:price:amount']", "content"),
            ("meta[itemprop='price']", "content"),
            ("[itemprop='price']", "content"),
        ]:
            tag = soup.select_one(selector)
            if tag:
                price = parse_price_number(tag.get(attr) or tag.get_text(" ", strip=True))
                if price:
                    break

        # 2. Цена: JSON-LD
        if not price:
            for s in soup.find_all("script", type="application/ld+json"):
                raw_json = s.string or s.get_text()
                if not raw_json:
                    continue
                try:
                    data = json.loads(raw_json)
                    price = extract_price_from_ld(data)
                    if price:
                        break
                except Exception:
                    continue

        # 3. Цена: видимый текст с ₽ / руб. (без сырого HTML-мусора)
        if not price:
            visible_text = clean_text(soup.get_text(" ", strip=True))
            for m in re.finditer(r"(\d[\d\s]{0,6})\s*(?:₽|руб\.?)", visible_text, re.IGNORECASE):
                val = parse_price_number(m.group(1))
                if val:
                    price = val
                    break

        # 4. Описание
        desc = None
        desc_tag = soup.find("meta", property="og:description") or soup.find("meta", attrs={"name": "description"})
        if desc_tag and desc_tag.get("content"):
            content = clean_text(desc_tag["content"])
            if len(content) > 25 and "JavaScript" not in content and content != "Greenway Global":
                desc = content

        reason = None if price else "price_not_found"
        return price, desc, reason

    except Exception as e:
        return None, None, f"exception: {e}"


def main():
    try:
        with open("products.json", "r", encoding="utf-8") as f:
            products = json.load(f)
    except Exception as e:
        print(f"Не удалось открыть products.json: {e}")
        return

    session = requests.Session()
    session.headers.update(HEADERS)
    session.cookies.update(COOKIES)

    updated_count = 0
    failed_count = 0
    checked_count = 0

    for item in products:
        url = item.get("gw_url")
        if not url or item.get("is_perfume_banner") or item.get("is_custom_request"):
            continue

        checked_count += 1
        title = item.get("title", "Без названия")
        price, desc, reason = scrape_product_info(session, url, title)

        if reason:
            failed_count += 1
            if failed_count <= 10:
                print(f"[SKIP] {title} -> {reason} ({url})")

        changed = False
        if price is not None and price != item.get("price"):
            print(f"[UPDATE] {title}: {item.get('price')} -> {price} ₽")
            item["price"] = price
            changed = True

        if desc and desc != item.get("full_desc"):
            print(f"[DESC] {title}: описание обновлено")
            item["full_desc"] = desc
            changed = True

        if changed:
            updated_count += 1

        time.sleep(0.5)

    print(
        f"Итого проверено: {checked_count}, обновлено: {updated_count}, "
        f"не удалось прочитать: {failed_count}"
    )

    if updated_count > 0:
        with open("products.json", "w", encoding="utf-8") as f:
            json.dump(products, f, ensure_ascii=False, indent=2)
        print(f"Успешно обновлено товаров: {updated_count}")
    elif failed_count == checked_count and checked_count > 0:
        print("Внимание: ни одна карточка не отдала цену (возможно, нужен headless-браузер/JS или другой домен).")
    else:
        print("Цены и описания полностью соответствуют сайту.")


if __name__ == "__main__":
    main()
