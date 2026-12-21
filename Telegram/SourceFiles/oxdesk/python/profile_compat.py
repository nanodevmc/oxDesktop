"""Desktop profile detail rows exposed to Android-style plugin hooks."""


class TextDetailCell:
    _java_name = "org.telegram.ui.Cells.TextDetailCell"

    def __init__(self):
        self.textColor = None
        self.valueColor = None

    def updateColors(self):
        pass

    def setTextColor(self, color):
        self.textColor = color

    def setValueTextColor(self, color):
        self.valueColor = color

    def setTextAndValueColor(self, text, value):
        self.textColor = text
        self.valueColor = value


class ListAdapter:
    _java_name = "org.telegram.ui.ProfileActivity$ListAdapter"

    def __init__(self, dialog):
        self.dialog = dialog

    def getItemViewType(self, position):
        return 2

    def onBindViewHolder(self, holder, position, *payloads):
        holder.itemView.updateColors()


class Holder:
    def __init__(self):
        self.itemView = TextDetailCell()


def row_style(dialog, position):
    adapter = ListAdapter(dialog)
    holder = Holder()
    adapter.getItemViewType(position)
    adapter.onBindViewHolder(holder, position)
    cell = holder.itemView
    def color(value):
        if type(value) is int:
            return "#%08x" % (value & 0xffffffff)
        if isinstance(value, str) and value.startswith("#") and len(value) in (7, 9):
            return value
        return None

    return {"text": color(cell.textColor), "value": color(cell.valueColor)}
