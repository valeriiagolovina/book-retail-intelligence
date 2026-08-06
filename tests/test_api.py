import duckdb
import pytest
from fastapi.testclient import TestClient

import api
from api import app


client = TestClient(app)


@pytest.fixture
def test_database(tmp_path, monkeypatch):
    """
    Создаёт отдельную временную БД для одного теста.
    Рабочая база проекта не изменяется.
    """

    test_database_path = tmp_path / "test.duckdb"

    connection = duckdb.connect(str(test_database_path))

    connection.execute(
        """
        CREATE TABLE canonical_books (
            canonical_book_id VARCHAR,
            title VARCHAR,
            authors JSON,
            category VARCHAR,
            image_url VARCHAR,
            price_gbp DECIMAL(10, 2)
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE book_prices (
            canonical_book_id VARCHAR,
            currency VARCHAR,
            amount DECIMAL(10, 2)
        )
        """
    )

    connection.execute(
        """
        INSERT INTO canonical_books
        VALUES (
            'book_test_1',
            'Test Poetry Book',
            '["Test Author"]',
            'Poetry',
            'https://example.com/book.jpg',
            10.00
        )
        """
    )

    connection.execute(
        """
        INSERT INTO book_prices
        VALUES ('book_test_1', 'BRL', 68.90)
        """
    )

    connection.close()

    # В рамках теста API использует временную БД.
    monkeypatch.setattr(api, "database_path", test_database_path)

    return test_database_path


def test_root_returns_200():
    response = client.get("/")

    assert response.status_code == 200

    assert response.json() == {
        "message": "Book Retail Intelligence API is running"
    }


def test_unsupported_currency_returns_400():
    response = client.get("/api/books?currency=RUB")

    assert response.status_code == 400

    assert response.json() == {
        "detail": "Unsupported currency. Use GBP, BRL, EUR or USD."
    }


def test_invalid_limit_returns_422():
    response = client.get("/api/books?limit=0")

    assert response.status_code == 422

    error = response.json()

    assert error["detail"][0]["loc"] == ["query", "limit"]


def test_get_books_returns_converted_price(test_database):
    """
    Проверяем успешный ответ и цену в BRL.
    """

    response = client.get(
        "/api/books?category=Poetry&currency=BRL"
    )

    assert response.status_code == 200

    assert response.json() == [
        {
            "book_id": "book_test_1",
            "title": "Test Poetry Book",
            "authors": ["Test Author"],
            "category": "Poetry",
            "image_url": "https://example.com/book.jpg",
            "original_price": {
                "amount": 10.0,
                "currency": "GBP",
            },
            "converted_price": {
                "amount": 68.9,
                "currency": "BRL",
            },
        }
    ]


def test_empty_category_returns_empty_list(test_database):
    """
    Неизвестная категория — не ошибка, а пустой список.
    """

    response = client.get(
        "/api/books?category=Detective&currency=BRL"
    )

    assert response.status_code == 200
    assert response.json() == []