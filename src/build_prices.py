from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

import duckdb

from database import database_path


# ---------------------------------------------------------
# Блок 1. Подключение к базе
# ---------------------------------------------------------


connection = duckdb.connect(str(database_path))


# ---------------------------------------------------------
# Блок 2. Создание таблицы рассчитанных цен
# ---------------------------------------------------------


connection.execute(
    """
    CREATE TABLE IF NOT EXISTS book_prices (
        canonical_book_id VARCHAR NOT NULL,
        currency VARCHAR NOT NULL,
        amount DECIMAL(12, 2) NOT NULL,
        exchange_rate DECIMAL(18, 8) NOT NULL,
        rate_date DATE,
        rate_fetched_at TIMESTAMPTZ,
        calculated_at TIMESTAMPTZ NOT NULL,

        PRIMARY KEY (
            canonical_book_id,
            currency
        )
    )
    """
)


# ---------------------------------------------------------
# Блок 3. Получение canonical-книг
# ---------------------------------------------------------


book_rows = connection.execute(
    """
    SELECT
        canonical_book_id,
        title,
        price_gbp
    FROM canonical_books
    """
).fetchall()


# ---------------------------------------------------------
# Блок 4. Получение последних валютных курсов
# ---------------------------------------------------------


rate_rows = connection.execute(
    """
    SELECT
        quote_currency,
        exchange_rate,
        rate_date,
        fetched_at
    FROM exchange_rates

    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY quote_currency
        ORDER BY
            rate_date DESC,
            fetched_at DESC
    ) = 1
    """
).fetchall()


# ---------------------------------------------------------
# Блок 5. Расчёт и сохранение цен
# ---------------------------------------------------------


for canonical_book_id, title, price_gbp in book_rows:
    calculated_at = datetime.now(timezone.utc)

    # GBP — исходная цена, поэтому курс равен 1.
    prices = [
        {
            "currency": "GBP",
            "amount": price_gbp,
            "exchange_rate": Decimal("1"),
            "rate_date": None,
            "rate_fetched_at": None,
        }
    ]

    # Рассчитываем цены в BRL, EUR и USD.
    for (
        quote_currency,
        exchange_rate,
        rate_date,
        rate_fetched_at,
    ) in rate_rows:
        converted_amount = (
            price_gbp * exchange_rate
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

        prices.append(
            {
                "currency": quote_currency,
                "amount": converted_amount,
                "exchange_rate": exchange_rate,
                "rate_date": rate_date,
                "rate_fetched_at": rate_fetched_at,
            }
        )

    # Сохраняем каждую цену отдельной строкой.
    for price in prices:
        connection.execute(
            """
            INSERT INTO book_prices (
                canonical_book_id,
                currency,
                amount,
                exchange_rate,
                rate_date,
                rate_fetched_at,
                calculated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT (
                canonical_book_id,
                currency
            )
            DO UPDATE SET
                amount = excluded.amount,
                exchange_rate = excluded.exchange_rate,
                rate_date = excluded.rate_date,
                rate_fetched_at =
                    excluded.rate_fetched_at,
                calculated_at =
                    excluded.calculated_at
            """,
            [
                canonical_book_id,
                price["currency"],
                price["amount"],
                price["exchange_rate"],
                price["rate_date"],
                price["rate_fetched_at"],
                calculated_at,
            ],
        )

    print(
        "Цены рассчитаны:",
        canonical_book_id,
        "—",
        title,
    )


# ---------------------------------------------------------
# Блок 6. Проверка результата
# ---------------------------------------------------------


price_count = connection.execute(
    "SELECT COUNT(*) FROM book_prices"
).fetchone()[0]

connection.close()

print(
    "Количество цен в базе:",
    price_count,
)       