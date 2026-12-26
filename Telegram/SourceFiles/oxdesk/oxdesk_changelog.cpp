#include "oxdesk/oxdesk_changelog.h"
#include "oxdesk/oxdesk_changelog_parser.h"

#include "version_generated.h"

#include "base/call_delayed.h"
#include "boxes/translate_box.h"
#include "chat_helpers/compose/compose_show.h"
#include "core/application.h"
#include "core/click_handler_types.h"
#include "core/version.h"
#include "data/data_user.h"
#include "oxdesk/oxdesk_config.h"
#include "oxdesk/oxdesk_update.h"
#include "lang/lang_instance.h"
#include "lang/lang_keys.h"
#include "main/main_domain.h"
#include "main/main_session.h"
#include "settings.h"
#include "ui/layers/generic_box.h"
#include "ui/text/text_extended_data.h"
#include "ui/text/text_utilities.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/labels.h"
#include "ui/wrap/slide_wrap.h"
#include "ui/wrap/vertical_layout.h"
#include "window/main_window.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"
#include "styles/style_boxes.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"

#include <rpl/variable.h>

#include <QtCore/QCoreApplication>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>

namespace Extera::Changelog {
namespace {

constexpr auto kMaxReleases = 20;
constexpr auto kShowDelay = 2500;

struct State {
	QNetworkAccessManager *manager = nullptr;
	std::vector<StructuredRelease> releases;
	std::vector<Fn<void()>> waiting;
	bool loading = false;
	bool failed = false;
	rpl::lifetime lifetime;
};

State &Instance() {
	static auto result = State();
	return result;
}

[[maybe_unused]] [[nodiscard]] QString CachePath() {
	return cWorkingDir() + u"tdata/ox_releases.json"_q;
}

[[maybe_unused]] [[nodiscard]] QString LegacyCachePath() {
	return cWorkingDir() + u"tdata/oxd_releases.json"_q;
}

[[nodiscard]] int CurrentKey() {
	return AppVersion * 100 + Extera::Update::Build();
}

[[nodiscard]] TextWithEntities FormatItem(const QString &item) {
	auto result = TextWithEntities();
	result.append(QString::fromUtf8("\xE2\x80\xA2 "));

	auto index = qsizetype(0);
	while (index < item.size()) {
		const auto linkStart = item.indexOf('[', index);
		const auto codeStart = item.indexOf('`', index);
		if (codeStart >= 0 && (linkStart < 0 || codeStart < linkStart)) {
			const auto codeEnd = item.indexOf('`', codeStart + 1);
			if (codeEnd > codeStart + 1) {
				result.append(item.mid(index, codeStart - index));
				result.append(Ui::Text::Wrapped(
					TextWithEntities{ item.mid(codeStart + 1, codeEnd - codeStart - 1) },
					EntityType::Code));
				index = codeEnd + 1;
				continue;
			}
		}
		if (linkStart < 0) {
			result.append(item.mid(index));
			break;
		}
		if (linkStart > index) {
			result.append(item.mid(index, linkStart - index));
		}
		const auto labelEnd = item.indexOf(u"]("_q, linkStart + 1);
		if (labelEnd < 0) {
			result.append(item.mid(linkStart));
			break;
		}
		const auto urlEnd = item.indexOf(')', labelEnd + 2);
		if (urlEnd < 0) {
			result.append(item.mid(linkStart));
			break;
		}
		const auto label = item.mid(linkStart + 1, labelEnd - linkStart - 1);
		const auto url = item.mid(labelEnd + 2, urlEnd - labelEnd - 2);
		result.append(Ui::Text::Link(label, url));
		index = urlEnd + 1;
	}
	return result;
}

[[nodiscard]] std::vector<StructuredRelease> ParseReleasesFromText(
        const QString &text) {
    return ParseReleases(text, { .fallbackVersion = QString::fromUtf8(AppVersionStr) });
}

[[nodiscard]] QString ReadLocalChangelogText() {
	for (const auto &loc : {
		cWorkingDir() + u"modules/infos/changelog.txt"_q,
		QCoreApplication::applicationDirPath() + u"/modules/infos/changelog.txt"_q,
		u":/gui/changelog.txt"_q,
		cWorkingDir() + u"changelog.txt"_q,
		QDir::currentPath() + u"/changelog.txt"_q,
		QCoreApplication::applicationDirPath() + u"/changelog.txt"_q,
		u"changelog.txt"_q,
	}) {
		auto file = QFile(loc);
		if (file.open(QIODevice::ReadOnly)) {
			const auto content = QString::fromUtf8(file.readAll());
			file.close();
			if (!content.isEmpty()) {
				return content;
			}
		}
	}
	return QString();
}

void EnsureCurrentVersionChangelog() {
	auto &state = Instance();
	const auto currentVer = QString::fromUtf8(AppVersionStr).trimmed();
	const auto hasCurrent = ranges::any_of(state.releases, [&](const StructuredRelease &rel) {
		return rel.version.trimmed().startsWith(currentVer)
			|| currentVer.startsWith(rel.version.trimmed());
	});
	if (hasCurrent) {
		return;
	}

	const auto content = ReadLocalChangelogText();
	if (content.isEmpty()) {
		return;
	}
	auto localReleases = ParseReleasesFromText(content);
	for (auto &rel : localReleases) {
		if (rel.version.trimmed().startsWith(currentVer)
			|| currentVer.startsWith(rel.version.trimmed())) {
			state.releases.insert(state.releases.begin(), std::move(rel));
			return;
		}
	}
	if (!localReleases.empty() && state.releases.empty()) {
		state.releases = std::move(localReleases);
	}
}

void ApplyFallback() {
	auto &state = Instance();
	if (state.releases.empty()) {
		const auto content = ReadLocalChangelogText();
		if (!content.isEmpty()) {
			state.releases = ParseReleasesFromText(content);
		}
	}
	EnsureCurrentVersionChangelog();
}

[[maybe_unused]] bool Apply(const QByteArray &bytes) {
	const auto document = QJsonDocument::fromJson(bytes);
	if (!document.isArray()) {
		return false;
	}
	auto releases = std::vector<StructuredRelease>();
	for (const auto &entry : document.array()) {
		const auto object = entry.toObject();
		if (object.value(u"draft"_q).toBool()) {
			continue;
		}
		auto version = object.value(u"tag_name"_q).toString();
		if (version.startsWith('v')) {
			version = version.mid(1);
		}
		const auto body = object.value(u"body"_q).toString();
		const auto date = QDateTime::fromString(
			object.value(u"published_at"_q).toString(),
			Qt::ISODate).toLocalTime().date();

		auto parsed = ParseReleasesFromText(body);
		if (!parsed.empty()) {
			for (auto &rel : parsed) {
				if (rel.version.isEmpty()) {
					rel.version = version;
				}
				if (!rel.date.isValid()) {
					rel.date = date;
				}
				releases.push_back(std::move(rel));
			}
		} else {
			releases.push_back({
				.version = version,
				.date = date,
				.rawBody = body,
				.languages = {},
			});
		}
		if (int(releases.size()) >= kMaxReleases) {
			break;
		}
	}
	if (releases.empty()) {
		return false;
	}
	Instance().releases = std::move(releases);
	return true;
}

[[maybe_unused]] void Finish(bool ok) {
	auto &state = Instance();
	state.loading = false;
	ApplyFallback();
	state.failed = !ok && state.releases.empty();
	for (const auto &callback : base::take(state.waiting)) {
		callback();
	}
}

void Load(const Fn<void()>& done) {
	ApplyFallback();
	if (done) {
		done();
	}
}

void FillReleaseContent(
		not_null<Ui::VerticalLayout*> content,
		not_null<Window::SessionController*> controller,
		const StructuredRelease &release,
		bool isUpdate) {
	const auto prepareLabel = [show = controller->uiShow()](
			not_null<Ui::FlatLabel*> label) {
		label->setSelectable(true);
		label->setClickHandlerFilter([=](
				const ClickHandlerPtr &handler,
				Qt::MouseButton button) {
			if (dynamic_cast<Ui::Text::PreClickHandler*>(handler.get())) {
				handler->onClick({ button, QVariant::fromValue(
					ClickHandlerContext{ .show = show }) });
				return false;
			}
			return true;
		});
	};
	auto title = Ui::Text::Bold(u"oxDesktop "_q + release.version);
	if (release.date.isValid()) {
		title.append(QString::fromUtf8("  \xC2\xB7  ")).append(
			QLocale().toString(release.date, QLocale::LongFormat));
	}
	content->add(
		object_ptr<Ui::FlatLabel>(
			content,
			rpl::single(title),
			st::boxLabel),
		st::boxRowPadding);
	Ui::AddSkip(content, st::settingsCheckboxesSkip);

	if (release.languages.empty()) {
		if (!release.rawBody.isEmpty()) {
			const auto label = content->add(
				object_ptr<Ui::FlatLabel>(
					content,
					rpl::single(TextWithEntities{ release.rawBody }),
					st::boxLabel),
				st::boxRowPadding);
			prepareLabel(label);
		}
		return;
	}

	const auto hasMultipleLangs = (release.languages.size() > 1);
	const auto isClientRussian = Lang::Id().startsWith(u"ru"_q);

	for (const auto &lang : release.languages) {
		const auto isRussian = (lang.lang == u"ru"_q);
		const auto isDefaultLang = hasMultipleLangs
			? (isRussian == isClientRussian)
			: true;

		const auto langPrefix = isRussian
			? QString::fromUtf8("\xF0\x9F\x87\xB7\xF0\x9F\x87\xBA  ")
			: QString::fromUtf8("\xF0\x9F\x87\xAC\xF0\x9F\x87\xA7  ");
		const auto langTitle = langPrefix + lang.title;

		const auto langExpanded = content->lifetime().make_state<rpl::variable<bool>>(isDefaultLang);

		const auto langBtn = hasMultipleLangs
			? content->add(
				object_ptr<Ui::SettingsButton>(
					content,
					langExpanded->value() | rpl::map([=](bool toggled) {
						return langTitle + (toggled ? u"  \u25BE"_q : u"  \u25B8"_q);
					}),
					st::settingsButtonNoIcon))
			: nullptr;

		auto langWrap = content->add(
			object_ptr<Ui::SlideWrap<Ui::VerticalLayout>>(
				content,
				object_ptr<Ui::VerticalLayout>(content)));
		const auto langInner = langWrap->entity();

		if (langBtn) {
			langBtn->setClickedCallback([=] {
				const auto toggled = !langWrap->toggled();
				langWrap->toggle(toggled, anim::type::normal);
			});

			langWrap->toggledValue(
			) | rpl::on_next([=](bool toggled) {
				*langExpanded = toggled;
			}, langBtn->lifetime());
		}

		langWrap->toggle(isDefaultLang, anim::type::instant);

		for (const auto &sub : lang.subblocks) {
			if (sub.items.empty()) {
				continue;
			}
			const auto isAdded = (sub.category == u"Added"_q);
			const auto isFixes = (sub.category == u"Fixes"_q);
			const auto countStr = u" ("_q + QString::number(sub.items.size()) + u")"_q;
			const auto icon = isAdded
				? QString::fromUtf8("\xE2\x9C\xA6 ")
				: isFixes
				? QString::fromUtf8("\xE2\x9C\x94 ")
				: QString::fromUtf8("\xE2\x9A\xA1 ");

			const auto baseTitle = icon
				+ (sub.header.endsWith(':') ? sub.header.left(sub.header.size() - 1) : sub.header)
				+ countStr;

			const auto subExpanded = langInner->lifetime().make_state<rpl::variable<bool>>(true);

			const auto subBtn = langInner->add(
				object_ptr<Ui::SettingsButton>(
					langInner,
					subExpanded->value() | rpl::map([=](bool toggled) {
						return baseTitle + (toggled ? u"  \u25BE"_q : u"  \u25B8"_q);
					}),
					st::settingsButtonNoIcon));

			auto subWrap = langInner->add(
				object_ptr<Ui::SlideWrap<Ui::VerticalLayout>>(
					langInner,
					object_ptr<Ui::VerticalLayout>(langInner)));
			const auto subInner = subWrap->entity();

			subBtn->setClickedCallback([=] {
				const auto toggled = !subWrap->toggled();
				subWrap->toggle(toggled, anim::type::normal);
			});

			subWrap->toggledValue(
			) | rpl::on_next([=](bool toggled) {
				*subExpanded = toggled;
			}, subBtn->lifetime());

			subWrap->toggle(true, anim::type::instant);

			for (const auto &item : sub.items) {
				const auto label = subInner->add(
					object_ptr<Ui::FlatLabel>(
						subInner,
						rpl::single(FormatItem(item)),
						st::boxLabel),
					st::boxRowPadding);
				prepareLabel(label);
			}
			Ui::AddSkip(subInner, st::settingsCheckboxesSkip);
		}

		for (const auto &item : lang.miscItems) {
			const auto label = langInner->add(
				object_ptr<Ui::FlatLabel>(
					langInner,
					rpl::single(FormatItem(item)),
					st::boxLabel),
				st::boxRowPadding);
			prepareLabel(label);
		}
	}
}

void Fill(
		not_null<Ui::GenericBox*> box,
		not_null<Window::SessionController*> controller) {
	const auto &state = Instance();
	const auto content = box->verticalLayout();
	if (state.releases.empty()) {
		content->add(
			object_ptr<Ui::FlatLabel>(
				content,
				(state.failed
					? tr::lng_oxd_changelog_failed()
					: tr::lng_oxd_changelog_loading()),
				st::boxLabel),
			st::boxRowPadding);
		return;
	}

	const auto currentVer = QString::fromUtf8(AppVersionStr).trimmed();
	const auto it = ranges::find_if(state.releases, [&](const StructuredRelease &rel) {
		return rel.version.trimmed().startsWith(currentVer)
			|| currentVer.startsWith(rel.version.trimmed());
	});
	const auto &release = (it != end(state.releases)) ? *it : state.releases.front();
		FillReleaseContent(content, controller, release, false);
}

void ShowLoaded(not_null<Window::SessionController*> controller) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(tr::lng_oxd_changelog_title());
		box->setWidth(st::boxWideWidth * 3 / 2);
		box->setMaxHeight(st::boxMaxListHeight);
		Fill(box, controller);
		box->addButton(tr::lng_close(), [=] { box->closeBox(); });
	}));
}

void ShowWhenReady(not_null<Window::SessionController*> controller) {
	const auto weak = base::make_weak(controller);
	Load([=] {
		if (const auto strong = weak.get()) {
			ShowLoaded(strong);
		}
	});
}

} // namespace

void Start() {
	static auto started = false;
	if (started) {
		return;
	}
	started = true;
	ApplyFallback();
	Core::App().domain().activeSessionValue(
	) | rpl::filter([](Main::Session *session) {
		return session != nullptr;
	}) | rpl::take(1) | rpl::on_next([](Main::Session *session) {
		const auto seen = Int(u"changelog_seen"_q);
		const auto current = CurrentKey();
		if (seen >= current || (!seen && !Bool(u"wizard_shown"_q))) {
			Config::Instance().setInt(u"changelog_seen"_q, current);
			return;
		}
		base::call_delayed(kShowDelay, [=] {
			const auto window = Core::App().activePrimaryWindow();
			if (const auto controller = window
					? window->sessionController()
					: nullptr) {
				Config::Instance().setInt(u"changelog_seen"_q, current);
				ShowWhenReady(controller);
			}
		});
	}, Instance().lifetime);
}

void Show(not_null<Window::SessionController*> controller) {
	if (Instance().releases.empty()) {
		ShowWhenReady(controller);
	} else {
		ShowLoaded(controller);
		Load(nullptr);
	}
}

void ShowUpdate(
		not_null<Window::SessionController*> controller,
		const QString &version,
		const QString &body) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(tr::lng_extera_update());
		box->setWidth(st::boxWideWidth * 3 / 2);
		box->setMaxHeight(st::boxMaxListHeight);

		auto release = StructuredRelease{
			.version = version.startsWith('v') ? version.mid(1) : version,
			.date = QDate::currentDate(),
			.rawBody = body,
			.languages = {},
		};
		const auto parsed = ParseReleasesFromText(body);
		if (!parsed.empty()) {
			release = parsed.front();
			if (release.version.isEmpty()) {
				release.version = version;
			}
		}
		FillReleaseContent(box->verticalLayout(), controller, release, true);

		box->addButton(tr::lng_update_telegram(), [=] {
			box->closeBox();
			Extera::Update::Install();
		});
		box->addButton(tr::lng_close(), [=] {
			box->closeBox();
		});
	}));
}

} // namespace Extera::Changelog
