/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#pragma once

#include <memory>
#include <optional>

#include <QtCore/QString>

#include "settings/settings_type.h"

namespace Core::DeepLinks {
class Router;
} // namespace Core::DeepLinks

namespace Extera::DeepLinks {

void RegisterSettingsHandlers(Core::DeepLinks::Router &router);
void RegisterSupportHandlers(Core::DeepLinks::Router &router);

[[nodiscard]] std::optional<QString> SettingsPath(::Settings::Type section);

} // namespace Extera::DeepLinks
