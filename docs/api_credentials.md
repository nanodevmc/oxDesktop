# Получение учётных данных API

Для распространения собственной сборки oxDesktop получите `api_id` и
`api_hash` на [my.telegram.org](https://my.telegram.org). Порядок получения
описан в [документации Telegram](https://core.telegram.org/api/obtaining_api_id).

Передайте значения при конфигурации CMake

```text
-D TDESKTOP_API_ID=YOUR_API_ID -D TDESKTOP_API_HASH=YOUR_API_HASH
```

Для локальной проверки можно выбрать `TDESKTOP_API_TEST=ON`. Тестовые
учётные данные имеют ограничения Telegram и не подходят для распространения.
Не публикуйте собственный `api_hash` в репозитории или журналах CI.
