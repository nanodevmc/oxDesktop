"""Message hooks backed by the client's existing message events."""

from isolated_input_hooks import InputClass, InputHooks, InputMethod, MESSAGE_CLASSES


class _Owner:
    def __init__(self, owner, account):
        self._owner = owner
        self._account = account

    def getClass(self):
        return self._owner

    def getCurrentAccount(self):
        return self._account


class _Param:
    def __init__(self, owner, method, args, account):
        self.method = InputMethod(owner, method)
        self.thisObject = _Owner(owner, account)
        self.args = list(args)
        self.returnEarly = False
        self._result = None

    def setResult(self, value):
        self._result = value
        self.returnEarly = True

    def getResult(self):
        return self._result

    def getResultOrThrowable(self):
        return self._result

    def getArgs(self):
        return self.args

    def getThisObject(self):
        return self.thisObject


class _Messages(list):
    def size(self):
        return len(self)

    def get(self, index):
        return self[index]


class _Message:
    def __init__(self, value):
        self.messageOwner = value
        self.__dict__.update(value.__dict__)

    def getId(self):
        return self.id


class MessageHooks(InputHooks):
    def _before(self, owner_name, method, args, account):
        entries = sorted(
            (entry for entry in self._entries if entry[1] == (owner_name, method)),
            key=lambda entry: -entry[3])
        if not entries:
            return None, []
        param = _Param(InputClass(owner_name), method, args, account)
        called = []
        for entry in entries:
            called.append(entry)
            handler = entry[2]
            replace = getattr(handler, "replace_hooked_method", None)
            before = getattr(handler, "before_hooked_method", None)
            if callable(replace):
                param.setResult(replace(param))
            elif callable(before):
                before(param)
            elif callable(handler):
                handler(param)
            if param.returnEarly:
                break
        return param, called

    def invoke(self, owner_name, method, args, account, original):
        param, called = self._before(owner_name, method, args, account)
        if param is None:
            return original(*args)
        if not param.returnEarly:
            param._result = original(*param.args)
        for _, _, handler, _ in reversed(called):
            after = getattr(handler, "after_hooked_method", None)
            if callable(after):
                after(param)
        return param.getResult()

    def send(self, params, account):
        param, _ = self._before("SendMessagesHelper", "sendMessage", [params], account)
        return param

    def incoming(self, message, account):
        dialog = int(message.dialog_id or 0)
        param, called = self._before(
            "MessagesController", "processNewMessages",
            [_Messages([_Message(message)]), dialog, False, False], account)
        if param is None or param.returnEarly:
            return
        for _, _, handler, _ in reversed(called):
            after = getattr(handler, "after_hooked_method", None)
            if callable(after):
                after(param)
