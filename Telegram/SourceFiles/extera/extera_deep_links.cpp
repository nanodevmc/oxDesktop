/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "extera/extera_deep_links.h"

#include "core/deep_links/deep_links_router.h"
#include "oxdesk/oxdesk_config.h"
#include "oxdesk/oxdesk_settings.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"

#include <utility>

namespace Extera::DeepLinks {
namespace {

using Core::DeepLinks::CodeBlock;
using Core::DeepLinks::Context;
using Core::DeepLinks::Result;

Result ApplySettings(const Context &ctx, ::Settings::Type sectionId) {
	if (!ctx.controller) {
		return Result::NeedsAuth;
	}
	for (auto i = ctx.params.cbegin(); i != ctx.params.cend(); ++i) {
		const auto &key = i.key();
		const auto &value = i.value();
		if (key == u"highlight"_q || key == u"param"_q || key == u"id"_q) {
			continue;
		}
		if (!Extera::HasKey(key)) {
			continue;
		}
		const auto normalized = value.trimmed().toLower();
		if (Extera::IsBoolKey(key)) {
			if (normalized == u"true"_q
				|| normalized == u"1"_q
				|| normalized == u"yes"_q
				|| normalized == u"on"_q) {
				Extera::Config::Instance().setBool(key, true);
			} else if (normalized == u"false"_q
				|| normalized == u"0"_q
				|| normalized == u"no"_q
				|| normalized == u"off"_q) {
				Extera::Config::Instance().setBool(key, false);
			}
		} else {
			bool ok = false;
			const auto intValue = value.toInt(&ok);
			if (ok) {
				Extera::Config::Instance().setInt(key, intValue);
			} else {
				Extera::Config::Instance().setString(key, value);
			}
		}
	}
	Extera::Config::Instance().saveNow();
	const auto highlight = ctx.params.value(u"highlight"_q);
	if (!highlight.isEmpty()) {
		ctx.controller->setHighlightControlId(highlight);
	}
	ctx.controller->showSettings(sectionId);
	return Result::Handled;
}

void AddSettingsHandler(
		Core::DeepLinks::Router &router,
		const QString &path,
		::Settings::Type section) {
	router.add(u"settings"_q, {
		.path = path,
		.action = CodeBlock{ [=](const Context &ctx) {
			return ApplySettings(ctx, section);
		} },
	});
}

} // namespace

void RegisterSettingsHandlers(Core::DeepLinks::Router &router) {
	AddSettingsHandler(router, u"extera"_q, ::Settings::ExteraId());
	AddSettingsHandler(router, u"extera/general"_q, ::Settings::ExteraGeneralId());
	AddSettingsHandler(router, u"extera/appearance"_q, ::Settings::ExteraAppearanceId());
	AddSettingsHandler(router, u"extera/chats"_q, ::Settings::ExteraChatsId());
	AddSettingsHandler(router, u"extera/network"_q, ::Settings::ExteraNetworkId());
	AddSettingsHandler(router, u"chats"_q, ::Settings::ExteraChatsId());
	AddSettingsHandler(router, u"chat"_q, ::Settings::ExteraChatsId());
	AddSettingsHandler(router, u"extera/plugins"_q, ::Settings::ExteraPluginsId());
	AddSettingsHandler(
		router,
		u"extera/plugins/engine"_q,
		::Settings::ExteraPluginsEngineId());
	AddSettingsHandler(
		router,
		u"extera/navigation"_q,
		::Settings::ExteraNavigationId());
	AddSettingsHandler(router, u"extera/aichat"_q, ::Settings::ExteraAiChatId());
	AddSettingsHandler(router, u"extera/other"_q, ::Settings::ExteraOtherId());
}

void RegisterSupportHandlers(Core::DeepLinks::Router &router) {
	const auto showSupport = [](const Core::DeepLinks::Context &ctx) {
		if (!ctx.controller) {
			return Core::DeepLinks::Result::NeedsAuth;
		}
		::Settings::ShowExteraSupportBox(ctx.controller);
		return Core::DeepLinks::Result::Handled;
	};
	for (const auto &route : {
			std::pair{ u"support"_q, QString() },
			std::pair{ u"donate"_q, QString() },
			std::pair{ u"settings"_q, u"support"_q },
			std::pair{ u"settings"_q, u"donate"_q },
		}) {
		router.add(route.first, {
			.path = route.second,
			.action = CodeBlock{ showSupport },
		});
	}
}

std::optional<QString> SettingsPath(::Settings::Type section) {
	if (section == ::Settings::ExteraId()) {
		return u"extera"_q;
	} else if (section == ::Settings::ExteraGeneralId()) {
		return u"extera/general"_q;
	} else if (section == ::Settings::ExteraAppearanceId()) {
		return u"extera/appearance"_q;
	} else if (section == ::Settings::ExteraChatsId()) {
		return u"extera/chats"_q;
	} else if (section == ::Settings::ExteraNetworkId()) {
		return u"extera/network"_q;
	} else if (section == ::Settings::ExteraPluginsId()) {
		return u"extera/plugins"_q;
	} else if (section == ::Settings::ExteraPluginsEngineId()) {
		return u"extera/plugins/engine"_q;
	} else if (section == ::Settings::ExteraNavigationId()) {
		return u"extera/navigation"_q;
	} else if (section == ::Settings::ExteraAiChatId()) {
		return u"extera/aichat"_q;
	} else if (section == ::Settings::ExteraOtherId()) {
		return u"extera/other"_q;
	}
	return std::nullopt;
}

} // namespace Extera::DeepLinks
