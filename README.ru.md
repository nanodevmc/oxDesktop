<p align="center">
  <img src="tools/go-utils/installer/platform/assets/delta_avatar.png" width="112" alt="Delta — аватар oxDesktop">
</p>

<h1 align="center">oxDesktop</h1>

<p align="center"><strong>Telegram Desktop, только выразительнее.</strong><br>
Неофициальный клиент Telegram для Windows и Linux. Основан на Telegram Desktop, часть идей взята из exteraGram и AyuGram.</p>

<p align="center">
  <a href="https://github.com/nanodevmc/oxDesktop/releases/latest"><img src="https://img.shields.io/github/v/release/nanodevmc/oxDesktop?style=for-the-badge&label=%D1%80%D0%B5%D0%BB%D0%B8%D0%B7&color=DA3018&labelColor=9E1F0E" alt="Последний релиз"></a>
  <a href="https://t.me/oxDesktop"><img src="https://img.shields.io/badge/Telegram-%D1%81%D0%BE%D0%BE%D0%B1%D1%89%D0%B5%D1%81%D1%82%D0%B2%D0%BE-2E70A5?style=for-the-badge&logo=telegram&logoColor=white&labelColor=182533" alt="Сообщество в Telegram"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/%D0%BB%D0%B8%D1%86%D0%B5%D0%BD%D0%B7%D0%B8%D1%8F-GPL--3.0-25272E?style=for-the-badge&labelColor=141517" alt="Лицензия GPL-3.0"></a>
</p>

<p align="center"><a href="README.md">English</a> · <strong>Русский</strong> · <a href="https://github.com/nanodevmc/oxDesktop/releases/latest">Скачать</a> · <a href="https://t.me/oxDesktop_Cl">Новости релизов</a></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/hero-dark.svg">
    <img src="docs/assets/readme/hero-light.svg" width="100%" alt="Эмблема oxDesktop рядом с окном чата: скруглённые сообщения, реакция и полупрозрачная панель ввода">
  </picture>
</p>

## Зачем oxDesktop

В oxDesktop есть всё, что вы знаете по Telegram Desktop, плюс то, чего давно просили: оформление в стиле Material 3 Expressive, больше контроля над приватностью, плагины на Python и встроенный ИИ-чат. Всё это включается по желанию. Пока вы ничего не меняли, клиент выглядит и работает как обычный Telegram.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/features-ru-dark.svg">
    <img src="docs/assets/readme/features-ru-light.svg" width="100%" alt="Шесть карточек возможностей: оформление, чаты, приватность, плагины, ИИ и OCR, сеть">
  </picture>
</p>

<details>
<summary><strong>Все возможности</strong></summary>

**Оформление**
- Отдельные настройки стекла для шапок чатов, профилей, звонков и панелей плеера
- Элементы Material 3 Expressive: скруглённые поверхности, полупрозрачная панель ввода, тональные цвета
- Настройки Material 3 и Liquid Glass, включая силу размытия
- Палитры Material You из системных цветов, текущей темы или изображения
- Отдельные настройки движения Expressive и стекла для профилей и медиапросмотрщика
- Свои акцентные цвета, темы и иконки приложения
- Форма аватаров, размер стикеров, системные шрифты и эмодзи
- Вкладку «Все чаты» можно скрыть

**Чаты**
- Ответы с цитатой, в том числе из локально сохранённых удалённых сообщений
- Отложенные посты в каналах, пересылка с другого аккаунта
- Перевод с сохранением форматирования
- Вход по токену бота из @BotFather: переписывайтесь от имени бота со всеми, кто ему пишет

**Приватность**
- Режим призрака и режим стримера
- Скрытие номера телефона, ID чатов и даты регистрации
- Просмотр скрытых участников групп и локальная история онлайна
- Скрытие архива

**Плагины**
- Движок плагинов на Python для пакетов `.plugin` и `.elyx`
- Каталог плагинов, настройки, проверка зависимостей, импорт и экспорт
- Наборы иконок `.icons`

**Значки и питомцы**
- 15 настраиваемых 3D-питомцев для подходящих значков
- Настройка из окна значка и просмотр в профиле

**ИИ и OCR**
- Встроенный ИИ-чат с выбором сервиса и модели
- Распознавание текста на картинках

**Сеть**
- oxWsProxy: WebSocket-прокси на Rust с HTTP CONNECT, MTProto-релеем, проверкой TLS и переключением маршрутов при сбое
- Ускоренная передача файлов
- Автообновления, которые можно выключить

Часть функций нужно сначала включить в настройках или подключить к ним сервис. Устанавливайте плагины из доверенных источников.

</details>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/shapes-dark.svg">
    <img src="docs/assets/readme/shapes-light.svg" width="100%" alt="">
  </picture>
</p>

## Скриншоты

<p align="center">
  <img src="docs/screenshots/chat.png" width="800" alt="Публичный чат oxDesktop">
</p>

<table>
  <tr>
    <td><img src="docs/screenshots/badge.png" width="400" alt="3D-бейдж сообщества"></td>
    <td><img src="docs/screenshots/icons.png" width="400" alt="Галерея иконок приложения"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/privacy.png" width="400" alt="Режим призрака"></td>
    <td><img src="docs/screenshots/companions.png" width="400" alt="3D-питомцы"></td>
  </tr>
</table>

## Установка

### Windows

Скачайте `oxDesktop-setup-x64.*.exe` из [последнего релиза](https://github.com/nanodevmc/oxDesktop/releases/latest) и запустите. Или установите из PowerShell (скрипт [install.ps1](install.ps1) можно сначала прочитать):

```powershell
irm https://raw.githubusercontent.com/nanodevmc/oxDesktop/main/install.ps1 | iex
```

PowerShell-скрипт поддерживает параметры `-Portable` и `-Prefix`.

### Linux

Скрипт скачивает последний релиз и добавляет oxDesktop в меню приложений:

```bash
curl -fsSL https://raw.githubusercontent.com/nanodevmc/oxDesktop/main/install.sh | sh
```

Или запустите AppImage напрямую:

```bash
chmod +x oxDesktop-linux-x64*.AppImage
./oxDesktop-linux-x64*.AppImage
```

Если сохранить `install.sh` в файл, ему можно передать `--prefix=DIR` или `--quiet`.

### Файлы релиза

| Система | Файл | Что это |
| :--- | :--- | :--- |
| Windows | `oxDesktop-setup-x64.*.exe` | Установщик |
| Windows | `oxDesktop-portable-x64.*.zip` | Портативная версия, без установки |
| Linux | `oxDesktop-linux-x64.*.AppImage` | Приложение одним файлом |
| Linux | `oxDesktop-setup-linux-x64.*` | Установщик AppImage с ярлыком в меню, `--prefix=/абсолютный/путь` и `--uninstall` (данные пользователя сохраняются) |
| Linux | `oxDesktop-linux-x64.*.tar.gz` | Архив для ручной распаковки |

Набор файлов зависит от релиза. macOS не поддерживается. Подробнее — в [руководстве по Linux](docs/building-linux.md).

## Сборка и участие

1. Соберите проект по руководству для [Windows](docs/building-win.md) или [Linux](docs/building-linux.md).
2. Получите [ключи Telegram API](docs/api_credentials.md).
3. Прочитайте [BUILD.md](BUILD.md) и [CONTRIBUTING.md](CONTRIBUTING.md).

Авторам плагинов стоит начать с [документации по плагинам](docs/plugins.html). Настройки и публикация питомцев описаны в [руководстве по питомцам](models/companions/README.md).

## Сообщество

[Сообщество в Telegram](https://t.me/oxDesktop) · [Новости релизов](https://t.me/oxDesktop_Cl) · [TikTok](https://tiktok.com/@oxDesktop) · [Разработчик](https://t.me/radoqi)

oxDesktop основан на [Telegram Desktop](https://github.com/telegramdesktop/tdesktop), часть идей взята из [exteraGram](https://github.com/exteraSquad/exteraGram) и [AyuGram](https://github.com/AyuGram/AyuGramDesktop). Лицензия — [GPL-3.0](LICENSE).
