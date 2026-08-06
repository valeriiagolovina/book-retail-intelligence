import argparse
import subprocess
import sys
from pathlib import Path


# Папка src, в которой находятся наши программы.
SRC_DIR = Path(__file__).resolve().parent


def run_step(description: str, script_name: str, arguments: list[str] | None = None):
    """
    Запускает один этап pipeline.

    description — понятное человеку название этапа.
    script_name — имя Python-файла, который нужно запустить.
    arguments — дополнительные параметры команды.
    """
    if arguments is None:
        arguments = []

    print(f"\n▶ {description}")

    command = [
        sys.executable,
        str(SRC_DIR / script_name),
        *arguments,
    ]

    subprocess.run(command, check=True)

def main():
    # Описываем параметры, которые пользователь вводит в терминале.
    parser = argparse.ArgumentParser(
        description="Загрузить и обработать книжную полку выбранной категории"
    )

    parser.add_argument(
        "--category",
        required=True,
        help="Категория Books to Scrape, например Poetry",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Сколько книг обработать",
    )

    parser.add_argument(
        "--candidate-limit",
        type=int,
        default=3,
        help="Сколько кандидатов Google Books искать для каждой книги",
    )

    args = parser.parse_args()

    # Защита от бессмысленных значений.
    if args.limit < 1:
        parser.error("--limit должен быть положительным числом")

    if args.candidate_limit < 1:
        parser.error("--candidate-limit должен быть положительным числом")

    print("Запускаем книжный pipeline")
    print(f"Категория: {args.category}")
    print(f"Количество книг: {args.limit}")

    run_step(
        "Получаем книги из Books to Scrape",
        "fetch_bts.py",
        ["--category", args.category, "--limit", str(args.limit)],
    )

    run_step(
        "Получаем кандидатов из Google Books",
        "fetch_google_books.py",
        [
            "--category",
            args.category,
            "--candidate-limit",
            str(args.candidate_limit),
        ],
    )

    run_step(
        "Сопоставляем книги",
        "matching.py",
        ["--category", args.category],
    )

    run_step(
        "Создаём единые карточки книг",
        "build_canonical.py",
    )

    run_step(
        "Получаем актуальные курсы валют",
        "fetch_rates.py",
    )

    run_step(
        "Рассчитываем цены",
        "build_prices.py",
    )

    print("\n✅ Pipeline завершён")


# Запускаем main(), только если открыли именно pipeline.py.
if __name__ == "__main__":
    main()
