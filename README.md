# Book Retail Intelligence

A portfolio data product that builds a category-focused retail bookshelf. It collects product data, enriches it with bibliographic information, matches records from different sources, and publishes canonical book records with prices in multiple currencies.

The MVP pilot category is `Poetry`.

## Problem and product value

Book assortment, availability, bibliographic details, and exchange rates come from different sources and use different formats. This makes category analysis slow and unreliable.

Book Retail Intelligence creates a consistent category-level dataset that a category manager can use to inspect an assortment in a selected currency.

## Data sources

- [Books to Scrape](https://books.toscrape.com/) provides the retail product, GBP price, availability, category, and source rating.
- [Google Books API](https://developers.google.com/books) provides authors, ISBN, language, description, and cover metadata.
- [Frankfurter API](https://frankfurter.dev/) provides GBP exchange rates for BRL, EUR, and USD.

## Architecture

```text
Books to Scrape --+
                   +--> normalization --> matching --> canonical books --> prices --> FastAPI
Google Books API --+                                          ^
                                                              |
                                               Frankfurter API +
```

The pipeline performs six steps:

1. Loads books from a selected Books to Scrape category.
2. Retrieves up to three Google Books candidates for each source book.
3. Scores candidates by title, description, category, and language.
4. Builds one canonical record for every confirmed match.
5. Retrieves current exchange rates.
6. Calculates and stores prices in GBP, BRL, EUR, and USD.

Repeated runs update existing records instead of creating duplicates.

## Tech stack

- Python
- FastAPI and Pydantic
- HTTPX and Beautiful Soup
- DuckDB and SQL
- pytest
- Swagger/OpenAPI

## Project structure

```text
book-retail-intelligence/
|-- docs/                    # requirements, use cases, and mapping
|-- src/
|   |-- fetch_bts.py         # Books to Scrape ingestion
|   |-- fetch_google_books.py
|   |-- matching.py
|   |-- review_match.py
|   |-- build_canonical.py
|   |-- fetch_rates.py
|   |-- build_prices.py
|   |-- pipeline.py          # single pipeline entry point
|   |-- database.py
|   `-- api.py
|-- tests/
|   `-- test_api.py
|-- requirements.txt
`-- README.md
```

## Local setup

Python 3.12 or newer is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a local `.env` file in the project root:

```text
GOOGLE_BOOKS_API_KEY=your_api_key
```

The `.env` file is excluded from Git and must never be committed.

Run the complete pipeline:

```bash
python src/pipeline.py --category Poetry --limit 10
```

Run the API:

```bash
uvicorn api:app --app-dir src --reload
```

Open Swagger UI at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

## API

### Get books

```http
GET /api/books?category=Poetry&currency=BRL&limit=10
```

Query parameters:

- `currency`: GBP, BRL, EUR, or USD; default is GBP.
- `category`: exact category name, matched case-insensitively.
- `limit`: optional positive integer.

Example response:

```json
[
  {
    "book_id": "book_73054beb-39ea-462a-a800-17174c6987a5",
    "title": "A Light in the Attic",
    "authors": ["Shel Silverstein"],
    "category": "Poetry",
    "image_url": "https://example.com/cover.jpg",
    "original_price": {"amount": 51.77, "currency": "GBP"},
    "converted_price": {"amount": 356.84, "currency": "BRL"}
  }
]
```

### Get one book

```http
GET /api/books/{book_id}
```

Returns canonical metadata, all calculated prices, availability, ratings, and source references.

### Health check

```http
GET /health
```

## Tests

```bash
pytest -v
```

Tests use a temporary DuckDB database and never modify working data. Covered scenarios:

- API availability;
- successful book and converted-price response;
- unsupported currency;
- invalid limit;
- empty category result.

## Analysis and system-design artifacts

The project includes:

- product brief and MVP scope;
- user scenarios;
- data-source catalog;
- field mapping and normalization rules;
- canonical data model;
- matching and scoring rules;
- API contracts and query parameters.

## MVP limitations

- The pilot is limited to English-language books and one thematic category.
- Matching uses explainable heuristic scoring rather than an ML model.
- Ambiguous matches require manual review.
- DuckDB and collected data are stored locally.
- There is no authentication, user interface, scheduler, or production deployment.
