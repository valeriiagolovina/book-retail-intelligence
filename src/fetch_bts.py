import argparse
import hashlib
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from database import count_bts_books, save_bts_book


CATALOGUE_URL = "https://books.toscrape.com/"


# ---------------------------------------------------------
# Блок 1. Очистка значений
# ---------------------------------------------------------


def normalize_text(value):
    """Убирает пробелы по краям и повторяющиеся пробелы."""

    return " ".join(value.split())


def parse_gbp(value):
    """Преобразует строку £51.77 в Decimal('51.77')."""

    if value is None:
        return None

    normalized_value = normalize_text(value)

    if not normalized_value.startswith("£"):
        return None

    try:
        result = Decimal(
            normalized_value.removeprefix("£")
        )
    except InvalidOperation:
        return None

    if result < 0:
        return None

    return result


def parse_integer(value):
    """Преобразует текст в целое неотрицательное число."""

    if value is None:
        return None

    try:
        result = int(normalize_text(value))
    except ValueError:
        return None

    if result < 0:
        return None

    return result


# ---------------------------------------------------------
# Блок 2. Проверка параметров запуска
# ---------------------------------------------------------


def positive_integer(value):
    """Разрешает использовать только целые числа больше нуля."""

    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "limit должен быть целым числом"
        ) from error

    if number <= 0:
        raise argparse.ArgumentTypeError(
            "limit должен быть больше нуля"
        )

    return number


def find_category_url(category):
    """Находит страницу категории по её названию."""

    response = httpx.get(
        CATALOGUE_URL,
        timeout=10,
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    available_categories = []

    for link in soup.select(
        ".side_categories ul li ul li a"
    ):
        category_name = normalize_text(link.get_text())
        relative_url = link.get("href")

        available_categories.append(category_name)

        if (
            relative_url
            and category_name.casefold() == category.casefold()
        ):
            return urljoin(CATALOGUE_URL, relative_url)

    available_text = ", ".join(available_categories)

    raise ValueError(
        f"Категория '{category}' не найдена. "
        f"Доступные категории: {available_text}"
    )


# ---------------------------------------------------------
# Блок 3. Получение ссылок выбранной категории
# ---------------------------------------------------------


def fetch_book_urls(category, limit):
    """Возвращает первые N книг выбранной категории."""

    current_page_url = find_category_url(category)

    book_urls = []

    while current_page_url and len(book_urls) < limit:
        response = httpx.get(
            current_page_url,
            timeout=10,
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        for link in soup.select(".product_pod h3 a"):
            relative_url = link.get("href")

            if relative_url:
                book_url = urljoin(
                    current_page_url,
                    relative_url,
                )

                if book_url not in book_urls:
                    book_urls.append(book_url)

            if len(book_urls) == limit:
                break

        next_page = soup.select_one("li.next a")

        if next_page is not None and next_page.get("href"):
            current_page_url = urljoin(
                current_page_url,
                next_page.get("href"),
            )
        else:
            current_page_url = None

    return book_urls


# ---------------------------------------------------------
# Блок 4. Получение и разбор одной карточки
# ---------------------------------------------------------


def fetch_bts_book(book_url):
    """Получает одну страницу и возвращает нормализованную книгу."""

    response = httpx.get(book_url, timeout=10)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    product_information = {}

    for row in soup.select(".table.table-striped tr"):
        header_element = row.select_one("th")
        value_element = row.select_one("td")

        if header_element is not None and value_element is not None:
            header = normalize_text(header_element.get_text())
            value = normalize_text(value_element.get_text())
            product_information[header] = value

    # Обязательное название.
    title_element = soup.select_one(".product_main h1")

    if title_element is None:
        raise ValueError("field_name=title, error_type=missing")

    title = normalize_text(title_element.get_text())

    if not title:
        raise ValueError("field_name=title, error_type=invalid")

    # Обязательная отображаемая цена.
    price_element = soup.select_one(
        ".product_main p.price_color"
    )

    if price_element is None:
        raise ValueError(
            "field_name=display_price_gbp, error_type=missing"
        )

    display_price_gbp = parse_gbp(price_element.get_text())

    if display_price_gbp is None:
        raise ValueError(
            "field_name=display_price_gbp, error_type=invalid"
        )

    # Необязательное описание.
    description_element = soup.select_one(
        "#product_description + p"
    )

    if description_element is not None:
        book_description = normalize_text(
            description_element.get_text()
        ).removesuffix("...more").strip()

        if not book_description:
            book_description = None
    else:
        book_description = None

    # Ссылка на изображение.
    image_element = soup.select_one(".item.active img")

    if image_element is not None and image_element.get("src"):
        image_url = urljoin(
            book_url,
            image_element.get("src"),
        )
    else:
        image_url = None

    # Категория из breadcrumb.
    category_links = soup.select(".breadcrumb li a")

    if category_links:
        source_category = normalize_text(
            category_links[-1].get_text()
        )
    else:
        source_category = None

    # Поля из таблицы Product Information.
    source_upc = product_information.get("UPC")
    product_type = product_information.get("Product Type")

    price_excl_tax_gbp = parse_gbp(
        product_information.get("Price (excl. tax)")
    )
    price_incl_tax_gbp = parse_gbp(
        product_information.get("Price (incl. tax)")
    )
    tax_gbp = parse_gbp(product_information.get("Tax"))
    availability_text = product_information.get("Availability")
    number_of_reviews = parse_integer(
        product_information.get("Number of reviews")
    )

    # Наличие и количество на складе.
    if availability_text is None:
        is_in_stock = None
    elif availability_text.startswith("In stock"):
        is_in_stock = True
    elif availability_text.startswith("Out of stock"):
        is_in_stock = False
    else:
        is_in_stock = None

    if availability_text is not None:
        quantity_match = re.search(
            r"\((\d+) available\)",
            availability_text,
        )
    else:
        quantity_match = None

    if quantity_match is not None:
        stock_quantity = int(quantity_match.group(1))
    else:
        stock_quantity = None

    # Рейтинг из CSS-класса.
    rating_element = soup.select_one(".star-rating")
    rating_values = {
        "One": 1,
        "Two": 2,
        "Three": 3,
        "Four": 4,
        "Five": 5,
    }

    source_rating = None

    if rating_element is not None:
        for css_class in rating_element.get("class", []):
            if css_class in rating_values:
                source_rating = rating_values[css_class]
                break

    # Стабильный ID товара BTS.
    if source_upc:
        bts_product_id = f"bts_{source_upc}"
    else:
        url_hash = hashlib.sha256(
            book_url.encode("utf-8")
        ).hexdigest()[:16]
        bts_product_id = f"bts_{url_hash}"

    scraped_at = (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )

    return {
        "bts_product_id": bts_product_id,
        "title": title,
        "display_price_gbp": display_price_gbp,
        "book_description": book_description,
        "image_url": image_url,
        "source_upc": source_upc,
        "source_url": book_url,
        "source_category": source_category,
        "price_excl_tax_gbp": price_excl_tax_gbp,
        "price_incl_tax_gbp": price_incl_tax_gbp,
        "tax_gbp": tax_gbp,
        "availability_text": availability_text,
        "is_in_stock": is_in_stock,
        "stock_quantity": stock_quantity,
        "source_rating": source_rating,
        "product_type": product_type,
        "number_of_reviews": number_of_reviews,
        "scraped_at": scraped_at,
    }


# ---------------------------------------------------------
# Блок 5. Пакетный запуск
# ---------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Загрузка книг выбранной категории "
            "Books to Scrape"
        )
    )

    parser.add_argument(
        "--category",
        required=True,
        help="Название категории, например Poetry",
    )

    parser.add_argument(
        "--limit",
        type=positive_integer,
        default=20,
        help="Количество книг, целое число больше нуля",
    )

    arguments = parser.parse_args()

    book_urls = fetch_book_urls(
        arguments.category,
        arguments.limit,
    )

    saved_count = 0
    rejected_count = 0

    for book_url in book_urls:
        try:
            book = fetch_bts_book(book_url)
            save_bts_book(book)
            saved_count += 1

            print("Сохранена:", book["title"])

        except (httpx.HTTPError, ValueError) as error:
            rejected_count += 1
            print("Отклонена:", book_url, "—", error)

    print("Обработано ссылок:", len(book_urls))
    print("Категория:", arguments.category)
    print("Успешно сохранено:", saved_count)
    print("Отклонено:", rejected_count)
    print("Всего книг в базе:", count_bts_books())


if __name__ == "__main__":
    main()
