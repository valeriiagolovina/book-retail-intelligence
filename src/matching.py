import argparse
import json
import re

import duckdb
from rapidfuzz import fuzz

from database import (
    count_book_matches,
    database_path,
    get_book_match_status,
    get_bts_books_by_category,
    save_book_match,
)


# ---------------------------------------------------------
# Блок 1. Нормализация текста для matching
# ---------------------------------------------------------


def normalize_for_matching(value):
    """
    Готовит текст для сравнения:

    - приводит к нижнему регистру;
    - заменяет пунктуацию пробелами;
    - убирает повторяющиеся пробелы.
    """

    if value is None:
        return None

    value = value.lower()
    value = re.sub(r"[^\w\s]", " ", value)
    value = " ".join(value.split())

    if not value:
        return None

    return value


def parse_json(value, default_value):
    """Преобразует JSON из DuckDB обратно в Python."""

    if value is None:
        return default_value

    if isinstance(value, str):
        return json.loads(value)

    return value


# ---------------------------------------------------------
# Блок 2. Чтение данных для matching
# ---------------------------------------------------------


def load_matching_data(bts_product_id):
    connection = duckdb.connect(str(database_path))

    bts_row = connection.execute(
        """
        SELECT
            bts_product_id,
            title,
            book_description,
            source_category,
            product_type
        FROM clean_bts_books
        WHERE bts_product_id = ?
        """,
        [bts_product_id],
    ).fetchone()

    candidate_rows = connection.execute(
        """
        SELECT
            google_volume_id,
            google_title,
            google_description,
            google_categories,
            google_language,
            google_print_type
        FROM google_candidates
        WHERE bts_product_id = ?
        """,
        [bts_product_id],
    ).fetchall()

    connection.close()

    if bts_row is None:
        raise ValueError(
            f"Книга BTS не найдена: {bts_product_id}"
        )

    bts_book = {
        "bts_product_id": bts_row[0],
        "title": bts_row[1],
        "book_description": bts_row[2],
        "source_category": bts_row[3],
        "product_type": bts_row[4],
    }

    candidates = []

    for row in candidate_rows:
        candidate = {
            "google_volume_id": row[0],
            "google_title": row[1],
            "google_description": row[2],
            "google_categories": parse_json(row[3], []),
            "google_language": row[4],
            "google_print_type": row[5],
        }

        candidates.append(candidate)

    return bts_book, candidates


# ---------------------------------------------------------
# Блок 3. Оценка одного кандидата
# ---------------------------------------------------------


def score_candidate(bts_book, candidate):
    result = {
        "google_volume_id": candidate["google_volume_id"],
        "google_title": candidate["google_title"],
        "title_similarity": 0,
        "title_points": 0,
        "description_similarity": 0,
        "description_points": 0,
        "category_points": 0,
        "match_score": 0,
        "status": "eligible",
    }

    # Исключаем журналы.
    if candidate["google_print_type"] == "MAGAZINE":
        result["status"] = "rejected_by_print_type"
        return result

    # Для MVP разрешаем только английские издания.
    google_language = candidate["google_language"]

    if (
        google_language is not None
        and google_language != "en"
    ):
        result["status"] = "rejected_by_language"
        return result

    # Сравниваем названия.
    bts_title = normalize_for_matching(
        bts_book["title"]
    )

    google_title = normalize_for_matching(
        candidate["google_title"]
    )

    if bts_title is None or google_title is None:
        result["status"] = "rejected_by_title"
        return result

    title_similarity = fuzz.ratio(
        bts_title,
        google_title,
    )

    result["title_similarity"] = round(
        title_similarity,
        2,
    )

    if title_similarity == 100:
        result["title_points"] = 60
    elif title_similarity >= 90:
        result["title_points"] = 50
    elif title_similarity >= 75:
        result["title_points"] = 30
    else:
        result["status"] = "rejected_by_title"
        return result

    # Сравниваем описания.
    bts_description = normalize_for_matching(
        bts_book["book_description"]
    )

    google_description = normalize_for_matching(
        candidate["google_description"]
    )

    if (
        bts_description is not None
        and google_description is not None
    ):
        description_similarity = fuzz.token_set_ratio(
            bts_description,
            google_description,
        )

        result["description_similarity"] = round(
            description_similarity,
            2,
        )

        if description_similarity >= 70:
            result["description_points"] = 25
        elif description_similarity >= 40:
            result["description_points"] = 10

    # Сравниваем категории.
    bts_category = normalize_for_matching(
        bts_book["source_category"]
    )

    google_categories = [
        normalize_for_matching(category)
        for category in candidate["google_categories"]
    ]

    if (
        bts_category is not None
        and bts_category in google_categories
    ):
        result["category_points"] = 15

    result["match_score"] = (
        result["title_points"]
        + result["description_points"]
        + result["category_points"]
    )

    # Неизвестный язык запрещает автоматический выбор.
    if google_language is None:
        result["status"] = "eligible_language_unknown"

    return result


# ---------------------------------------------------------
# Блок 4. Выбор лучшего кандидата
# ---------------------------------------------------------


def match_book(bts_book, candidates):
    results = []

    for candidate in candidates:
        result = score_candidate(
            bts_book,
            candidate,
        )

        results.append(result)

    eligible_results = [
        result
        for result in results
        if result["status"].startswith("eligible")
    ]

    eligible_results.sort(
        key=lambda result: result["match_score"],
        reverse=True,
    )

    if not eligible_results:
        return results, None, "unmatched"

    best_candidate = eligible_results[0]
    best_score = best_candidate["match_score"]

    if len(eligible_results) > 1:
        second_score = eligible_results[1]["match_score"]
        score_difference = best_score - second_score
    else:
        score_difference = None

    language_is_unknown = (
        best_candidate["status"]
        == "eligible_language_unknown"
    )

    if language_is_unknown:
        final_status = "needs_review"

    elif (
        best_score >= 75
        and (
            score_difference is None
            or score_difference >= 10
        )
    ):
        final_status = "matched_auto"

    elif (
        best_score >= 50
        or (
            score_difference is not None
            and score_difference < 10
        )
    ):
        final_status = "needs_review"

    else:
        final_status = "unmatched"

    return results, best_candidate, final_status


# ---------------------------------------------------------
# Блок 5. Расчёт и сохранение решения одной книги
# ---------------------------------------------------------


def process_book(bts_product_id):
    bts_book, candidates = load_matching_data(
        bts_product_id
    )

    results, best_candidate, final_status = match_book(
        bts_book,
        candidates,
    )

    # Получаем баллы допущенных кандидатов.
    eligible_scores = sorted(
        [
            result["match_score"]
            for result in results
            if result["status"].startswith("eligible")
        ],
        reverse=True,
    )

    if best_candidate is None:
        suggested_google_volume_id = None
        match_score = None
        second_best_score = None
        score_difference = None
    else:
        suggested_google_volume_id = (
            best_candidate["google_volume_id"]
        )

        match_score = best_candidate["match_score"]

        if len(eligible_scores) > 1:
            second_best_score = eligible_scores[1]
            score_difference = (
                match_score - second_best_score
            )
        else:
            second_best_score = None
            score_difference = None

    # Сохраняем одно текущее решение для книги BTS.
    save_book_match(
        bts_product_id=bts_product_id,
        suggested_google_volume_id=(
            suggested_google_volume_id
        ),
        match_score=match_score,
        second_best_score=second_best_score,
        score_difference=score_difference,
        match_status=final_status,
    )

    if best_candidate is None:
        suggested_text = "нет"
    else:
        suggested_text = (
            f'{best_candidate["google_volume_id"]} — '
            f'{best_candidate["google_title"]}'
        )

    print("Книга:", bts_book["title"])
    print("Кандидатов:", len(candidates))
    print("Предложенный кандидат:", suggested_text)
    print("Лучший score:", match_score)
    print("Итоговый статус:", final_status)
    print()

    return final_status


# ---------------------------------------------------------
# Блок 6. Пакетный matching выбранной категории
# ---------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Matching Google-кандидатов для книг "
            "выбранной категории"
        )
    )

    parser.add_argument(
        "--category",
        required=True,
        help="Категория уже обогащённых BTS-книг",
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

    processed_count = 0
    manual_skipped_count = 0

    for bts_book in bts_books:
        current_status = get_book_match_status(
            bts_book["bts_product_id"]
        )

        # Не затираем решение, уже подтверждённое человеком.
        if current_status == "matched_manual":
            manual_skipped_count += 1
            print(
                "Пропущена (подтверждена вручную):",
                bts_book["title"],
            )
            print()
            continue

        process_book(bts_book["bts_product_id"])
        processed_count += 1

    print("Категория:", arguments.category)
    print("Рассчитано решений:", processed_count)
    print(
        "Сохранено ручных решений:",
        manual_skipped_count,
    )
    print(
        "Решений matching в базе:",
        count_book_matches(),
    )


if __name__ == "__main__":
    main()
