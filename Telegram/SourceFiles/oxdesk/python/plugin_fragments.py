import android_views as views
from android_utils import safe_call


class UniversalFragmentDelegate:
    _java_name = ("com.exteragram.messenger.plugins.ui.components.templates."
                  "UniversalFragment$UniversalFragmentDelegate")


class _MenuItem:
    def __init__(self, view):
        self._view = view

    def setIcon(self, icon):
        self._view.setImageResource(icon)
        return self

    def setContentDescription(self, text):
        self._view.setContentDescription(text)
        return self

    def setVisibility(self, visibility):
        self._view.setVisibility(visibility)
        return self


class _Menu:
    def __init__(self, fragment, row):
        self._fragment = fragment
        self._row = row

    def addItem(self, item_id, icon, *args):
        button = views.ImageView()
        button.setImageResource(icon)
        button.setColorFilter(views.theme_color("windowFg"))
        button.setOnClickListener(
            lambda view: safe_call(self._fragment.delegate.onMenuItemClick, item_id))
        self._row.addView(button, views.LayoutHelper.createLinear(40, 48))
        return _MenuItem(button)


class _ActionBar:
    def __init__(self, fragment):
        self.row = views.LinearLayout()
        self.row.setOrientation(views.LinearLayout.HORIZONTAL)
        self._fragment = fragment
        back = views.TextView(text="‹")
        back.setTextSize(26)
        back.setGravity(views.Gravity.CENTER)
        back.setTextColor(views.theme_color("windowFg"))
        back.setOnClickListener(lambda view: fragment.back())
        self.row.addView(back, views.LayoutHelper.createLinear(44, 48))
        titles = views.LinearLayout()
        titles.setOrientation(views.LinearLayout.VERTICAL)
        self.title = views.TextView(text="")
        self.title.setTextSize(18)
        self.title.setTextColor(views.theme_color("windowFg"))
        self.title.setTypeface(views.Typeface.DEFAULT_BOLD)
        titles.addView(self.title)
        self.subtitle = views.TextView(text="")
        self.subtitle.setTextColor(views.theme_color("windowSubFg"))
        self.subtitle.setTextSize(13)
        self.subtitle.setVisibility(views.View.GONE)
        titles.addView(self.subtitle)
        self.row.addView(titles, views.LayoutHelper.createLinear(0, 48, 1.0))
        self.menu = _Menu(fragment, self.row)

    def setTitle(self, title):
        self.title.setText(title)

    def setSubtitle(self, subtitle):
        self.subtitle.setText(subtitle)
        self.subtitle.setVisibility(views.View.VISIBLE if subtitle else views.View.GONE)

    def createMenu(self):
        return self.menu

    def setVisibility(self, visibility):
        self.row.setVisibility(visibility)


class UniversalFragment:
    _java_name = ("com.exteragram.messenger.plugins.ui.components.templates."
                  "UniversalFragment")
    UniversalFragmentDelegate = UniversalFragmentDelegate

    def __init__(self, delegate):
        self.delegate = delegate
        self._account = 0
        self._handle = None
        self._closed = False
        self._bar = _ActionBar(self)

    def setCurrentAccount(self, account):
        self._account = int(account)

    def getCurrentAccount(self):
        return self._account

    def getResourceProvider(self):
        return None

    def getActionBar(self):
        return self._bar

    def getParentActivity(self):
        from android_utils import get_activity
        return get_activity()

    def getParentLayout(self):
        return self

    def presentFragment(self, fragment):
        return isinstance(fragment, UniversalFragment) and fragment.show()

    def show(self):
        if self._handle is not None or self._closed:
            return False
        safe_call(getattr(self.delegate, "onFragmentCreate", None))
        safe_call(getattr(self.delegate, "beforeCreateView", None))
        self._bar.setTitle(safe_call(getattr(self.delegate, "getTitle", None)) or "")
        root = views.LinearLayout()
        root.setOrientation(views.LinearLayout.VERTICAL)
        root.addView(self._bar.row, views.LayoutHelper.createLinear(-1, 48))
        content = views.FrameLayout()
        root.addView(content, views.LayoutHelper.createLinear(-1, -2))
        build = getattr(self.delegate, "afterCreateView", None)
        if not callable(build):
            self._destroy()
            return False
        safe_call(build, content)
        self._handle = views._show_sheet(root, "fragment")
        if self._handle is None:
            self._destroy()
            return False
        self._handle.setOnDismissListener(self._destroy)
        return True

    def back(self):
        if not safe_call(getattr(self.delegate, "onBackPressed", None)):
            self.finishFragment()

    def finishFragment(self):
        if self._handle is not None:
            self._handle.dismiss()
        else:
            self._destroy()

    def _destroy(self):
        if self._closed:
            return
        self._closed = True
        self._handle = None
        safe_call(getattr(self.delegate, "onFragmentDestroy", None))


def install(shims):
    module = "com.exteragram.messenger.plugins.ui.components.templates"
    shims.setdefault(module, {}).update({
        "UniversalFragment": UniversalFragment,
        "UniversalFragment$UniversalFragmentDelegate": UniversalFragmentDelegate,
    })
