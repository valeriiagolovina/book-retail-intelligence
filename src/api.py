import json
from datetime import datetime

import duckdb
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from database import database_path


# ---------------------------------------------------------
# Блок 1. Схемы ответов API
# ---------------------------------------------------------


class PriceResponse(BaseModel):
    amount: float
    currency: str


class BookResponse(BaseModel):
    book_id: str
    title: str
    authors: list[str]
    category: str | None
    image_url: str | None
    original_price: PriceResponse
    converted_price: PriceResponse


class HealthResponse(BaseModel):
    status: str
    canonical_books: int
    book_prices: int
    exchange_rates: int


class AvailabilityResponse(BaseModel):
    in_stock: bool | None
    stock_quantity: int | None


class RatingResponse(BaseModel):
    value: float | None
    count: int | None


class RatingsResponse(BaseModel):
    books_to_scrape: RatingResponse
    google_books: RatingResponse


class SourcesResponse(BaseModel):
    bts_product_id: str
    google_volume_id: str
    source_url: str
    bts_scraped_at: datetime
    google_fetched_at: datetime
    canonical_updated_at: datetime


class BookDetailResponse(BaseModel):
    book_id: str
    title: str
    description: str | None
    authors: list[str]
    primary_isbn: dict | None
    category: str | None
    language: str | None
    image_url: str | None
    availability: AvailabilityResponse
    ratings: RatingsResponse
    prices: dict[str, float]
    sources: SourcesResponse


# ---------------------------------------------------------
# Блок 2. Создание приложения FastAPI
# ---------------------------------------------------------


app = FastAPI(
    title="Book Retail Intelligence API",
    description="API книг и цен в разных валютах",
    version="0.5.0",
)


SUPPORTED_CURRENCIES = {
    "GBP",
    "BRL",
    "EUR",
    "USD",
}


# ---------------------------------------------------------
# Блок 3. Общие функции
# ---------------------------------------------------------


def validate_currency(currency):
    """Проверяет валюту и возвращает её в верхнем регистре."""

    requested_currency = currency.upper()

    if requested_currency not in SUPPORTED_CURRENCIES:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported currency. "
                "Use GBP, BRL, EUR or USD."
            ),
        )

    return requested_currency


def build_book_response(row, requested_currency):
    """Превращает строку DuckDB в понятный ответ API."""

    (
        book_id,
        title,
        authors,
        category,
        image_url,
        original_amount,
        converted_amount,
    ) = row

    if isinstance(authors, str):
        authors = json.loads(authors)

    return {
        "book_id": book_id,
        "title": title,
        "authors": authors,
        "category": category,
        "image_url": image_url,
        "original_price": {
            "amount": float(original_amount),
            "currency": "GBP",
        },
        "converted_price": {
            "amount": float(converted_amount),
            "currency": requested_currency,
        },
    }


# ---------------------------------------------------------
# Блок 4. Технические endpoint'ы
# ---------------------------------------------------------


@app.get(
    "/",
    summary="Проверить, что API запущен",
)
def read_root():
    return {
        "message": "Book Retail Intelligence API is running"
    }


@app.get(
    "/health",
    response_model=HealthResponse,
    summary="Проверить API и базу данных",
    responses={
        503: {
            "description": "База данных недоступна"
        }
    },
)
def read_health():
    try:
        connection = duckdb.connect(str(database_path))

        canonical_books = connection.execute(
            "SELECT COUNT(*) FROM canonical_books"
        ).fetchone()[0]

        book_prices = connection.execute(
            "SELECT COUNT(*) FROM book_prices"
        ).fetchone()[0]

        exchange_rates = connection.execute(
            "SELECT COUNT(*) FROM exchange_rates"
        ).fetchone()[0]

        connection.close()

    except duckdb.Error as error:
        raise HTTPException(
            status_code=503,
            detail="Database is unavailable.",
        ) from error

    return {
        "status": "ok",
        "canonical_books": canonical_books,
        "book_prices": book_prices,
        "exchange_rates": exchange_rates,
    }


# ---------------------------------------------------------
# Блок 5. Получение списка книг
# ---------------------------------------------------------


@app.get(
    "/api/books",
    response_model=list[BookResponse],
    summary="Получить список книг",
    description=(
        "Возвращает книги с ценой в выбранной валюте. "
        "Поддерживает фильтр по категории и limit."
    ),
    responses={
        400: {
            "description": "Валюта не поддерживается"
        },
        422: {
            "description": "Некорректные параметры запроса"
        },
    },
)
def get_books(
    currency: str = Query(
        default="GBP",
        description="Валюта: GBP, BRL, EUR или USD",
    ),
    category: str | None = Query(
        default=None,
        description="Точное название категории",
    ),
    limit: int | None = Query(
        default=None,
        gt=0,
        description="Максимальное количество книг",
    ),
):
    requested_currency = validate_currency(currency)

    connection = duckdb.connect(str(database_path))

    sql_query = """
        SELECT
            c.canonical_book_id,
            c.title,
            c.authors,
            c.category,
            c.image_url,
            c.price_gbp,
            p.amount

        FROM canonical_books AS c

        JOIN book_prices AS p
            ON p.canonical_book_id =
                c.canonical_book_id

        WHERE p.currency = ?
    """

    query_parameters = [requested_currency]

    if category:
        sql_query += """
            AND LOWER(c.category) = LOWER(?)
        """
        query_parameters.append(category)

    sql_query += """
        ORDER BY c.title
    """

    if limit is not None:
        sql_query += """
            LIMIT ?
        """
        query_parameters.append(limit)

    rows = connection.execute(
        sql_query,
        query_parameters,
    ).fetchall()

    connection.close()

    return [
        build_book_response(row, requested_currency)
        for row in rows
    ]


# ---------------------------------------------------------
# Блок 6. Получение одной книги
# ---------------------------------------------------------


@app.get(
    "/api/books/{book_id}",
    response_model=BookDetailResponse,
    summary="Получить полную карточку книги",
    responses={
        404: {
            "description": "Книга не найдена"
        },
    },
)
def get_book(
    book_id: str,
):
    connection = duckdb.connect(str(database_path))

    row = connection.execute(
        """
        SELECT
            c.canonical_book_id,
            c.bts_product_id,
            c.google_volume_id,
            c.title,
            c.description,
            c.authors,
            c.primary_isbn,
            c.category,
            c.google_edition_language,
            c.image_url,
            c.is_in_stock,
            c.stock_quantity,
            c.bts_rating,
            c.bts_reviews_count,
            c.google_rating,
            c.google_ratings_count,
            c.source_url,
            c.bts_scraped_at,
            c.google_fetched_at,
            c.canonical_updated_at

        FROM canonical_books AS c
        WHERE c.canonical_book_id = ?
        """,
        [book_id],
    ).fetchone()

    if row is None:
        connection.close()
        raise HTTPException(
            status_code=404,
            detail="Book not found.",
        )

    price_rows = connection.execute(
        """
        SELECT currency, amount
        FROM book_prices
        WHERE canonical_book_id = ?
        ORDER BY currency
        """,
        [book_id],
    ).fetchall()

    connection.close()

    (
        canonical_book_id,
        bts_product_id,
        google_volume_id,
        title,
        description,
        authors,
        primary_isbn,
        category,
        language,
        image_url,
        is_in_stock,
        stock_quantity,
        bts_rating,
        bts_reviews_count,
        google_rating,
        google_ratings_count,
        source_url,
        bts_scraped_at,
        google_fetched_at,
        canonical_updated_at,
    ) = row

    if isinstance(authors, str):
        authors = json.loads(authors)

    if isinstance(primary_isbn, str):
        primary_isbn = json.loads(primary_isbn)

    prices = {
        currency: float(amount)
        for currency, amount in price_rows
    }

    return {
        "book_id": canonical_book_id,
        "title": title,
        "description": description,
        "authors": authors,
        "primary_isbn": primary_isbn,
        "category": category,
        "language": language,
        "image_url": image_url,
        "availability": {
            "in_stock": is_in_stock,
            "stock_quantity": stock_quantity,
        },
        "ratings": {
            "books_to_scrape": {
                "value": bts_rating,
                "count": bts_reviews_count,
            },
            "google_books": {
                "value": google_rating,
                "count": google_ratings_count,
            },
        },
        "prices": prices,
        "sources": {
            "bts_product_id": bts_product_id,
            "google_volume_id": google_volume_id,
            "source_url": source_url,
            "bts_scraped_at": bts_scraped_at,
            "google_fetched_at": google_fetched_at,
            "canonical_updated_at": canonical_updated_at,
        },
    }


# ---------------------------------------------------------
# Блок 7. Получение категорий
# ---------------------------------------------------------


@app.get(
    "/api/categories",
    response_model=list[str],
    summary="Получить категории книг",
)
def get_categories():
    connection = duckdb.connect(str(database_path))

    rows = connection.execute(
        """
        SELECT DISTINCT category
        FROM canonical_books
        WHERE category IS NOT NULL
        ORDER BY category
        """
    ).fetchall()

    connection.close()

    return [category for (category,) in rows]
