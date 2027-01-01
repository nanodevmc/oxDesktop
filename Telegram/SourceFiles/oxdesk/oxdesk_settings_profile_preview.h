#pragma once

#include <QtGui/QPixmap>

namespace Main {
class Session;
} // namespace Main

namespace Settings {

[[nodiscard]] QPixmap MakeProfileSettingsPreview(
	not_null<Main::Session*> session);

} // namespace Settings
