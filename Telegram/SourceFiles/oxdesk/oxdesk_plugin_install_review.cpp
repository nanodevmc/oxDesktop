#include "oxdesk/oxdesk_plugin_install_review.h"

#include "lang/lang_keys.h"
#include "extera/extera_plugins.h"
#include "extera/extera_plugins_ui.h"
#include "window/window_session_controller.h"

namespace Extera::Plugins {

bool IsIconArchive(const QString &path) {
	return path.endsWith(u".icons"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".icon"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".icon.zip"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".icons.zip"_q, Qt::CaseInsensitive);
}

bool IsPackagePath(const QString &path) {
	return IsIconArchive(path)
		|| path.endsWith(u".py"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".plugin.zip"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".plugin"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".elyx"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".eaf"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".elyx.zip"_q, Qt::CaseInsensitive)
		|| path.endsWith(u".eaf.zip"_q, Qt::CaseInsensitive);
}

void ShowPluginInstallReview(
	not_null<Window::SessionController*> controller,
	const QString &path,
	bool trusted) {
	if (IsIconArchive(path)) {
		Settings::ReviewIconPack(controller, path);
		return;
	}
	if (!Started()) {
		controller->showToast(tr::lng_extera_plugins_engine_title(tr::now)
			+ u" · "_q + tr::lng_settings_angle_backend_disabled(tr::now));
		return;
	}
	// Turning "Unknown sources" on already takes the 30-second
	// acknowledgement, and that choice is saved. Asking for it again on every
	// install made the setting look like it did not stick. The install box
	// still marks an unverified package and only it can call install().
	ShowInstallBox(controller, path, trusted);
}

} // namespace Extera::Plugins
