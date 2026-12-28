/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "window/window_main_menu_helpers.h"

#include "apiwrap.h"
#include "base/platform/base_platform_info.h"
#include "base/flat_set.h"
#include "data/data_changes.h"
#include "data/data_channel.h"
#include "data/data_chat.h"
#include "data/data_document.h"
#include "data/data_document_media.h"
#include "data/data_file_origin.h"
#include "data/data_folder.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "dialogs/dialogs_main_list.h"
#include "inline_bots/bot_attach_web_view.h"
#include "lang/lang_keys.h"
#include "lottie/lottie_icon.h"
#include "main/main_session.h"
#include "ui/controls/userpic_button.h"
#include "ui/abstract_button.h"
#include "ui/layers/generic_box.h"
#include "ui/userpic_view.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/popup_menu.h"
#include "ui/widgets/tooltip.h"
#include "ui/wrap/slide_wrap.h"
#include "ui/wrap/vertical_layout.h"
#include "ui/rect.h"
#include "ui/ui_utility.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"

#include "styles/style_chat.h"
#include "styles/style_boxes.h"
#include "styles/style_info.h"
#include "styles/style_menu_icons.h"
#include "styles/style_window.h"
#include "styles/style_window_main_menu.h"

#include <QtGui/QFontMetrics>
#include <QtGui/QPainter>
#include <QtCore/QEvent>

#include <algorithm>

namespace Window {

void ShowAdministratedChats(not_null<SessionController*> controller) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(tr::lng_manage_peer_administrators());
		box->addTopButton(st::boxTitleClose, [=] { box->closeBox(); });
		box->addButton(tr::lng_close(), [=] { box->closeBox(); });
		const auto list = box->addRow(
			object_ptr<Ui::VerticalLayout>(box),
			style::margins(st::adminListPadding, 0, st::adminListPadding, 0));
		const auto ids = box->lifetime().make_state<std::vector<PeerId>>();
		const auto &data = controller->session().data();
		const auto empty = box->addRow(object_ptr<Ui::RpWidget>(box));
		empty->setFixedHeight(st::adminListRowHeight);
		empty->paintRequest() | rpl::on_next([=, &data] {
			auto p = QPainter(empty);
			p.setFont(st::normalFont);
			p.setPen(st::windowSubTextFg);
			p.drawText(empty->rect(), Qt::AlignCenter,
				data.chatsList()->loaded()
					? tr::lng_oxd_no_administered_chats(tr::now)
					: tr::lng_contacts_loading(tr::now));
		}, empty->lifetime());
		const auto refresh = [=, &data] {
			auto peers = std::vector<not_null<PeerData*>>();
			auto seen = base::flat_set<PeerId>();
			const auto add = [&](not_null<PeerData*> peer) {
				peer = peer->migrateToOrMe();
				const auto chat = peer->asChat();
				const auto channel = peer->asChannel();
				const auto admin = chat
					? (chat->amIn() && (chat->amCreator() || chat->hasAdminRights()))
					: (channel && channel->amIn()
						&& (channel->amCreator() || channel->hasAdminRights()));
				if (admin && seen.emplace(peer->id).second) {
					peers.push_back(peer);
				}
			};
			data.enumerateGroups(add);
			data.enumerateBroadcasts([&](not_null<ChannelData*> channel) {
				add(channel);
			});
			ranges::sort(peers, [](auto a, auto b) {
				return QString::localeAwareCompare(a->name(), b->name()) < 0;
			});
			auto current = std::vector<PeerId>();
			for (const auto peer : peers) {
				current.push_back(peer->id);
			}
			empty->setVisible(peers.empty());
			empty->update();
			if (*ids == current) {
				return;
			}
			*ids = std::move(current);
			list->clear();
			for (const auto peer : peers) {
				const auto group = list->add(object_ptr<Ui::VerticalLayout>(list));
				const auto row = group->add(object_ptr<Ui::RpWidget>(group));
				row->setFixedHeight(st::adminListRowHeight);
				const auto photo = row->lifetime().make_state<Ui::PeerUserpicView>(
					peer->createUserpicView());
				const auto button = Ui::CreateChild<Ui::AbstractButton>(row);
				button->setPointerCursor(true);
				button->setAccessibleName(peer->name());
				row->sizeValue() | rpl::on_next([=](QSize size) {
					button->setGeometry(QRect(QPoint(), size));
				}, button->lifetime());
				button->events() | rpl::on_next([=](not_null<QEvent*> event) {
					const auto type = event->type();
					if (type == QEvent::Enter || type == QEvent::Leave
						|| type == QEvent::MouseButtonPress
						|| type == QEvent::MouseButtonRelease) {
						row->update();
					}
				}, button->lifetime());
				row->paintRequest() | rpl::on_next([=] {
					auto p = QPainter(row);
					if (button->isOver() || button->isDown()) {
						Ui::PaintMaterialStateLayer(p, row->rect(),
							button->isOver(), button->isDown(), st::adminListRadius);
					}
					const auto height = row->height();
					peer->paintUserpicLeft(p, *photo, 0,
						(height - st::adminListPhoto) / 2,
						row->width(), st::adminListPhoto);
					const auto rtl = style::RightToLeft();
					const auto left = st::adminListPhoto + st::adminListGap;
					const auto width = std::max(0, row->width() - left - 24);
					const auto x = rtl ? 24 : left;
					const auto align = rtl ? Qt::AlignRight : Qt::AlignLeft;
					const auto title = st::semiboldFont->elided(peer->name(), width);
					const auto type = peer->isBroadcast()
						? tr::lng_sr_chat_channel(tr::now)
						: tr::lng_sr_chat_group(tr::now);
					const auto username = peer->username();
					const auto subtitle = username.isEmpty()
						? type
						: type + u" \u00b7 @"_q + username;
					const auto total = st::semiboldFont->height + st::normalFont->height;
					const auto top = (height - total) / 2;
					p.setFont(st::semiboldFont);
					p.setPen(st::windowFg);
					p.drawText(QRect(x, top, width, st::semiboldFont->height),
						align | Qt::AlignVCenter, title);
					p.setFont(st::normalFont);
					p.setPen(st::windowSubTextFg);
					p.drawText(QRect(x, top + st::semiboldFont->height,
						width, st::normalFont->height), align | Qt::AlignVCenter,
						st::normalFont->elided(subtitle, width));
				}, row->lifetime());
				controller->session().downloaderTaskFinished()
				| rpl::on_next([=] { row->update(); }, row->lifetime());
				const auto details = group->add(
					object_ptr<Ui::SlideWrap<Ui::VerticalLayout>>(
						group,
						object_ptr<Ui::VerticalLayout>(group),
						style::margins(st::adminListPhoto + st::adminListGap, 0, 0, 12)));
				details->toggle(false, anim::type::instant);
				const auto content = details->entity();
				const auto summary = content->add(
					object_ptr<Ui::FlatLabel>(content, QString()),
					style::margins(0, 0, 0, 8));
				const auto open = content->add(object_ptr<Ui::RoundButton>(
					content,
					peer->isBroadcast()
						? tr::lng_context_open_channel()
						: tr::lng_context_open_group(),
					st::defaultActiveButton), style::al_left);
				open->setClickedCallback([=] {
					box->closeBox();
					controller->showPeerHistory(peer);
				});
				const auto updateSummary = [=] {
					auto lines = QStringList();
					if (const auto channel = peer->asChannel()) {
						if (channel->membersCountKnown()) {
							lines.push_back(peer->isBroadcast()
								? tr::lng_chat_status_subscribers(tr::now, lt_count_decimal, channel->membersCount())
								: tr::lng_chat_status_members(tr::now, lt_count_decimal, channel->membersCount()));
						}
					} else if (const auto chat = peer->asChat()) {
						if (chat->count > 0) {
							lines.push_back(tr::lng_chat_status_members(tr::now, lt_count_decimal, chat->count));
						}
					}
					const auto about = peer->about().simplified();
					if (!about.isEmpty()) {
						lines.push_back(about.size() > 240
							? about.left(240) + u"\u2026"_q
							: about);
					}
					summary->setText(lines.join(u'\n'));
					summary->setVisible(!lines.isEmpty());
				};
				updateSummary();
				controller->session().changes().peerUpdates(
					peer,
					Data::PeerUpdate::Flag::About
						| Data::PeerUpdate::Flag::Members
						| Data::PeerUpdate::Flag::FullInfo
				) | rpl::on_next([=] { updateSummary(); }, group->lifetime());
				row->paintRequest() | rpl::on_next([=] {
					auto p = QPainter(row);
					p.setRenderHint(QPainter::Antialiasing);
					auto pen = QPen(st::windowSubTextFg->c);
					pen.setWidthF(1.5);
					pen.setCapStyle(Qt::RoundCap);
					p.setPen(pen);
					const auto x = style::RightToLeft() ? 10 : row->width() - 10;
					const auto y = row->height() / 2;
					p.drawLine(x - 4, y, x + 4, y);
					if (!details->toggled()) {
						p.drawLine(x, y - 4, x, y + 4);
					}
				}, row->lifetime());
				button->setClickedCallback([=] {
					const auto expanded = !details->toggled();
					details->toggle(expanded, anim::type::normal);
					row->update();
					if (expanded) {
						controller->session().api().requestFullPeer(peer);
					}
				});
			}
		};
		const auto requestArchive = [=, &data] {
			if (const auto archive = data.folderLoaded(Data::Folder::kId)) {
				if (!data.chatsList(archive)->loaded()) {
					controller->session().api().requestDialogs(archive);
				}
			}
		};
		data.chatsListChanges() | rpl::on_next([=](Data::Folder*) {
			refresh();
			requestArchive();
		}, box->lifetime());
		data.chatsListLoadedEvents() | rpl::on_next([=](Data::Folder*) {
			refresh();
		}, box->lifetime());
		refresh();
		requestArchive();
	}));
}

[[nodiscard]] not_null<Ui::FlatLabel*> AddVersionLabel(
		not_null<Ui::RpWidget*> parent) {
	const auto label = Ui::CreateChild<Ui::FlatLabel>(
		parent.get(),
		st::mainMenuVersionLabel);
	if constexpr (!Platform::IsMacStoreBuild()
		&& !Platform::IsWindowsStoreBuild()) {
		Ui::InstallTooltip(label, [] {
			if constexpr (Platform::IsLinux()) {
				return u"Qt version: %1."_q.arg(QT_VERSION_STR);
			} else {
				return u"Build date: %1.\nQt version: %2."_q
					.arg(__DATE__)
					.arg(QT_VERSION_STR);
			}
		});
	}
	return label;
}

not_null<Ui::SettingsButton*> AddMyChannelsBox(
		not_null<Ui::SettingsButton*> button,
		not_null<SessionController*> controller,
		bool chats) {
	button->setAcceptBoth(true);

	const auto requestIcon = [=, session = &controller->session()](
			not_null<Ui::GenericBox*> box,
			Fn<void(not_null<DocumentData*>)> done) {
		const auto api = box->lifetime().make_state<MTP::Sender>(
			&session->mtp());
		api->request(MTPmessages_GetStickerSet(
			Data::InputStickerSet({
				.shortName = u"tg_placeholders_android"_q,
			}),
			MTP_int(0)
		)).done([=](const MTPmessages_StickerSet &result) {
			result.match([&](const MTPDmessages_stickerSet &data) {
				const auto &v = data.vdocuments().v;
				if (v.size() > 1) {
					done(session->data().processDocument(v[1]));
				}
			}, [](const MTPDmessages_stickerSetNotModified &) {
			});
		}).send();
	};
	const auto addIcon = [=](not_null<Ui::GenericBox*> box) {
		const auto widget = box->addRow(object_ptr<Ui::RpWidget>(box));
		widget->paintRequest(
		) | rpl::on_next([=] {
			auto p = QPainter(widget);
			p.setFont(st::boxTextFont);
			p.setPen(st::windowSubTextFg);
			p.drawText(
				widget->rect(),
				tr::lng_contacts_loading(tr::now),
				style::al_center);
		}, widget->lifetime());
		widget->resize(Size(st::maxStickerSize));
		widget->show();
		box->verticalLayout()->resizeToWidth(box->width());
		requestIcon(box, [=](not_null<DocumentData*> document) {
			const auto view = document->createMediaView();
			const auto origin = document->stickerSetOrigin();
			controller->session().downloaderTaskFinished(
			) | rpl::take_while([=] {
				if (view->bytes().isEmpty()) {
					return true;
				}
				auto owned = Lottie::MakeIcon({
					.json = Images::UnpackGzip(view->bytes()),
					.sizeOverride = Size(st::maxStickerSize),
				});
				const auto icon = owned.get();
				widget->lifetime().add([kept = std::move(owned)]{});
				widget->paintRequest(
				) | rpl::on_next([=] {
					auto p = QPainter(widget);
					icon->paint(p, (widget->width() - icon->width()) / 2, 0);
				}, widget->lifetime());
				icon->animate(
					[=] { widget->update(); },
					0,
					icon->framesCount());
				return false;
			}) | rpl::start(widget->lifetime());
			view->automaticLoad(origin, nullptr);
			view->videoThumbnailWanted(origin);
		});
	};

	const auto myChannelsBox = [=](not_null<Ui::GenericBox*> box) {
		box->setTitle(chats
			? tr::lng_notification_groups()
			: tr::lng_notification_channels());
		box->addButton(tr::lng_close(), [=] { box->closeBox(); });

		const auto st = box->lifetime().make_state<style::UserpicButton>(
			st::defaultUserpicButton);
		st->photoSize = st::defaultPeerListItem.photoSize;
		st->size = QSize(st->photoSize, st->photoSize);

		const auto megagroupMark = u"[s] "_q;
		const auto add = [&](
				not_null<PeerData*> peer,
				not_null<Ui::VerticalLayout*> container) {
			const auto row = container->add(
				object_ptr<Ui::AbstractButton>::fromRaw(
					Ui::CreateSimpleSettingsButton(
						container,
						st::defaultRippleAnimation,
						st::defaultSettingsButton.textBgOver)));
			row->resize(row->width(), st::defaultPeerListItem.height);
			const auto c = peer->asChannel();
			const auto g = peer->asChat();
			const auto count = c ? c->membersCount() : g->count;
			const auto text = std::make_shared<Ui::Text::String>(
				st::defaultPeerListItem.nameStyle,
				((c && c->isMegagroup()) ? megagroupMark : QString())
					+ peer->name());
			const auto status = std::make_shared<Ui::Text::String>(
				st::defaultTextStyle,
				(g && !g->amIn())
					? tr::lng_chat_status_unaccessible(tr::now)
					: !peer->username().isEmpty()
					? ('@' + peer->username())
					: (count > 0)
					? ((c && !c->isMegagroup())
						? tr::lng_chat_status_subscribers
						: tr::lng_chat_status_members)(
							tr::now,
							lt_count,
							count)
					: QString());
			row->paintRequest() | rpl::on_next([=] {
				auto p = QPainter(row);
				const auto &st = st::defaultPeerListItem;
				const auto availableWidth = row->width()
					- st::boxRowPadding.right()
					- st.namePosition.x();
				p.setPen(st.nameFg);
				auto context = Ui::Text::PaintContext{
					.position = st.namePosition,
					.outerWidth = availableWidth,
					.availableWidth = availableWidth,
					.elisionLines = 1,
				};
				text->draw(p, context);
				p.setPen(st.statusFg);
				context.position = st.statusPosition;
				status->draw(p, context);
			}, row->lifetime());
			row->setClickedCallback([=] {
				controller->showPeerHistory(peer);
			});
			using Button = Ui::UserpicButton;
			const auto userpic = Ui::CreateChild<Button>(row, peer, *st);
			userpic->move(st::defaultPeerListItem.photoPosition);
			userpic->setAttribute(Qt::WA_TransparentForMouseEvents);
		};

		const auto inaccessibleWrap = box->verticalLayout()->add(
			object_ptr<Ui::SlideWrap<Ui::VerticalLayout>>(
				box->verticalLayout(),
				object_ptr<Ui::VerticalLayout>(box->verticalLayout())));
		inaccessibleWrap->toggle(false, anim::type::instant);

		const auto &data = controller->session().data();
		auto ids = std::vector<PeerId>();
		auto inaccessibleIds = std::vector<PeerId>();

		if (chats) {
			data.enumerateGroups([&](not_null<PeerData*> peer) {
				peer = peer->migrateToOrMe();
				if (ranges::contains(ids, peer->id)) {
					return;
				}
				const auto c = peer->asChannel();
				const auto g = peer->asChat();
				if ((c && c->amCreator()) || (g && g->amCreator())) {
					if (g && !g->amIn()) {
						inaccessibleIds.push_back(peer->id);
						add(peer, inaccessibleWrap->entity());
					} else {
						add(peer, box->verticalLayout());
					}
					ids.push_back(peer->id);
				}
			});
		} else {
			data.enumerateBroadcasts([&](not_null<ChannelData*> channel) {
				if (channel->amCreator()
					&& !channel->isCommunity()
					&& !ranges::contains(ids, channel->id)) {
					ids.push_back(channel->id);
					add(channel, box->verticalLayout());
				}
			});
		}
		if (ids.empty()) {
			addIcon(box);
		}
		if (!inaccessibleIds.empty()) {
			const auto icon = [=] {
				return !inaccessibleWrap->toggled()
					? &st::menuIconGroups
					: &st::menuIconGroupsHide;
			};
			auto button = object_ptr<Ui::IconButton>(box, st::backgroundSwitchToDark);
			button->setClickedCallback([=, raw = button.data()] {
				inaccessibleWrap->toggle(
					!inaccessibleWrap->toggled(),
					anim::type::normal);
				raw->setIconOverride(icon(), icon());
			});
			button->setIconOverride(icon(), icon());
			box->addTopButton(std::move(button));
		}
	};

	using Menu = base::unique_qptr<Ui::PopupMenu>;
	const auto menu = button->lifetime().make_state<Menu>();
	button->addClickHandler([=](Qt::MouseButton which) {
		if (which != Qt::RightButton) {
			return;
		}

		(*menu) = base::make_unique_q<Ui::PopupMenu>(
			button,
			st::popupMenuWithIcons);
		(*menu)->addAction(
			(chats ? tr::lng_menu_my_groups : tr::lng_menu_my_channels)(
				tr::now),
			[=] { controller->uiShow()->showBox(Box(myChannelsBox)); },
			chats ? &st::menuIconGroups : &st::menuIconChannel);
		(*menu)->popup(QCursor::pos());
	});

	return button;
}

void SetupMenuBots(
		not_null<Ui::VerticalLayout*> container,
		not_null<Window::SessionController*> controller,
		const style::SettingsButton *buttonStyle,
		Fn<void(not_null<Ui::SettingsButton*>)> onButtonAdded) {
	const auto &resolvedStyle = buttonStyle ? *buttonStyle : st::mainMenuButton;
	const auto wrap = container->add(
		object_ptr<Ui::VerticalLayout>(container));
	const auto bots = &controller->session().attachWebView();
	const auto iconLoadLifetime = wrap->lifetime().make_state<
		rpl::lifetime
	>();

	rpl::single(
		rpl::empty
	) | rpl::then(
		bots->attachBotsUpdates()
	) | rpl::on_next([=, &resolvedStyle] {
		const auto width = container->widthNoMargins();
		wrap->clear();
		for (const auto &bot : bots->attachBots()) {
			const auto user = bot.user;
			if (!bot.inMainMenu || !bot.media || user->isOldWalletBot()) {
				continue;
			} else if (const auto media = bot.media; !media->loaded()) {
				if (!*iconLoadLifetime) {
					const auto &session = user->session();
					*iconLoadLifetime = session.downloaderTaskFinished(
					) | rpl::on_next([=] {
						if (media->loaded()) {
							iconLoadLifetime->destroy();
							bots->notifyBotIconLoaded();
						}
					});
				}
				continue;
			}
			const auto button = wrap->add(object_ptr<Ui::SettingsButton>(
				wrap,
				rpl::single(bot.name),
				resolvedStyle));
			if (onButtonAdded) {
				onButtonAdded(button);
			}
			const auto menu = button->lifetime().make_state<
				base::unique_qptr<Ui::PopupMenu>
			>();
			const auto icon = Ui::CreateChild<InlineBots::MenuBotIcon>(
				button,
				bot.media);
			button->heightValue(
			) | rpl::on_next([=, iconLeft = resolvedStyle.iconLeft](int height) {
				icon->move(
					iconLeft,
					(height - icon->height()) / 2);
			}, button->lifetime());
			const auto weak = base::make_weak(container);
			const auto show = controller->uiShow();
			button->setAcceptBoth(true);
			button->clicks(
			) | rpl::on_next([=](Qt::MouseButton which) {
				if (which == Qt::LeftButton) {
					bots->open({
						.bot = user,
						.context = { .controller = controller },
						.source = InlineBots::WebViewSourceMainMenu(),
					});
					if (weak) {
						controller->window().hideSettingsAndLayer();
					}
				} else {
					(*menu) = nullptr;
					(*menu) = base::make_unique_q<Ui::PopupMenu>(
						button,
						st::popupMenuWithIcons);
					(*menu)->addAction(
						tr::lng_bot_remove_from_menu(tr::now),
						[=] { bots->removeFromMenu(show, user); },
						&st::menuIconDelete);
					(*menu)->popup(QCursor::pos());
				}
			}, button->lifetime());
		}
		wrap->resizeToWidth(width);
	}, wrap->lifetime());
}

} // namespace Window
