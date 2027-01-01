#pragma once

#include <QtCore/QString>

namespace Window {
class SessionController;
} // namespace Window

namespace Settings {
void ReviewIconPack(not_null<Window::SessionController*> controller, const QString &path);
} // namespace Settings

namespace Extera::Plugins {

[[nodiscard]] bool IsIconArchive(const QString &path);
[[nodiscard]] bool IsPackagePath(const QString &path);

void ShowPluginInstallReview(
	not_null<Window::SessionController*> controller,
	const QString &path,
	bool trusted);

} // namespace Extera::Plugins
