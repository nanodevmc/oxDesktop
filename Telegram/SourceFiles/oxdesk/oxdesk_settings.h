#pragma once

#include "rpl/producer.h"
#include <QtCore/QPointer>
#include "settings/settings_type.h"

class QWidget;

namespace Window {
class SessionController;
} // namespace Window

namespace Settings {

[[nodiscard]] Type ExteraId();
[[nodiscard]] Type ExteraGeneralId();
[[nodiscard]] Type ExteraAppearanceId();
[[nodiscard]] Type ExteraChatsId();
[[nodiscard]] Type ExteraPluginsId();
[[nodiscard]] Type ExteraOtherId();
[[nodiscard]] Type ExteraPluginsEngineId();
[[nodiscard]] Type ExteraPluginCatalogId();
[[nodiscard]] Type ExteraPluginRepositoryId();
[[nodiscard]] Type ExteraAiChatWindowId();
[[nodiscard]] Type ExteraNavigationId();
[[nodiscard]] Type ExteraAiChatId();
[[nodiscard]] Type ExteraPrivacyId();
[[nodiscard]] Type ExteraNetworkId();
[[nodiscard]] Type ExteraUpdatesId();
[[nodiscard]] Type ExteraSupportId();

struct PreviewExpansion {
	QWidget *owner;
	bool expanded;

	[[nodiscard]] bool apply(QWidget *root, QPointer<QWidget> &current) const;
};

[[nodiscard]] rpl::producer<PreviewExpansion> ExteraSettingsPreviewExpandedChanges();
[[nodiscard]] bool IsFullPageSettings(Type type);

void ShowExteraSupportBox(not_null<Window::SessionController*> controller);
void ShowExteraMyBadgeBox(not_null<Window::SessionController*> controller);

} // namespace Settings
