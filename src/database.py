import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb


# ---------------------------------------------------------
# Блок 1. Расположение базы
# ---------------------------------------------------------


project_directory = Path(__file__).parent.parent

data_directory = project_directory / "data"
data_directory.mkdir(exist_ok=True)

database_path = data_directory / "book_retail.duckdb"


# ---------------------------------------------------------
# Блок 2. Подготовка JSON-полей
# ---------------------------------------------------------


def serialize_json(value):
    """Преобразует список или объект Python в JSON."""

    if value is None:
        return None

    return json.dumps(
        value,
        ensure_ascii=False,
    )


# ---------------------------------------------------------
# Блок 3. Создание таблиц
# ---------------------------------------------------------


def initialize_database():
    connection = duckdb.connect(str(database_path))

    # Нормализованные товары Books to Scrape.
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS clean_bts_books (
            bts_product_id VARCHAR PRIMARY KEY,
            title VARCHAR NOT NULL,
            display_price_gbp DECIMAL(10, 2) NOT NULL,
            book_description VARCHAR,
            image_url VARCHAR,
            source_upc VARCHAR,
            source_url VARCHAR NOT NULL,
            source_category VARCHAR,
            price_excl_tax_gbp DECIMAL(10, 2),
            price_incl_tax_gbp DECIMAL(10, 2),
            tax_gbp DECIMAL(10, 2),
            availability_text VARCHAR,
            is_in_stock BOOLEAN,
            stock_quantity INTEGER,
            source_rating INTEGER,
            product_type VARCHAR,
            number_of_reviews INTEGER,
            scraped_at TIMESTAMPTZ NOT NULL
        )
        """
    )

    # Кандидаты Google Books для каждой книги BTS.
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS google_candidates (
            bts_product_id VARCHAR NOT NULL,
            google_volume_id VARCHAR NOT NULL,
            google_title VARCHAR NOT NULL,
            google_subtitle VARCHAR,
            google_authors JSON,
            google_description VARCHAR,
            google_categories JSON,
            google_language VARCHAR,
            google_primary_isbn JSON,
            google_average_rating DECIMAL(2, 1),
            google_ratings_count INTEGER,
            google_thumbnail_url VARCHAR,
            google_print_type VARCHAR,
            google_fetched_at TIMESTAMPTZ NOT NULL,

            PRIMARY KEY (
                bts_product_id,
                google_volume_id
            )
        )
        """
    )

    # Результат сопоставления BTS и Google Books.
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS book_matches (
            bts_product_id VARCHAR PRIMARY KEY,
            suggested_google_volume_id VARCHAR,
            selected_google_volume_id VARCHAR,
            match_score INTEGER,
            second_best_score INTEGER,
            score_difference INTEGER,
            match_status VARCHAR NOT NULL,
            matched_at TIMESTAMPTZ NOT NULL,
            reviewed_at TIMESTAMPTZ
        )
        """
    )

    # Курсы валют, полученные от Frankfurter.
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS exchange_rates (
            rate_date DATE NOT NULL,
            base_currency VARCHAR NOT NULL,
            quote_currency VARCHAR NOT NULL,
            exchange_rate DECIMAL(18, 8) NOT NULL,
            fetched_at TIMESTAMPTZ NOT NULL,

            PRIMARY KEY (
                rate_date,
                base_currency,
                quote_currency
            )
        )
        """
    )

    connection.close()


# ---------------------------------------------------------
# Блок 4. Сохранение книги BTS
# ---------------------------------------------------------


def save_bts_book(book):
    initialize_database()

    connection = duckdb.connect(str(database_path))

    connection.execute(
        """
        INSERT INTO clean_bts_books (
            bts_product_id,
            title,
            display_price_gbp,
            book_description,
            image_url,
            source_upc,
            source_url,
            source_category,
            price_excl_tax_gbp,
            price_incl_tax_gbp,
            tax_gbp,
            availability_text,
            is_in_stock,
            stock_quantity,
            source_rating,
            product_type,
            number_of_reviews,
            scraped_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT (bts_product_id)
        DO UPDATE SET
            title = excluded.title,
            display_price_gbp = excluded.display_price_gbp,
            book_description = excluded.book_description,
            image_url = excluded.image_url,
            source_upc = excluded.source_upc,
            source_url = excluded.source_url,
            source_category = excluded.source_category,
            price_excl_tax_gbp = excluded.price_excl_tax_gbp,
            price_incl_tax_gbp = excluded.price_incl_tax_gbp,
            tax_gbp = excluded.tax_gbp,
            availability_text = excluded.availability_text,
            is_in_stock = excluded.is_in_stock,
            stock_quantity = excluded.stock_quantity,
            source_rating = excluded.source_rating,
            product_type = excluded.product_type,
            number_of_reviews = excluded.number_of_reviews,
            scraped_at = excluded.scraped_at
        """,
        [
            book["bts_product_id"],
            book["title"],
            book["display_price_gbp"],
            book["book_description"],
            book["image_url"],
            book["source_upc"],
            book["source_url"],
            book["source_category"],
            book["price_excl_tax_gbp"],
            book["price_incl_tax_gbp"],
            book["tax_gbp"],
            book["availability_text"],
            book["is_in_stock"],
            book["stock_quantity"],
            book["source_rating"],
            book["product_type"],
            book["number_of_reviews"],
            book["scraped_at"],
        ],
    )

    connection.close()


# ---------------------------------------------------------
# Блок 5. Сохранение кандидатов Google Books
# ---------------------------------------------------------


def save_google_candidates(bts_product_id, candidates):
    initialize_database()

    connection = duckdb.connect(str(database_path))

    try:
        connection.execute("BEGIN")

        # Старый список кандидатов заменяем свежим.
        connection.execute(
            """
            DELETE FROM google_candidates
            WHERE bts_product_id = ?
            """,
            [bts_product_id],
        )

        for candidate in candidates:
            connection.execute(
                """
                INSERT INTO google_candidates (
                    bts_product_id,
                    google_volume_id,
                    google_title,
                    google_subtitle,
                    google_authors,
                    google_description,
                    google_categories,
                    google_language,
                    google_primary_isbn,
                    google_average_rating,
                    google_ratings_count,
                    google_thumbnail_url,
                    google_print_type,
                    google_fetched_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    bts_product_id,
                    candidate["google_volume_id"],
                    candidate["google_title"],
                    candidate["google_subtitle"],
                    serialize_json(
                        candidate["google_authors"]
                    ),
                    candidate["google_description"],
                    serialize_json(
                        candidate["google_categories"]
                    ),
                    candidate["google_language"],
                    serialize_json(
                        candidate["google_primary_isbn"]
                    ),
                    candidate["google_average_rating"],
                    candidate["google_ratings_count"],
                    candidate["google_thumbnail_url"],
                    candidate["google_print_type"],
                    candidate["google_fetched_at"],
                ],
            )

        connection.execute("COMMIT")

    except Exception:
        connection.execute("ROLLBACK")
        raise

    finally:
        connection.close()


# ---------------------------------------------------------
# Блок 6. Сохранение результата matching
# ---------------------------------------------------------


def save_book_match(
    bts_product_id,
    suggested_google_volume_id,
    match_score,
    second_best_score,
    score_difference,
    match_status,
):
    initialize_database()

    connection = duckdb.connect(str(database_path))

    matched_at = datetime.now(timezone.utc)

    # Автоматически подтверждённый результат сразу становится
    # выбранным. При needs_review выбранный ID остаётся пустым.
    if match_status == "matched_auto":
        selected_google_volume_id = (
            suggested_google_volume_id
        )
    else:
        selected_google_volume_id = None

    connection.execute(
        """
        INSERT INTO book_matches (
            bts_product_id,
            suggested_google_volume_id,
            selected_google_volume_id,
            match_score,
            second_best_score,
            score_difference,
            match_status,
            matched_at,
            reviewed_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)

        ON CONFLICT (bts_product_id)
        DO UPDATE SET
            suggested_google_volume_id =
                excluded.suggested_google_volume_id,
            selected_google_volume_id =
                excluded.selected_google_volume_id,
            match_score = excluded.match_score,
            second_best_score = excluded.second_best_score,
            score_difference = excluded.score_difference,
            match_status = excluded.match_status,
            matched_at = excluded.matched_at,
            reviewed_at = NULL
        """,
        [
            bts_product_id,
            suggested_google_volume_id,
            selected_google_volume_id,
            match_score,
            second_best_score,
            score_difference,
            match_status,
            matched_at,
        ],
    )

    connection.close()


# ---------------------------------------------------------
# Блок 7. Счётчики для проверки
# ---------------------------------------------------------


def count_bts_books():
    initialize_database()

    connection = duckdb.connect(str(database_path))

    result = connection.execute(
        "SELECT COUNT(*) FROM clean_bts_books"
    ).fetchone()

    connection.close()

    return result[0]


def count_google_candidates():
    initialize_database()

    connection = duckdb.connect(str(database_path))

    result = connection.execute(
        "SELECT COUNT(*) FROM google_candidates"
    ).fetchone()

    connection.close()

    return result[0]


def count_book_matches():
    initialize_database()

    connection = duckdb.connect(str(database_path))

    result = connection.execute(
        "SELECT COUNT(*) FROM book_matches"
    ).fetchone()

    connection.close()

    return result[0]


# ---------------------------------------------------------
# Блок 8. Сохранение валютных курсов
# ---------------------------------------------------------


def save_exchange_rates(rates):
    initialize_database()

    connection = duckdb.connect(str(database_path))

    try:
        connection.execute("BEGIN")

        for rate in rates:
            connection.execute(
                """
                INSERT INTO exchange_rates (
                    rate_date,
                    base_currency,
                    quote_currency,
                    exchange_rate,
                    fetched_at
                )
                VALUES (?, ?, ?, ?, ?)

                ON CONFLICT (
                    rate_date,
                    base_currency,
                    quote_currency
                )
                DO UPDATE SET
                    exchange_rate = excluded.exchange_rate,
                    fetched_at = excluded.fetched_at
                """,
                [
                    rate["rate_date"],
                    rate["base_currency"],
                    rate["quote_currency"],
                    rate["exchange_rate"],
                    rate["fetched_at"],
                ],
            )

        connection.execute("COMMIT")

    except Exception:
        connection.execute("ROLLBACK")
        raise

    finally:
        connection.close()


def count_exchange_rates():
    initialize_database()

    connection = duckdb.connect(str(database_path))

    result = connection.execute(
        "SELECT COUNT(*) FROM exchange_rates"
    ).fetchone()

    connection.close()

    return result[0]


# ---------------------------------------------------------
# Блок 9. Чтение книг выбранной категории
# ---------------------------------------------------------


def get_bts_books_by_category(category):
    """Возвращает BTS-книги одной категории для enrichment."""

    initialize_database()

    connection = duckdb.connect(str(database_path))

    rows = connection.execute(
        """
        SELECT
            bts_product_id,
            title,
            source_category
        FROM clean_bts_books
        WHERE LOWER(source_category) = LOWER(?)
        ORDER BY title
        """,
        [category],
    ).fetchall()

    connection.close()

    return [
        {
            "bts_product_id": bts_product_id,
            "title": title,
            "source_category": source_category,
        }
        for (
            bts_product_id,
            title,
            source_category,
        ) in rows
    ]


def get_book_match_status(bts_product_id):
    """Возвращает текущий matching-статус книги или None."""

    initialize_database()

    connection = duckdb.connect(str(database_path))

    row = connection.execute(
        """
        SELECT match_status
        FROM book_matches
        WHERE bts_product_id = ?
        """,
        [bts_product_id],
    ).fetchone()

    connection.close()

    if row is None:
        return None

    return row[0]
