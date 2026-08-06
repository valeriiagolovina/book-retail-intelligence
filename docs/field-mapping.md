# Сопоставление полей

## Правила

- Source field — поле во внешнем источнике.
- Target field — поле в нашей единой модели.
- Required — обязательно ли целевое поле должно быть заполнено после Transformation и Fallback.
- Transformation — правило преобразования исходного значения.
- Fallback — что сохранить, если значение отсутствует или некорректно.

Правила маппинга тут
https://docs.google.com/spreadsheets/d/1ubfzhGTT7GakdlhbKZceBk7eL-Mr0VcdNNIQOwQlYec/edit?usp=sharing

Книжная полка работает с англоязычными изданиями. Кандидат с google_language != en автоматически не выбирается и получает статус rejected_by_language.