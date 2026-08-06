import argparse
import os
from datetime import datetime, timezone

import httpx
from dotenv import load_dotenv

# Подключаем функции сохранения из database.py.
from database import (
    count_google_candidates,
    get_bts_books_by_category,
    save_google_candidates,
)


# ---------------------------------------------------------
# Блок 1. Загружаем API-ключ
# ---------------------------------------------------------


# Читаем переменные из файла .env.
load_dotenv()

google_api_key = os.getenv("GOOGLE_BOOKS_API_KEY")

# Если ключ не найден, останавливаем программу
# с понятным сообщением.
if not google_api_key:
    raise ValueError(
        "В файле .env не найден GOOGLE_BOOKS_API_KEY"
    )


# ---------------------------------------------------------
# Блок 2. Функции нормализации
# ---------------------------------------------------------


def normalize_text(value):
    """
    Очищает текст:

    - убирает пробелы по краям;
    - заменяет повторяющиеся пробелы одним;
    - сохраняет регистр и пунктуацию.
    """

    if value is None:
        return None

    normalized_value = " ".join(value.split())

    if not normalized_value:
        return None

    return normalized_value


def normalize_list(values):
    """
    Очищает список строк.

    Используется для авторов и категорий.
    """

    if not values:
        return []

    normalized_values = []

    for value in values:
        normalized_value = normalize_text(value)

        if normalized_value is not None:
            normalized_values.append(normalized_value)

    return normalized_values


def get_primary_isbn(industry_identifiers):
    """
    Выбирает основной ISBN.

    Сначала ищем ISBN_13.
    Если ISBN_13 отсутствует — используем ISBN_10.
    """

    if not industry_identifiers:
        return None

    for identifier in industry_identifiers:
        if identifier.get("type") == "ISBN_13":
            return {
                "type": "ISBN_13",
                "value": identifier.get("identifier"),
            }

    for identifier in industry_identifiers:
        if identifier.get("type") == "ISBN_10":
            return {
                "type": "ISBN_10",
                "value": identifier.get("identifier"),
            }

    return None


# ---------------------------------------------------------
# Блок 3. Получаем кандидатов Google Books
# ---------------------------------------------------------


def fetch_google_candidates(book_title, limit=3):
    """
    Получает кандидатов Google Books для любого названия.

    book_title — название книги, которую ищем.
    limit — максимальное количество кандидатов.
    """

    google_books_url = (
        "https://www.googleapis.com/books/v1/volumes"
    )

    # Ищем точную фразу в названии.
    # Ограничиваем результаты книгами, исключая журналы.
    query_parameters = {
        "q": f'intitle:"{book_title}"',
        "maxResults": limit,
        "printType": "books",
        "orderBy": "relevance",
        "key": google_api_key,
    }

    response = httpx.get(
        google_books_url,
        params=query_parameters,
        timeout=10,
    )

    # При ошибке Google 429, 503 и других
    # программа остановится с HTTP-ошибкой.
    response.raise_for_status()

    # Google возвращает JSON.
    # response.json() преобразует его в структуры Python.
    google_response = response.json()

    response_items = google_response.get("items", [])

    # Все кандидаты пришли в одном ответе,
    # поэтому время получения у них одинаковое.
    google_fetched_at = (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )

    normalized_candidates = []

    # Обрабатываем каждый объект из массива items.
    for item in response_items:
        google_volume_id = item.get("id")
        volume_info = item.get("volumeInfo", {})

        google_title = normalize_text(
            volume_info.get("title")
        )

        # Без Google ID или названия кандидат бесполезен.
        if not google_volume_id or not google_title:
            continue

        google_subtitle = normalize_text(
            volume_info.get("subtitle")
        )

        google_authors = normalize_list(
            volume_info.get("authors")
        )

        google_description = normalize_text(
            volume_info.get("description")
        )

        google_categories = normalize_list(
            volume_info.get("categories")
        )

        google_language = normalize_text(
            volume_info.get("language")
        )

        if google_language is not None:
            google_language = google_language.lower()

        google_primary_isbn = get_primary_isbn(
            volume_info.get("industryIdentifiers")
        )

        google_average_rating = volume_info.get(
            "averageRating"
        )

        google_ratings_count = volume_info.get(
            "ratingsCount"
        )

        image_links = volume_info.get("imageLinks", {})

        google_thumbnail_url = image_links.get("thumbnail")

        # Если Google вернул HTTP-ссылку,
        # заменяем её на защищённую HTTPS-ссылку.
        if google_thumbnail_url is not None:
            google_thumbnail_url = (
                google_thumbnail_url.replace(
                    "http://",
                    "https://",
                )
            )

        google_print_type = normalize_text(
            volume_info.get("printType")
        )

        # Собираем одну нормализованную запись кандидата.
        candidate = {
            "google_volume_id": google_volume_id,
            "google_title": google_title,
            "google_subtitle": google_subtitle,
            "google_authors": google_authors,
            "google_description": google_description,
            "google_categories": google_categories,
            "google_language": google_language,
            "google_primary_isbn": google_primary_isbn,
            "google_average_rating": google_average_rating,
            "google_ratings_count": google_ratings_count,
            "google_thumbnail_url": google_thumbnail_url,
            "google_print_type": google_print_type,
            "google_fetched_at": google_fetched_at,
        }

        normalized_candidates.append(candidate)

    return normalized_candidates


# ---------------------------------------------------------
# Блок 4. Проверка параметров запуска
# ---------------------------------------------------------


def positive_integer(value):
    """Разрешает использовать только целые числа больше нуля."""

    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "candidate-limit должен быть целым числом"
        ) from error

    if number <= 0:
        raise argparse.ArgumentTypeError(
            "candidate-limit должен быть больше нуля"
        )

    return number


# ---------------------------------------------------------
# Блок 5. Пакетное enrichment выбранной категории
# ---------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Обогащение книг выбранной категории "
            "через Google Books API"
        )
    )

    parser.add_argument(
        "--category",
        required=True,
        help="Категория уже загруженных BTS-книг",
    )

    parser.add_argument(
        "--candidate-limit",
        type=positive_integer,
        default=3,
        help="Количество Google-кандидатов на одну книгу",
    )

    arguments = parser.parse_args()

    bts_books = get_bts_books_by_category(
        arguments.category
    )

    if not bts_books:
        raise ValueError(
            f"В базе нет BTS-книг категории "
            f"'{arguments.category}'"
        )

    processed_books = 0
    failed_books = 0
    saved_candidates = 0

    for bts_book in bts_books:
        try:
            candidates = fetch_google_candidates(
                book_title=bts_book["title"],
                limit=arguments.candidate_limit,
            )

            save_google_candidates(
                bts_product_id=(
                    bts_book["bts_product_id"]
                ),
                candidates=candidates,
            )

            processed_books += 1
            saved_candidates += len(candidates)

            print(
                "Обогащена:",
                bts_book["title"],
                "— кандидатов:",
                len(candidates),
            )

        except httpx.HTTPError as error:
            failed_books += 1
            print(
                "Ошибка Google Books:",
                bts_book["title"],
                "—",
                error,
            )

    print("Категория:", arguments.category)
    print("Обработано книг:", processed_books)
    print("Книг с ошибкой:", failed_books)
    print("Сохранено кандидатов:", saved_candidates)
    print(
        "Всего кандидатов в базе:",
        count_google_candidates(),
    )


if __name__ == "__main__":
    main()
