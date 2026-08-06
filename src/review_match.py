from datetime import datetime, timezone

import duckdb

from database import database_path


# ---------------------------------------------------------
# Блок 1. Выбираем книгу BTS для проверки
# ---------------------------------------------------------


bts_product_id = "bts_a897fe39b1053632"

connection = duckdb.connect(str(database_path))


# ---------------------------------------------------------
# Блок 2. Получаем текущее предложение matching
# ---------------------------------------------------------


match_row = connection.execute(
    """
    SELECT
        suggested_google_volume_id,
        match_score,
        match_status
    FROM book_matches
    WHERE bts_product_id = ?
    """,
    [bts_product_id],
).fetchone()

if match_row is None:
    connection.close()

    raise ValueError(
        "Для этой книги результат matching не найден"
    )


print("Предложение алгоритма:")
print("Google ID:", match_row[0])
print("Баллы:", match_row[1])
print("Статус:", match_row[2])
print()


# ---------------------------------------------------------
# Блок 3. Показываем всех кандидатов
# ---------------------------------------------------------


candidate_rows = connection.execute(
    """
    SELECT
        google_volume_id,
        google_title,
        google_language
    FROM google_candidates
    WHERE bts_product_id = ?
    """,
    [bts_product_id],
).fetchall()

print("Кандидаты Google:")

for candidate_row in candidate_rows:
    print(
        candidate_row[0],
        "—",
        candidate_row[1],
        "— язык:",
        candidate_row[2],
    )

print()


# ---------------------------------------------------------
# Блок 4. Человек вводит выбранный Google ID
# ---------------------------------------------------------


selected_google_volume_id = input(
    "Введи Google ID подтверждённого кандидата: "
).strip()


# ---------------------------------------------------------
# Блок 5. Проверяем, что такой кандидат существует
# ---------------------------------------------------------


candidate_exists = connection.execute(
    """
    SELECT COUNT(*)
    FROM google_candidates
    WHERE
        bts_product_id = ?
        AND google_volume_id = ?
    """,
    [
        bts_product_id,
        selected_google_volume_id,
    ],
).fetchone()[0]

if candidate_exists == 0:
    connection.close()

    raise ValueError(
        "Указанный Google ID отсутствует среди кандидатов"
    )


# ---------------------------------------------------------
# Блок 6. Подтверждаем matching
# ---------------------------------------------------------


reviewed_at = datetime.now(timezone.utc)

connection.execute(
    """
    UPDATE book_matches
    SET
        selected_google_volume_id = ?,
        match_status = 'matched_manual',
        reviewed_at = ?
    WHERE bts_product_id = ?
    """,
    [
        selected_google_volume_id,
        reviewed_at,
        bts_product_id,
    ],
)

connection.close()


# ---------------------------------------------------------
# Блок 7. Показываем результат
# ---------------------------------------------------------


print()
print("Matching подтверждён вручную")
print("BTS ID:", bts_product_id)
print("Google ID:", selected_google_volume_id)
print("Статус: matched_manual")