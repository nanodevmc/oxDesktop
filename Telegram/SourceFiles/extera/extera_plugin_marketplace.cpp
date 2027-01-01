#include "extera/extera_plugin_marketplace.h"

#include "apiwrap.h"
#include "base/flat_set.h"
#include "data/data_channel.h"
#include "data/data_document.h"
#include "data/data_session.h"
#include "extera/extera_plugins.h"
#include "lang/lang_instance.h"
#include "lang/lang_keys.h"
#include "main/main_session.h"
#include "oxdesk/oxdesk_bot_account.h"
#include "oxdesk/oxdesk_plugin_trust.h"
#include "oxdesk/oxdesk_settings.h"
#include "styles/style_layers.h"
#include "styles/style_menu_icons.h"
#include "styles/style_settings.h"
#include "ui/controls/userpic_button.h"
#include "ui/painter.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/pill_tabs.h"
#include "ui/vertical_list.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"

#include <QtCore/QFileInfo>
#include <QtCore/QPointer>
#include <QtCore/QStringList>
#include <QtGui/QLinearGradient>
#include <QtGui/QPainter>
#include <functional>
#include <memory>
#include <vector>

namespace Extera::Plugins {
namespace {

struct CatalogPost final {
	MsgId messageId = 0;
	QString name;
	QString displayName;
	QString description;
	bool iconPack = false;
};

struct CatalogDescription final {
	QString title;
	QString details;
};

[[nodiscard]] CatalogDescription ParseCatalogDescription(
		const QString &caption) {
	const auto russian = Lang::GetInstance().id().startsWith(
		u"ru"_q,
		Qt::CaseInsensitive);
	const auto preferred = russian ? u"[RU]"_q : u"[EN]"_q;
	const auto fallback = russian ? u"[EN]"_q : u"[RU]"_q;
	auto start = caption.indexOf(preferred, 0, Qt::CaseInsensitive);
	auto marker = preferred;
	if (start < 0) {
		start = caption.indexOf(fallback, 0, Qt::CaseInsensitive);
		marker = fallback;
	}
	if (start >= 0) {
		start += marker.size();
		if (start < caption.size() && caption[start] == u':') {
			++start;
		}
	} else {
		start = 0;
	}
	auto end = caption.indexOf(
		russian ? u"[EN]"_q : u"[RU]"_q,
		start,
		Qt::CaseInsensitive);
	if (end < 0) {
		end = caption.size();
	}
	const auto block = caption.mid(start, end - start);
	auto result = CatalogDescription();
	auto details = QStringList();
	for (const auto &raw : block.split('\n')) {
		const auto line = raw.trimmed();
		const auto colon = line.indexOf(':');
		if (colon <= 0) {
			if (!line.isEmpty()) {
				details.push_back(line);
			}
			continue;
		}
		const auto label = line.left(colon).trimmed().toCaseFolded();
		const auto value = line.mid(colon + 1).trimmed();
		if (label == u"title" || label == u"название") {
			result.title = value;
		} else {
			details.push_back(line);
		}
	}
	result.details = details.join('\n');
	return result;
}

PeerId SelectedRepositoryPeer;

void ShowPluginRepository(
		not_null<Window::SessionController*> controller,
		not_null<PeerData*> peer) {
	SelectedRepositoryPeer = peer->id;
	controller->showSettings(Settings::ExteraPluginRepositoryId());
}


} // namespace

void ShowPluginCatalog(
		not_null<Window::SessionController*> controller) {
	controller->showSettings(Settings::ExteraPluginCatalogId());
}

namespace {

void PaintPluginCatalogCard(not_null<Ui::VerticalLayout*> card) {
	card->paintRequest() | rpl::on_next([=] {
		auto p = QPainter(card);
		auto hq = PainterHighQualityEnabler(p);
		p.setPen(Qt::NoPen);
		p.setBrush(st::boxBg);
		p.drawRoundedRect(
			card->rect(),
			st::exteraPluginCardRadius,
			st::exteraPluginCardRadius);
		auto accent = st::windowActiveTextFg->c;
		accent.setAlpha(24);
		auto wash = QLinearGradient(
			card->rect().topLeft(),
			card->rect().bottomRight());
		wash.setColorAt(0., accent);
		wash.setColorAt(.62, QColor(0, 0, 0, 0));
		p.setBrush(wash);
		p.drawRoundedRect(
			card->rect(),
			st::exteraPluginCardRadius,
			st::exteraPluginCardRadius);
		auto outline = st::windowActiveTextFg->c;
		outline.setAlpha(48);
		p.setBrush(Qt::NoBrush);
		p.setPen(QPen(outline, style::ConvertScaleExact(1.)));
		p.drawRoundedRect(
			QRectF(card->rect()).adjusted(.5, .5, -.5, -.5),
			st::exteraPluginCardRadius,
			st::exteraPluginCardRadius);
		accent.setAlpha(150);
		p.setPen(Qt::NoPen);
		p.setBrush(accent);
		p.drawRoundedRect(
			QRectF(1, 14, 3, std::max(0, card->height() - 28)),
			1.5,
			1.5);
	}, card->lifetime());
}

} // namespace

void FillPluginCatalog(
		not_null<Ui::VerticalLayout*> container,
		not_null<Window::SessionController*> controller) {
	container->add(
		object_ptr<Ui::FlatLabel>(
			container,
			tr::lng_oxd_plugin_catalog_about(),
			st::exteraAbout),
		st::exteraAboutPadding);
	const auto search = container->add(
		object_ptr<Ui::InputField>(
			container,
			st::defaultInputField,
			Ui::InputField::Mode::SingleLine,
			rpl::single(QString()),
			QString()));
	search->setAccessibleName(tr::lng_oxd_plugin_catalog_search(tr::now));
	const auto status = container->add(
		object_ptr<Ui::FlatLabel>(
			container,
			tr::lng_oxd_plugin_catalog_loading(),
			st::exteraAbout),
		st::exteraAboutPadding);
	const auto refresh = container->add(
		object_ptr<Ui::SettingsButton>(
			container,
			tr::lng_oxd_plugins_refresh(),
			st::settingsButtonNoIcon));
	const auto list = container->add(
		object_ptr<Ui::VerticalLayout>(container));
	const auto weakController = base::make_weak(controller);
	const auto weakContainer = QPointer<Ui::VerticalLayout>(container.get());
	const auto peers = std::make_shared<std::vector<not_null<PeerData*>>>();
	const auto trusted = std::make_shared<std::vector<uint64>>();
	const auto loaded = std::make_shared<bool>(false);
	const auto render = [=](QString query) {
		if (!weakController || !weakContainer || !*loaded) {
			return;
		}
		list->clear();
		query = query.trimmed();
		auto shown = 0;
		for (const auto &peer : *peers) {
			if (!query.isEmpty()
				&& !peer->name().contains(query, Qt::CaseInsensitive)
				&& !peer->about().contains(query, Qt::CaseInsensitive)) {
				continue;
			}
			++shown;
			const auto card = list->add(
				object_ptr<Ui::VerticalLayout>(list),
				st::exteraPluginCardMargin);
			PaintPluginCatalogCard(card);
			const auto row = card->add(
				object_ptr<Ui::SettingsButton>(
					card,
					rpl::single(peer->name()),
					st::exteraPluginNameButton),
				st::exteraPluginCardMargin);
			const auto avatar = Ui::CreateChild<Ui::UserpicButton>(
				row,
				peer,
				st::websiteBigUserpic,
				Ui::PeerUserpicShape::Forum);
			avatar->setAttribute(Qt::WA_TransparentForMouseEvents);
			avatar->resize(st::exteraPluginIcon, st::exteraPluginIcon);
			auto padding = st::exteraPluginNameButton.padding;
			padding.setLeft(padding.left()
				+ st::exteraPluginIcon
				+ st::exteraPluginIconSkip);
			const auto about = peer->about().simplified();
			const auto hasAbout = !about.isEmpty();
			if (hasAbout) {
				padding.setRight(padding.right()
					+ st::exteraPluginAction.width
					+ st::exteraPluginIconSkip);
			}
			row->setPaddingOverride(padding);
			const auto positionAvatar = [=](QSize size) {
				avatar->moveToLeft(
					st::settingsButtonNoIcon.padding.left(),
					(size.height() - avatar->height()) / 2);
				avatar->raise();
			};
			avatar->show();
			positionAvatar(row->size());
			row->sizeValue() | rpl::on_next(
				positionAvatar,
				avatar->lifetime());
			card->add(
				object_ptr<Ui::FlatLabel>(
					card,
					tr::lng_extera_plugins_trusted_source(),
					st::exteraSubtitle),
				st::exteraPluginMetaPadding);
			if (hasAbout) {
				const auto details = about.size() > 180
					? about.left(177).trimmed() + u"…"_q
					: about;
				const auto description = card->add(
					object_ptr<Ui::FlatLabel>(
						card,
						rpl::single(QString()),
						st::exteraSubtitle),
					st::exteraPluginMetaPadding);
				const auto expanded = std::make_shared<bool>(false);
				const auto expand = Ui::CreateChild<Ui::IconButton>(
					row,
					st::exteraPluginAction);
				const auto updateExpand = [=](QSize size) {
					expand->setIconOverride(
						*expanded ? &st::menuIconCollapse : &st::menuIconExpand);
					expand->moveToRight(
						st::settingsButtonNoIcon.padding.right(),
						(size.height() - expand->height()) / 2);
				};
				updateExpand(row->size());
				expand->show();
				row->sizeValue() | rpl::on_next(
					updateExpand,
					expand->lifetime());
				expand->setAccessibleName(
					tr::lng_extera_plugins_trusted_source(tr::now)
						+ u": "_q
						+ peer->name());
				expand->setClickedCallback([=] {
					*expanded = !*expanded;
					expand->setIconOverride(
						*expanded ? &st::menuIconCollapse : &st::menuIconExpand);
					description->setText(*expanded ? details : QString());
				});
			}
			row->setClickedCallback([=] {
				if (const auto owner = weakController.get()) {
					ShowPluginRepository(owner, peer);
				}
			});
		}
		status->setText(tr::lng_oxd_plugin_catalog_loading_done(tr::now));
	};
	search->changes() | rpl::on_next([=] {
		render(search->getLastText());
	}, search->lifetime());
	const auto load = [=] {
		*loaded = false;
		status->setText(tr::lng_oxd_plugin_catalog_loading(tr::now));
		peers->clear();
		trusted->clear();
		list->clear();
		controller->session().api().request(
			MTPchatlists_CheckChatlistInvite(MTP_string(
				Extera::PluginTrust::VerifiedCatalogInvite())))
		.done([=](const MTPchatlists_ChatlistInvite &result) {
			if (!weakContainer || !weakController) {
				return;
			}
			auto &owner = controller->session().data();
			auto peerList = std::vector<MTPPeer>();
			result.match([&](const MTPDchatlists_chatlistInvite &data) {
				owner.processUsers(data.vusers());
				owner.processChats(data.vchats());
				peerList.assign(data.vpeers().v.begin(), data.vpeers().v.end());
			}, [&](const MTPDchatlists_chatlistInviteAlready &data) {
				owner.processUsers(data.vusers());
				owner.processChats(data.vchats());
				peerList.assign(
					data.valready_peers().v.begin(),
					data.valready_peers().v.end());
				peerList.insert(
					peerList.end(),
					data.vmissing_peers().v.begin(),
					data.vmissing_peers().v.end());
			});
			auto seen = base::flat_set<PeerId>();
			for (const auto &mtpPeer : peerList) {
				const auto id = peerFromMTP(mtpPeer);
				if (!seen.emplace(id).second) {
					continue;
				}
				const auto peer = owner.peer(id);
				if (!peer->isChannel()) {
					continue;
				}
				peers->push_back(peer);
				trusted->push_back(uint64(
					peerToChannel(peer->asChannel()->id).bare));
			}
			Extera::PluginTrust::SetCatalogTrustedChannels(*trusted);
			*loaded = true;
			render(search->getLastText());
		}).fail([=](const MTP::Error &) {
			if (weakContainer) {
				status->setText(tr::lng_oxd_plugin_catalog_failed(tr::now));
			}
		}).send();
	};
	refresh->setClickedCallback(load);
	load();
}

void FillPluginRepository(
		not_null<Ui::VerticalLayout*> container,
		not_null<Window::SessionController*> controller) {
	const auto peer = controller->session().data().peer(SelectedRepositoryPeer);
	container->add(
		object_ptr<Ui::FlatLabel>(
			container,
			rpl::single(peer->name()),
			st::exteraAbout),
		st::exteraAboutPadding);
	const auto search = container->add(
		object_ptr<Ui::InputField>(
			container,
			st::defaultInputField,
			Ui::InputField::Mode::SingleLine,
			rpl::single(QString()),
			QString()));
	search->setAccessibleName(tr::lng_oxd_plugin_catalog_search(tr::now));
	const auto tabs = container->add(object_ptr<Ui::PillTabs>(
		container,
		std::vector<QString>{
			tr::lng_oxd_plugin_catalog_all(tr::now),
			tr::lng_oxd_plugin_catalog_plugins(tr::now),
			tr::lng_oxd_icon_packs(tr::now),
		}));
	const auto status = container->add(
		object_ptr<Ui::FlatLabel>(
			container,
			tr::lng_oxd_plugin_catalog_loading(),
			st::exteraAbout),
		st::exteraAboutPadding);
	const auto refresh = container->add(
		object_ptr<Ui::SettingsButton>(
			container,
			tr::lng_oxd_plugins_refresh(),
			st::settingsButtonNoIcon));
	const auto list = container->add(
		object_ptr<Ui::VerticalLayout>(container));
	const auto items = std::make_shared<std::vector<CatalogPost>>();
	const auto seenFiles = std::make_shared<base::flat_set<QString>>();
	const auto category = std::make_shared<int>(tabs->activeIndex());
	const auto weakContainer = QPointer<Ui::VerticalLayout>(container.get());
	const auto weakController = base::make_weak(controller);
	const auto render = [=](QString query) {
		if (!weakContainer || !weakController) {
			return;
		}
		list->clear();
		query = query.trimmed();
		auto shown = 0;
		for (const auto &item : *items) {
			if ((*category == 1 && item.iconPack)
				|| (*category == 2 && !item.iconPack)) {
				continue;
			}
			if (!query.isEmpty()
				&& !item.displayName.contains(query, Qt::CaseInsensitive)
				&& !item.name.contains(query, Qt::CaseInsensitive)
				&& !item.description.contains(query, Qt::CaseInsensitive)) {
				continue;
			}
			++shown;
			const auto displayName = item.displayName.isEmpty()
				? QFileInfo(item.name).completeBaseName()
				: item.displayName;
			const auto card = list->add(
				object_ptr<Ui::VerticalLayout>(list),
				st::exteraPluginCardMargin);
			PaintPluginCatalogCard(card);
			const auto row = card->add(
				object_ptr<Ui::SettingsButton>(
					card,
					rpl::single(displayName),
					st::exteraPluginNameButton),
				style::margins(8, 6, 8, 0));
			row->setClickedCallback([=] {
				if (const auto owner = weakController.get()) {
					owner->showPeerHistory(
						peer,
						Window::SectionShow::Way::Forward,
						item.messageId);
				}
			});
			card->add(
				object_ptr<Ui::FlatLabel>(
					card,
					item.iconPack
						? tr::lng_oxd_icon_packs()
						: tr::lng_oxd_plugin_catalog_plugins(),
					st::exteraSubtitle),
				st::exteraPluginMetaPadding);
			if (!item.description.isEmpty()) {
				card->add(
					object_ptr<Ui::FlatLabel>(
						card,
						rpl::single(item.description),
						st::exteraSubtitle),
					st::exteraPluginMetaPadding);
			}
			Ui::AddSkip(card, st::exteraPluginCardSkip);
		}
		if (*category == 1) {
			status->setText(tr::lng_oxd_plugin_catalog_count(
				tr::now,
				lt_count,
				shown));
		} else {
			const auto label = (*category == 2)
				? tr::lng_oxd_icon_packs(tr::now)
				: tr::lng_oxd_plugin_catalog_all(tr::now);
			status->setText(label + u": "_q + QString::number(shown));
		}
	};
	search->changes() | rpl::on_next([=] {
		render(search->getLastText());
	}, search->lifetime());
	tabs->activeIndexChanges() | rpl::on_next([=](int index) {
		*category = index;
		render(search->getLastText());
	}, tabs->lifetime());
	const auto loadPage = std::make_shared<std::function<void(MsgId)>>();
	const auto weakLoadPage = std::weak_ptr(loadPage);
	*loadPage = [=](MsgId offsetId) {
		if (!weakContainer || !weakController) {
			return;
		}
		const auto keepAlive = weakLoadPage.lock();
		if (!keepAlive) {
			return;
		}
		const auto received = [=](const MTPmessages_Messages &result) {
			if (!weakContainer || !weakController) {
				return;
			}
			auto &owner = controller->session().data();
			auto oldestMessageId = MsgId(0);
			auto pageSize = 0;
			result.match([](const MTPDmessages_messagesNotModified &) {
			}, [&](const auto &data) {
				owner.processUsers(data.vusers());
				owner.processChats(data.vchats());
				pageSize = int(data.vmessages().v.size());
				for (const auto &message : data.vmessages().v) {
					message.match([&](const MTPDmessage &messageFields) {
						oldestMessageId = messageFields.vid().v;
						const auto media = messageFields.vmedia();
						if (!media) {
							return;
						}
						media->match([&](const MTPDmessageMediaDocument &mediaFields) {
							const auto document = mediaFields.vdocument();
							if (!document) {
								return;
							}
							const auto file = owner.processDocument(*document);
							const auto filename = file->filename();
							const auto lowerName = filename.toLower();
							const auto suffix = QFileInfo(filename).suffix().toLower();
							const auto iconPack = (suffix == u"icon"_q)
								|| (suffix == u"icons"_q)
								|| lowerName.endsWith(u".icon.zip"_q)
								|| lowerName.endsWith(u".icons.zip"_q);
							const auto plugin = (suffix == u"plugin"_q)
								|| (suffix == u"elyx"_q)
								|| (suffix == u"eaf"_q)
								|| (suffix == u"py"_q)
								|| lowerName.endsWith(u".elyx.zip"_q)
								|| lowerName.endsWith(u".eaf.zip"_q)
								|| lowerName.endsWith(u".plugin.zip"_q);
							if (!iconPack && !plugin) {
								return;
							}
							if (!seenFiles->emplace(filename.toCaseFolded()).second) {
								return;
							}
							const auto parsed = ParseCatalogDescription(
								qs(messageFields.vmessage()));
							items->push_back({
								.messageId = messageFields.vid().v,
								.name = filename,
								.displayName = parsed.title,
								.description = parsed.details,
								.iconPack = iconPack,
							});
						}, [](const auto &) {
						});
					}, [](const auto &) {
					});
				}
			});
			render(search->getLastText());
			if (pageSize == 100
				&& oldestMessageId > 0
				&& (!offsetId || oldestMessageId < offsetId)) {
				(*keepAlive)(oldestMessageId);
			}
		};
		if (Extera::BotAccount::Is(&controller->session())) {
			Extera::BotAccount::RequestCachedHistory(peer, offsetId, 0, received);
			return;
		}
		controller->session().api().request(MTPmessages_GetHistory(
			peer->asChannel()->input(),
			MTP_int(offsetId),
			MTP_int(0),
			MTP_int(0),
			MTP_int(100),
			MTP_int(0),
			MTP_int(0),
			MTP_long(0)
		)).done(received).fail([=](const MTP::Error &) {
			if (weakContainer) {
				status->setText(tr::lng_oxd_plugin_catalog_failed(tr::now));
			}
		}).send();
	};
	refresh->setClickedCallback([=] {
		items->clear();
		seenFiles->clear();
		list->clear();
		status->setText(tr::lng_oxd_plugin_catalog_loading(tr::now));
		(*loadPage)(0);
	});
	(*loadPage)(0);
}


} // namespace Extera::Plugins
