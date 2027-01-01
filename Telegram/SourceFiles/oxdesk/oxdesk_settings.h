#pragma once

#include "rpl/producer.h"
#include "settings/settings_type.h"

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

[[nodiscard]] bool ExteraSettingsPreviewExpanded();
[[nodiscard]] rpl::producer<bool> ExteraSettingsPreviewExpandedChanges();
[[nodiscard]] bool ExteraFullPageSettingsExpanded();
[[nodiscard]] rpl::producer<bool> ExteraFullPageSettingsExpandedChanges();
void ResetExteraSettingsExpansion();

void ShowExteraSupportBox(not_null<Window::SessionController*> controller);
void ShowExteraMyBadgeBox(not_null<Window::SessionController*> controller);

} // namespace Settings
