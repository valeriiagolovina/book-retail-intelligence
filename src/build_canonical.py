import uuid
from datetime import datetime, timezone

import duckdb

from database import database_path


# ---------------------------------------------------------
# Блок 1. Подключаемся к DuckDB
# ---------------------------------------------------------


connection = duckdb.connect(str(database_path))


# ---------------------------------------------------------
# Блок 2. Создаём таблицу canonical_books
# ---------------------------------------------------------


connection.execute(
    """
    CREATE TABLE IF NOT EXISTS canonical_books (
        canonical_book_id VARCHAR PRIMARY KEY,
        bts_product_id VARCHAR UNIQUE NOT NULL,
        google_volume_id VARCHAR NOT NULL,

        title VARCHAR NOT NULL,
        google_title VARCHAR,
        description VARCHAR,
        authors JSON NOT NULL,
        primary_isbn JSON,
        category VARCHAR,
        google_edition_language VARCHAR,
        image_url VARCHAR,

        price_gbp DECIMAL(10, 2) NOT NULL,
        is_in_stock BOOLEAN,
        stock_quantity INTEGER,

        bts_rating INTEGER,
        bts_reviews_count INTEGER,
        google_rating DECIMAL(2, 1),
        google_ratings_count INTEGER,

        source_url VARCHAR NOT NULL,
        bts_scraped_at TIMESTAMPTZ NOT NULL,
        google_fetched_at TIMESTAMPTZ NOT NULL,
        canonical_updated_at TIMESTAMPTZ NOT NULL
    )
    """
)


# ---------------------------------------------------------
# Блок 3. Получаем только подтверждённые связи
# ---------------------------------------------------------


query_result = connection.execute(
    """
    SELECT
        b.bts_product_id,
        b.title,
        b.book_description,
        b.source_category,
        b.image_url AS bts_image_url,
        b.display_price_gbp,
        b.is_in_stock,
        b.stock_quantity,
        b.source_rating,
        b.number_of_reviews,
        b.source_url,
        b.scraped_at,

        g.google_volume_id,
        g.google_title,
        g.google_description,
        g.google_authors,
        g.google_primary_isbn,
        g.google_language,
        g.google_thumbnail_url,
        g.google_average_rating,
        g.google_ratings_count,
        g.google_fetched_at

    FROM book_matches AS m

    JOIN clean_bts_books AS b
        ON b.bts_product_id = m.bts_product_id

    JOIN google_candidates AS g
        ON g.bts_product_id = m.bts_product_id
        AND g.google_volume_id =
            m.selected_google_volume_id

    WHERE
        m.match_status IN (
            'matched_auto',
            'matched_manual'
        )
        AND m.selected_google_volume_id IS NOT NULL
    """
)


# Получаем названия столбцов из SQL-ответа.
column_names = [
    description[0]
    for description in query_result.description
]

rows = query_result.fetchall()

confirmed_books = [
    dict(zip(column_names, row))
    for row in rows
]


# ---------------------------------------------------------
# Блок 4. Собираем canonical-книги
# ---------------------------------------------------------


for source_book in confirmed_books:
    bts_product_id = source_book["bts_product_id"]

    # Проверяем, создавали ли canonical ID раньше.
    existing_canonical_row = connection.execute(
        """
        SELECT canonical_book_id
        FROM canonical_books
        WHERE bts_product_id = ?
        """,
        [bts_product_id],
    ).fetchone()

    if existing_canonical_row is not None:
        # При повторном запуске используем прежний ID.
        canonical_book_id = existing_canonical_row[0]
    else:
        # Для новой canonical-книги создаём новый ID.
        canonical_book_id = f"book_{uuid.uuid4()}"

    # BTS является основным источником описания.
    # Google используется как запасной источник.
    description = (
        source_book["book_description"]
        or source_book["google_description"]
    )

    # BTS является основным источником обложки.
    # Google используется как запасной источник.
    image_url = (
        source_book["bts_image_url"]
        or source_book["google_thumbnail_url"]
    )

    # Авторы должны быть массивом.
    # Если Google не предоставил авторов, сохраняем [].
    authors = source_book["google_authors"]

    if authors is None:
        authors = "[]"

    canonical_updated_at = datetime.now(timezone.utc)


    # -----------------------------------------------------
    # Блок 5. Сохраняем или обновляем canonical-книгу
    # -----------------------------------------------------


    connection.execute(
        """
        INSERT INTO canonical_books (
            canonical_book_id,
            bts_product_id,
            google_volume_id,
            title,
            google_title,
            description,
            authors,
            primary_isbn,
            category,
            google_edition_language,
            image_url,
            price_gbp,
            is_in_stock,
            stock_quantity,
            bts_rating,
            bts_reviews_count,
            google_rating,
            google_ratings_count,
            source_url,
            bts_scraped_at,
            google_fetched_at,
            canonical_updated_at
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )

        ON CONFLICT (bts_product_id)
        DO UPDATE SET
            google_volume_id =
                excluded.google_volume_id,
            title =
                excluded.title,
            google_title =
                excluded.google_title,
            description =
                excluded.description,
            authors =
                excluded.authors,
            primary_isbn =
                excluded.primary_isbn,
            category =
                excluded.category,
            google_edition_language =
                excluded.google_edition_language,
            image_url =
                excluded.image_url,
            price_gbp =
                excluded.price_gbp,
            is_in_stock =
                excluded.is_in_stock,
            stock_quantity =
                excluded.stock_quantity,
            bts_rating =
                excluded.bts_rating,
            bts_reviews_count =
                excluded.bts_reviews_count,
            google_rating =
                excluded.google_rating,
            google_ratings_count =
                excluded.google_ratings_count,
            source_url =
                excluded.source_url,
            bts_scraped_at =
                excluded.bts_scraped_at,
            google_fetched_at =
                excluded.google_fetched_at,
            canonical_updated_at =
                excluded.canonical_updated_at
        """,
        [
            canonical_book_id,
            bts_product_id,
            source_book["google_volume_id"],
            source_book["title"],
            source_book["google_title"],
            description,
            authors,
            source_book["google_primary_isbn"],
            source_book["source_category"],
            source_book["google_language"],
            image_url,
            source_book["display_price_gbp"],
            source_book["is_in_stock"],
            source_book["stock_quantity"],
            source_book["source_rating"],
            source_book["number_of_reviews"],
            source_book["google_average_rating"],
            source_book["google_ratings_count"],
            source_book["source_url"],
            source_book["scraped_at"],
            source_book["google_fetched_at"],
            canonical_updated_at,
        ],
    )

    print(
        "Canonical-книга сохранена:",
        canonical_book_id,
        "—",
        source_book["title"],
    )


# ---------------------------------------------------------
# Блок 6. Проверяем количество canonical-книг
# ---------------------------------------------------------


canonical_count = connection.execute(
    "SELECT COUNT(*) FROM canonical_books"
).fetchone()[0]

connection.close()

print(
    "Количество canonical-книг:",
    canonical_count,
)