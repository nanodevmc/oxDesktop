import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

LIMITS = {
    "owner": (15, 8, 9, True),
    "developer": (15, 8, 9, True),
    "official": (15, 7, 9, True),
    "extera": (12, 7, 9, True),
    "bughelper": (12, 5, 6, False),
    "donor": (5, 4, 5, False),
    "custom": (5, 3, 4, False),
    "trusted": (15, 4, 5, False),
}
DEFAULTS = {
    "owner": (12, 4, 8), "developer": (5, 6, 4),
    "official": (9, 5, 3), "extera": (0, 1, 3),
    "bughelper": (11, 2, 2), "donor": (2, 3, 4),
    "custom": (1, 1, 3), "trusted": (14, 3, 4),
}


def valid(role, value):
    if role not in LIMITS or not isinstance(value, dict):
        return False
    models, outfits, palettes, custom = LIMITS[role]
    def integer(key, upper):
        return type(value.get(key)) is int and 0 <= value[key] < upper
    color = value.get("color")
    return (integer("model", models) and integer("outfit", outfits)
            and integer("palette", palettes) and integer("size", 3)
            and type(value.get("motion")) is bool
            and type(color) is int
            and (color == -1 or (custom and 0 <= color <= 0xffffff)))


def defaults(role):
    model, outfit, palette = DEFAULTS[role]
    return dict(model=model, outfit=outfit, palette=palette,
                color=-1, motion=True, size=1)


def decode(payload):
    match = re.fullmatch(r"pet1_(\d{1,2})_(\d)_(\d)_(x|[0-9a-f]{6})_([01])_([0-2])",
                         payload, re.IGNORECASE)
    if not match:
        raise ValueError("Invalid link")
    model, outfit, palette, color, motion, size = match.groups()
    return dict(model=int(model), outfit=int(outfit), palette=int(palette),
                color=-1 if color.lower() == "x" else int(color, 16),
                motion=motion == "1", size=int(size))


class RequestError(Exception):
    def __init__(self, status):
        self.status = status


def request(url, data=None, headers=None, method=None):
    body = None if data is None else json.dumps(data).encode()
    h = {"Accept": "application/json", "User-Agent": "oxDesktop-companions"}
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise RequestError(413)
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        raise RequestError(error.code) from None
    except (OSError, ValueError):
        raise RequestError(503) from None


class CompanionBot:
    def __init__(self, telegram_token, github_token,
                 repo="nanodevmc/oxDesktop", branch="companion-data"):
        self.telegram_token = telegram_token
        self.github_token = github_token
        self.repo = repo
        self.branch = branch
        self.pending_color = set()

    def telegram(self, method, data):
        return request("https://api.telegram.org/bot" + self.telegram_token
                       + "/" + method, data)

    def github(self, path, data=None, method=None):
        headers = {"Authorization": "Bearer " + self.github_token,
                   "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}
        return request("https://api.github.com/repos/" + self.repo
                       + "/contents/" + path, data, headers, method)

    def role(self, user_id):
        obj = self.github("badges.json?ref=main")
        registry = json.loads(base64.b64decode(obj["content"]))
        for user in registry.get("users", []):
            if str(user.get("id")) == str(user_id):
                role = str(user.get("type", "")).lower()
                return role if role in LIMITS else None
        return None

    def profile(self, user_id, role):
        path = "companions/" + str(user_id) + ".json"
        try:
            obj = self.github(path + "?ref=" + urllib.parse.quote(self.branch, safe=""))
            profile = json.loads(base64.b64decode(obj["content"]))
            value = profile.get("appearance")
            return value if profile.get("role") == role and valid(role, value) else defaults(role)
        except RequestError as error:
            if error.status == 404:
                return defaults(role)
            raise

    def publish(self, user_id, role, value):
        if self.role(user_id) != role or not valid(role, value):
            raise ValueError("Unavailable for this badge")
        path = "companions/" + str(user_id) + ".json"
        document = {"version": 1, "id": str(user_id), "role": role, "appearance": value}
        content = base64.b64encode(
            (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()
        ).decode()
        for attempt in range(3):
            sha = None
            try:
                sha = self.github(path + "?ref=" + urllib.parse.quote(self.branch, safe=""))["sha"]
            except RequestError as error:
                if error.status != 404:
                    raise
            data = {"message": "Update companion for " + str(user_id),
                    "content": content, "branch": self.branch}
            if sha:
                data["sha"] = sha
            try:
                self.github(path, data, "PUT")
                return
            except RequestError as error:
                if error.status not in (409, 422) or attempt == 2:
                    raise

    def send(self, chat, text, rows=None):
        data = {"chat_id": chat, "text": text}
        if rows:
            data["reply_markup"] = {"inline_keyboard": rows}
        self.telegram("sendMessage", data)

    def menu(self, chat, role, value):
        models, outfits, palettes, custom = LIMITS[role]
        rows = [
            [{"text": "Модель", "callback_data": "p:menu:model"},
             {"text": "Наряд", "callback_data": "p:menu:outfit"}],
            [{"text": "Цвет", "callback_data": "p:menu:palette"},
             {"text": "Размер", "callback_data": "p:menu:size"}],
            [{"text": "Анимация: " + ("вкл" if value["motion"] else "выкл"),
              "callback_data": "p:toggle:motion"}],
            [{"text": "Сбросить", "callback_data": "p:reset"}],
        ]
        if custom:
            rows.insert(2, [{"text": "Свой цвет", "callback_data": "p:color"}])
        self.send(chat, "Питомец · " + role + "\nИзменения публикуются сразу.", rows)

    def handle(self, update):
        callback = update.get("callback_query")
        message = (callback or {}).get("message") if callback else update.get("message")
        if not message or message.get("chat", {}).get("type") != "private":
            return False
        sender = (callback or message).get("from", {})
        uid = sender.get("id")
        chat = message["chat"].get("id")
        if type(uid) is not int or uid <= 0 or chat != uid or sender.get("is_bot"):
            return False
        text = message.get("text", "") if not callback else ""
        data = callback.get("data", "") if callback else ""
        if callback and not data.startswith("p:"):
            return False
        if not callback and not (text.startswith("/start") or text.startswith("/customize")
                                 or text.startswith("/reset") or uid in self.pending_color):
            return False
        if callback:
            self.telegram("answerCallbackQuery", {"callback_query_id": callback["id"]})
        try:
            role = self.role(uid)
            if not role:
                self.pending_color.discard(uid)
                self.send(chat, "У вас нет подходящего значка. Если это ошибка, обновите клиент "
                           "и повторите попытку после обновления реестра.")
                return True
            value = self.profile(uid, role)
            changed = False
            if text.startswith("/start"):
                parts = text.split(maxsplit=1)
                if len(parts) == 2 and parts[1].startswith("pet1_"):
                    value = decode(parts[1])
                    changed = True
            elif text.startswith("/reset") or data == "p:reset":
                value = defaults(role)
                changed = True
            elif data == "p:toggle:motion":
                value["motion"] = not value["motion"]
                changed = True
            elif data == "p:color" and LIMITS[role][3]:
                self.pending_color.add(uid)
                self.send(chat, "Отправьте цвет в формате #RRGGBB.")
                return True
            elif uid in self.pending_color and not callback:
                self.pending_color.discard(uid)
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", text):
                    self.send(chat, "Неверный цвет. Откройте настройку цвета ещё раз.")
                    return True
                value["color"] = int(text[1:], 16)
                changed = True
            elif data.startswith("p:menu:"):
                key = data.removeprefix("p:menu:")
                bounds = dict(zip(("model", "outfit", "palette"), LIMITS[role][:3]))
                bounds["size"] = 3
                if key not in bounds:
                    return True
                self.send(chat, "Выберите значение", [
                    [{"text": str(i + 1) + (" ✓" if value[key] == i else ""),
                      "callback_data": "p:set:" + key + ":" + str(i)}]
                    for i in range(bounds[key])
                ])
                return True
            elif data.startswith("p:set:"):
                match = re.fullmatch(r"p:set:(model|outfit|palette|size):(\d{1,2})", data)
                if not match:
                    return True
                key, number = match.groups()
                value[key] = int(number)
                if key == "palette":
                    value["color"] = -1
                changed = True
            if changed:
                if not valid(role, value):
                    self.send(chat, "Эти настройки недоступны для вашего значка.")
                    return True
                self.publish(uid, role, value)
                self.send(chat, "Настройки опубликованы. Другие клиенты скоро их загрузят.")
            self.menu(chat, role, value)
        except (RequestError, ValueError, KeyError, TypeError):
            self.send(chat, "Не удалось обновить настройки. Попробуйте позже.")
        return True

    def run(self):
        offset = 0
        while True:
            try:
                result = self.telegram("getUpdates", {"offset": offset, "timeout": 10,
                    "allowed_updates": ["message", "callback_query"]})
                for update in result.get("result", []):
                    self.handle(update)
                    offset = update["update_id"] + 1
            except RequestError:
                time.sleep(3)


if __name__ == "__main__":
    import os
    CompanionBot(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["GITHUB_TOKEN"],
                 os.environ.get("GITHUB_REPOSITORY", "nanodevmc/oxDesktop"),
                 os.environ.get("COMPANION_DATA_BRANCH", "companion-data")).run()
