from datetime import datetime, timezone
from decimal import Decimal

import httpx

from database import (
    count_exchange_rates,
    save_exchange_rates,
)


# ---------------------------------------------------------
# Блок 1. Настройки запроса
# ---------------------------------------------------------


API_URL = "https://api.frankfurter.dev/v2/rates"

BASE_CURRENCY = "GBP"
QUOTE_CURRENCIES = "BRL,EUR,USD"


# ---------------------------------------------------------
# Блок 2. Получение и нормализация курсов
# ---------------------------------------------------------


def fetch_exchange_rates():
    params = {
        "base": BASE_CURRENCY,
        "quotes": QUOTE_CURRENCIES,
    }

    # Отправляем GET-запрос во Frankfurter.
    response = httpx.get(
        API_URL,
        params=params,
        timeout=10,
    )

    # Останавливаем программу, если API вернул ошибку.
    response.raise_for_status()

    # Превращаем JSON-ответ в данные Python.
    api_rates = response.json()

    # Запоминаем момент получения ответа.
    fetched_at = (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )

    normalized_rates = []

    # Превращаем ответ API в записи нашей модели.
    for api_rate in api_rates:
        normalized_rate = {
            "rate_date": api_rate["date"],
            "base_currency": api_rate["base"],
            "quote_currency": api_rate["quote"],
            "exchange_rate": Decimal(
                str(api_rate["rate"])
            ),
            "fetched_at": fetched_at,
        }

        normalized_rates.append(normalized_rate)

    return normalized_rates


# ---------------------------------------------------------
# Блок 3. Запуск программы
# ---------------------------------------------------------


if __name__ == "__main__":
    rates = fetch_exchange_rates()

    # Передаём нормализованные записи в database.py.
    save_exchange_rates(rates)

    print(f"Сохранено курсов: {len(rates)}")
    print(
        "Всего курсов в базе:",
        count_exchange_rates(),
    )

    for rate in rates:
        print(
            f'{rate["base_currency"]} → '
            f'{rate["quote_currency"]}: '
            f'{rate["exchange_rate"]}'
        )