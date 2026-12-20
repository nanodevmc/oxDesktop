import base64
import copy
from collections import OrderedDict
from types import SimpleNamespace

import tl_runtime

_gift_cache = OrderedDict()
_action_hooks = ("togglePinned", "setPinned", "getPinned", "reorderPinned", "reorder",
                 "reorderDone", "sendPinnedOrder", "updateGiftsUnsaved")


def gift_key(gift):
    if getattr(gift, "msg_id", None):
        return "u" + str(gift.msg_id)
    if getattr(gift, "saved_id", None):
        return "c" + str(gift.saved_id)
    return None


class StarsController:
    class GiftsList:
        INCLUDE_TYPE_UNLIMITED_FLAG = 1
        INCLUDE_TYPE_LIMITED_FLAG = 2
        INCLUDE_TYPE_UPGRADABLE_FLAG = 4
        INCLUDE_TYPE_UNIQUE_FLAG = 8
        INCLUDE_VISIBILITY_DISPLAYED_FLAG = 256
        INCLUDE_VISIBILITY_HIDDEN_FLAG = 512
        INCLUDE_TYPE_MASK = 15
        INCLUDE_VISIBILITY_MASK = 768

        def __init__(self, dialog, data):
            from oxd_java import ArrayList

            self.dialogId = dialog
            self.currentAccount = 0
            self.isCollection = False
            self.collectionId = 0
            self.loading = False
            self.endReached = not bool(getattr(data, "next_offset", None))
            self.lastOffset = getattr(data, "next_offset", None)
            self.gifts = ArrayList(data.gifts)
            self.totalCount = int(data.count)
            self._filters = self.INCLUDE_TYPE_MASK | self.INCLUDE_VISIBILITY_MASK
            self.sort_by_date = True
            self._saved_pinned = None
            self._native_action = False
            self._pin_limit = None
            self.currentRequestId = -1
            self.craftingGiftId = 0
            self.shown = False
            self._load_token = None
            self._snapshot = False

        def cancel(self):
            self._load_token = None
            if self.currentRequestId != -1:
                from tgnet_bridge import ConnectionsManager

                ConnectionsManager.getInstance(self.currentAccount).cancelRequest(
                    self.currentRequestId, True)
                self.currentRequestId = -1
            self.loading = False

        def invalidate(self, load):
            self.cancel()
            self._snapshot = False
            self.gifts.clear()
            self.lastOffset = None
            self.endReached = False
            if load or self.shown:
                self.load()

        def forCrafting(self, gift_id):
            self.craftingGiftId = int(gift_id)

        def toggleTypeIncludeFlag(self, flag):
            flag = int(flag)
            mask = self.getMask(flag)
            if not mask or flag & ~mask:
                return
            flags = (self._filters & mask) ^ flag
            if not flags:
                flags = mask & ~flag
            updated = (self._filters & ~mask) | flags
            if updated != self._filters:
                self._filters = updated
                self.invalidate(True)

        def eq(self, first, second):
            if first is None or second is None:
                return first is second
            return len(first) == len(second) and all(
                a is b for a, b in zip(first, second))

        def notifyUpdate(self):
            from oxd_android import NotificationCenter

            NotificationCenter.getInstance(self.currentAccount).postNotificationName(
                NotificationCenter.starUserGiftsLoaded, self.dialogId, self)

        def processCrafting(self, giftsToRemove, giftToAdd):
            changed = False
            for gift in giftsToRemove or ():
                gift_id = getattr(gift, "id", None)
                if gift_id is None:
                    continue
                for index, saved in enumerate(self.gifts):
                    if getattr(getattr(saved, "gift", None), "id", None) == gift_id:
                        del self.gifts[index]
                        self.totalCount = max(0, self.totalCount - 1)
                        changed = True
                        break
            if changed:
                self.notifyUpdate()
            if giftToAdd is not None:
                from tgnet_bridge import ConnectionsManager

                request = tl_runtime.TLRPC.TL_payments_getSavedStarGift(
                    stargift=[tl_runtime.TLRPC.TL_inputSavedStarGiftSlug(
                        slug=giftToAdd.slug)])

                def received(result, error=None):
                    gifts = getattr(result, "gifts", None)
                    if not gifts:
                        return
                    index = next((i for i, g in enumerate(self.gifts)
                                  if not getattr(g, "pinned_to_top", False)),
                                 len(self.gifts))
                    self.gifts.insert(index, gifts[0])
                    self.notifyUpdate()

                ConnectionsManager.getInstance(self.currentAccount).sendRequest(
                    request, received)

        def load(self, *args):
            if self._snapshot or self.loading or self.endReached:
                return self.gifts
            from tgnet_bridge import ConnectionsManager, get_input_peer

            rpc = tl_runtime.TLRPC
            first = self.lastOffset is None
            if self.craftingGiftId:
                request = rpc.TL_payments_getCraftStarGifts(
                    gift_id=self.craftingGiftId, offset=self.lastOffset or "",
                    limit=15 if first else 30)
            else:
                request = rpc.TL_payments_getSavedStarGifts(
                    flags=64 if self.isCollection else 0,
                    peer=get_input_peer(self.dialogId),
                    offset=self.lastOffset or "", limit=15 if first else 30,
                    sort_by_value=not self.sort_by_date,
                    exclude_unupgradable=not self.isInclude_limited(),
                    exclude_upgradable=not self.isInclude_upgradable(),
                    exclude_unlimited=not self.isInclude_unlimited(),
                    exclude_unique=not self.isInclude_unique(),
                    exclude_saved=not self.isInclude_displayed(),
                    exclude_unsaved=not self.isInclude_hidden(),
                    collection_id=self.collectionId)
            self.loading = True
            token = object()
            self._load_token = token

            def received(result, error=None):
                if self._load_token is not token:
                    return
                self.loading = False
                self.currentRequestId = -1
                gifts = getattr(result, "gifts", None)
                if gifts is None:
                    self.endReached = True
                else:
                    if first:
                        self.gifts.clear()
                    self.gifts.extend(gifts)
                    self.lastOffset = getattr(result, "next_offset", None)
                    self.totalCount = int(getattr(result, "count", len(self.gifts)))
                    self.endReached = self.lastOffset is None
                self.notifyUpdate()

            request_id = ConnectionsManager.getInstance(
                self.currentAccount).sendRequest(request, received)
            if self._load_token is token and self.loading:
                self.currentRequestId = request_id
            return self.gifts

        def get(self, index):
            return self.gifts.get(index) if 0 <= index < self.gifts.size() else None

        def set(self, index, gift):
            if 0 <= index < self.gifts.size():
                self.gifts.set(index, gift)

        def getCount(self):
            return self.totalCount

        def getLoadedCount(self):
            return self.gifts.size()

        def getTotalCount(self):
            return self.totalCount

        def indexOf(self, gift):
            return self.gifts.indexOf(gift)

        def contains(self, gift):
            return any(same_gift(item, gift) for item in self.gifts)

        def setFilters(self, flags):
            self._filters = int(flags)
            self.sort_by_date = True
            self.invalidate(True)

        def resetFilters(self):
            if not self.hasFilters():
                return
            self._filters = self.INCLUDE_TYPE_MASK | self.INCLUDE_VISIBILITY_MASK
            self.sort_by_date = True
            self.invalidate(True)

        def getMask(self, flag):
            if flag & self.INCLUDE_TYPE_MASK:
                return self.INCLUDE_TYPE_MASK
            if flag & self.INCLUDE_VISIBILITY_MASK:
                return self.INCLUDE_VISIBILITY_MASK
            return 0

        def forceTypeIncludeFlag(self, flag, invalidate=False):
            updated = (self._filters & ~self.getMask(flag)) | flag
            if self._filters != updated:
                self._filters = updated
                if invalidate:
                    self.invalidate(True)

        def hasFilters(self):
            return not self.sort_by_date or self._filters != (
                self.INCLUDE_TYPE_MASK | self.INCLUDE_VISIBILITY_MASK)

        def isInclude_unlimited(self):
            return bool(self._filters & self.INCLUDE_TYPE_UNLIMITED_FLAG)

        def isInclude_limited(self):
            return bool(self._filters & self.INCLUDE_TYPE_LIMITED_FLAG)

        def isInclude_upgradable(self):
            return bool(self._filters & self.INCLUDE_TYPE_UPGRADABLE_FLAG)

        def isInclude_unique(self):
            return bool(self._filters & self.INCLUDE_TYPE_UNIQUE_FLAG)

        def isInclude_displayed(self):
            return bool(self._filters & self.INCLUDE_VISIBILITY_DISPLAYED_FLAG)

        def isInclude_hidden(self):
            return bool(self._filters & self.INCLUDE_VISIBILITY_HIDDEN_FLAG)

        def findGiftToUpgrade(self, index):
            for i in (*range(index + 1, len(self.gifts)), *range(index - 1, -1, -1)):
                if 0 <= i < len(self.gifts) and getattr(self.gifts[i], "can_upgrade", False):
                    return i
            return -1

        def updateGiftsUnsaved(self, gift, unsaved):
            for item in self.gifts:
                if same_gift(item, gift):
                    item.unsaved = bool(unsaved)
                    item.flags = (item.flags | 32) if unsaved else (item.flags & ~32)

        def getPinned(self):
            from oxd_java import ArrayList

            return ArrayList([g for g in self.gifts
                              if getattr(g, "pinned_to_top", False)
                              and not getattr(g, "unsaved", False)])

        def setPinned(self, gifts):
            pinned = list(gifts)
            for item in self.gifts:
                item.pinned_to_top = any(same_gift(item, gift) for gift in pinned)
                item.flags = ((item.flags | 4096) if item.pinned_to_top
                              else (item.flags & ~4096))
            rest = [item for item in self.gifts
                    if not any(same_gift(item, gift) for gift in pinned)]
            if self.sort_by_date and not self.isCollection:
                rest.sort(key=lambda item: item.date, reverse=True)
            self.gifts[:] = pinned + rest
            self.sendPinnedOrder()

        def togglePinned(self, gift, pinned):
            current = [item for item in self.getPinned() if not same_gift(item, gift)]
            if pinned:
                if self._pin_limit is not None:
                    current = current[:max(0, self._pin_limit - 1)]
                current.append(gift)
            self.setPinned(current)
            return True

        def getInput(self, gift):
            from tgnet_bridge import get_input_peer

            if gift is None:
                return None
            rpc = tl_runtime.TLRPC
            if int(getattr(gift, "flags", 0)) & 8:
                return rpc.TL_inputSavedStarGiftUser(msg_id=gift.msg_id)
            return rpc.TL_inputSavedStarGiftChat(
                peer=get_input_peer(self.dialogId), saved_id=gift.saved_id)

        def sendPinnedOrder(self):
            if self._native_action:
                return None
            from tgnet_bridge import ConnectionsManager, get_input_peer

            rpc = tl_runtime.TLRPC
            if self.isCollection:
                request = rpc.TL_payments_updateStarGiftCollection(
                    flags=8, peer=get_input_peer(self.dialogId), collection_id=self.collectionId,
                    order=[self.getInput(gift) for gift in self.gifts])
                return ConnectionsManager.getInstance(self.currentAccount).sendRequest(request)
            request = rpc.TL_payments_toggleStarGiftsPinnedToTop(
                peer=get_input_peer(self.dialogId),
                stargift=[self.getInput(gift) for gift in self.getPinned()])
            return ConnectionsManager.getInstance(self.currentAccount).sendRequest(request)

        def setCollectionId(self, collection_id):
            self.isCollection = True
            self.collectionId = int(collection_id)

        def hasUniqueGift(self, slug):
            return any(getattr(getattr(gift, "gift", None), "slug", None) == slug
                       for gift in self.gifts)

        def updateGiftsCollections(self, gift, collection_id, included):
            for item in self.gifts:
                if not same_gift(item, gift):
                    continue
                values = list(getattr(item, "collection_id", None) or [])
                if included and collection_id not in values:
                    values.append(collection_id)
                elif not included and collection_id in values:
                    values.remove(collection_id)
                item.collection_id = values if values else None

        def replaceUniqueGiftLocally(self, gift):
            for item in self.gifts:
                current = getattr(item, "gift", None)
                if current is not None and getattr(current, "slug", None) == getattr(gift, "slug", None):
                    item.gift = gift

        def getOrderSnapshot(self):
            return list(self.gifts)

        def isOrderChanged(self, snapshot):
            return snapshot is not None and any(
                not same_gift(a, b) for a, b in zip(snapshot, self.gifts))

        def restoreOrder(self, snapshot):
            self._saved_pinned = None
            if snapshot is None:
                return
            rest = list(self.gifts)
            restored = []
            for gift in snapshot:
                for i, item in enumerate(rest):
                    if same_gift(gift, item):
                        restored.append(rest.pop(i))
                        break
            self.gifts[:] = restored + rest

        def reorderPinned(self, source, destination):
            if self._saved_pinned is None:
                self._saved_pinned = self.getPinned()
            self.reorder(source, destination)

        def reorderDone(self):
            previous, self._saved_pinned = self._saved_pinned, None
            if previous is not None and not same_order(previous, self.getPinned()):
                self.sendPinnedOrder()

        def sendReorder(self, snapshot):
            self._saved_pinned = None
            if snapshot is None or self.isOrderChanged(snapshot):
                self.sendPinnedOrder()

        def reorder(self, source, destination):
            if not self.gifts:
                return
            source = max(0, min(source, len(self.gifts) - 1))
            destination = max(0, min(destination, len(self.gifts) - 1))
            self.gifts.insert(destination, self.gifts.pop(source))

        def removeGiftLocally(self, gift):
            for i, item in enumerate(self.gifts):
                if same_gift(item, gift):
                    del self.gifts[i]
                    self.totalCount = max(0, self.totalCount - 1)
                    return True
            return False

    _current = {}

    @classmethod
    def getProfileGiftsList(cls, dialog, *args):
        return cls._current.get(int(dialog))


StarsController._java_name = "org.telegram.ui.Stars.StarsController"
StarsController.GiftsList._java_name = StarsController._java_name + "$GiftsList"


def same_gift(first, second):
    if first is second:
        return True
    for key in ("saved_id", "msg_id"):
        value = getattr(first, key, None)
        if value and value == getattr(second, key, None):
            return True
    return False


def same_order(first, second):
    return len(first) == len(second) and all(same_gift(a, b) for a, b in zip(first, second))


def transform(dialog, encoded):
    import oxd_java

    action_hooks = any(oxd_java.has_shim_hooks(StarsController.GiftsList, name)
                       for name in _action_hooks)
    if action_hooks:
        data = tl_runtime.deserialize(base64.b64decode(encoded, validate=True))
        if hasattr(data, "gifts"):
            dialog = int(dialog)
            cache = _gift_cache.setdefault(dialog, {})
            _gift_cache.move_to_end(dialog)
            for gift in data.gifts:
                key = gift_key(gift)
                if key:
                    cache[key] = gift
            while len(cache) > 200:
                del cache[next(iter(cache))]
            while len(_gift_cache) > 32:
                _gift_cache.popitem(last=False)
    if not (oxd_java.has_shim_hooks(StarsController, "getProfileGiftsList")
            or any(oxd_java.has_shim_hooks(StarsController.GiftsList, name)
                   for name in ("load", "get", "getCount", "getLoadedCount",
                                "getTotalCount", "indexOf", "contains", "setFilters",
                                "resetFilters", "getMask", "hasFilters", "getPinned",
                                "setPinned", "getOrderSnapshot", "reorder", "removeGiftLocally",
                                "set", "forceTypeIncludeFlag", "isInclude_unlimited",
                                "isInclude_limited", "isInclude_upgradable", "isInclude_unique",
                                "isInclude_displayed", "isInclude_hidden", "findGiftToUpgrade",
                                "updateGiftsUnsaved", "getInput", "sendPinnedOrder",
                                "setCollectionId", "hasUniqueGift", "updateGiftsCollections",
                                "replaceUniqueGiftLocally", "isOrderChanged", "restoreOrder",
                                "reorderPinned", "reorderDone", "sendReorder", "cancel",
                                "invalidate", "forCrafting", "processCrafting", "eq",
                                "toggleTypeIncludeFlag", "notifyUpdate"))):
        return encoded
    data = tl_runtime.deserialize(base64.b64decode(encoded, validate=True))
    if not hasattr(data, "gifts") or not hasattr(data, "count"):
        return encoded
    dialog = int(dialog)
    current = StarsController.GiftsList(dialog, data)
    previous = StarsController._current.get(dialog)
    StarsController._current[dialog] = current
    try:
        result = StarsController.getProfileGiftsList(dialog)
        if result is None:
            return encoded
        current._snapshot = True
        try:
            result.load()
        finally:
            current._snapshot = False
        if oxd_java.has_shim_hooks(StarsController.GiftsList, "get"):
            data.gifts = [gift for i in range(result.gifts.size())
                          if (gift := result.get(i)) is not None]
        else:
            data.gifts = result.gifts
        data.count = int(result.getCount() if oxd_java.has_shim_hooks(
            StarsController.GiftsList, "getCount") else result.totalCount)
        return base64.b64encode(tl_runtime.serialize(data)).decode("ascii")
    finally:
        if previous is None:
            StarsController._current.pop(dialog, None)
        else:
            StarsController._current[dialog] = previous


def install(shims):
    shims.setdefault("org.telegram.ui.Stars", {})["StarsController"] = StarsController


def action(args):
    import oxd_java

    cls = StarsController.GiftsList
    if not any(oxd_java.has_shim_hooks(cls, name) for name in _action_hooks):
        return {}
    items = []
    cache = _gift_cache.get(int(args["dialog_id"]), {})
    for entry in args.get("gifts", []):
        key = entry["id"]
        value = int(key[1:])
        gift = copy.copy(cache[key]) if key in cache else SimpleNamespace(
            flags=8 if key[0] == "u" else 2048,
            msg_id=value if key[0] == "u" else None,
            saved_id=value if key[0] == "c" else None,
            unsaved=False)
        gift.pinned_to_top = bool(entry.get("pinned"))
        gift.unsaved = bool(entry.get("unsaved", getattr(gift, "unsaved", False)))
        gift.date = int(entry.get("date", getattr(gift, "date", 0)))
        gift._native_id = key
        items.append(gift)
    current = cls(int(args["dialog_id"]), SimpleNamespace(
        gifts=items, count=len(items), next_offset=None))
    current._native_action = True
    current._pin_limit = args.get("limit")
    dialog = current.dialogId
    previous = StarsController._current.get(dialog)
    StarsController._current[dialog] = current
    try:
        return _perform_action(current, items, args)
    finally:
        if previous is None:
            StarsController._current.pop(dialog, None)
        else:
            StarsController._current[dialog] = previous


def _perform_action(current, items, args):
    if args["action"] == "reorder":
        current.reorderPinned(int(args["from"]), int(args["to"]))
        current.reorderDone()
    elif args["action"] == "toggle":
        target = next((g for g in items if g._native_id == args["target"]), None)
        if target is None:
            return {}
        current.togglePinned(target, bool(args["pinned"]))
    elif args["action"] == "save":
        target = next((g for g in items if g._native_id == args["target"]), None)
        if target is None:
            return {}
        current.updateGiftsUnsaved(target, bool(args["unsaved"]))
        return {"unsaved": bool(target.unsaved)}
    else:
        return {}
    return {"order": [g._native_id for g in current.getPinned()]}


def transform_user(dialog, encoded, profile):
    import oxd_java
    import tgnet_bridge
    import wallet_compat

    controller = tgnet_bridge.MessagesController
    activity = tgnet_bridge.ProfileActivity
    if not (wallet_compat.has_hooks()
            or any(oxd_java.has_shim_hooks(controller, name) for name in (
            "processUserInfo", "putUserFull", "getUserFull"))
            or (profile == int(dialog) and any(oxd_java.has_shim_hooks(activity, name)
                for name in ("updateProfileData", "updateListAnimated",
                             "didReceivedNotification", "updateRowsIds")))):
        return encoded
    data = tl_runtime.deserialize(base64.b64decode(encoded, validate=True))
    full = getattr(data, "full_user", None)
    if full is None or int(full.id) != int(dialog):
        return encoded
    dialog = int(dialog)
    previous = tgnet_bridge._full_users.get(dialog)
    try:
        wallet_compat.update_profile(full, tgnet_bridge.get_user(dialog))
        instance = controller.getInstance()
        full = instance.processUserInfo(full, dialog)
        if full is None:
            return encoded
        instance.putUserFull(dialog, full)
        full = instance.getUserFull(dialog)
        if profile == dialog:
            from oxd_android import NotificationCenter

            fragment = activity(dialog)
            fragment.didReceivedNotification(NotificationCenter.userInfoDidLoad, 0, full)
            fragment.updateProfileData()
            fragment.updateRowsIds()
            fragment.updateListAnimated()
            full = fragment.userInfo or full
        if full is None:
            return encoded
        data.full_user = full
        return base64.b64encode(tl_runtime.serialize(data)).decode("ascii")
    finally:
        if previous is None:
            tgnet_bridge._full_users.pop(dialog, None)
        else:
            tgnet_bridge._full_users[dialog] = previous
