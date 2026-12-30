/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "data/components/recent_shared_media_gifts.h"

#include "api/api_credits.h" // InputSavedStarGiftId
#include "api/api_premium.h"
#include "apiwrap.h"
#include "boxes/star_gift_box.h"
#include "chat_helpers/compose/compose_show.h"
#include "data/data_document.h"
#include "data/data_peer.h"
#include "data/data_session.h"
#include "extera/extera_plugins.h"
#include "lang/lang_keys.h"
#include "main/main_app_config.h"
#include "main/main_session.h"
#include "ui/toast/toast.h"

#include <QtCore/QJsonArray>
#include <set>

namespace Data {
namespace {

constexpr auto kReloadThreshold = 60 * crl::time(1000);
constexpr auto kMaxGifts = 3;
constexpr auto kMaxPinnedGifts = 6;

QString PluginGiftId(const SavedStarGiftId &id) {
	return id.isUser()
		? u"u"_q + QString::number(id.userMessageId().bare)
		: u"c"_q + QString::number(id.chatSavedId());
}

QJsonObject GiftAction(
		not_null<PeerData*> peer,
		const std::vector<SavedStarGift> &gifts,
		QJsonObject action) {
	auto entries = QJsonArray();
	for (const auto &gift : gifts) {
		entries.push_back(QJsonObject{
			{ u"id"_q, PluginGiftId(gift.manageId) },
			{ u"pinned"_q, gift.pinned },
			{ u"date"_q, double(gift.date) },
		});
	}
	if (action.value(u"action"_q).toString() == u"toggle"_q) {
		const auto target = action.value(u"target"_q).toString();
		const auto found = ranges::any_of(gifts, [&](const SavedStarGift &gift) {
			return PluginGiftId(gift.manageId) == target;
		});
		if (!found) {
			entries.push_back(QJsonObject{
				{ u"id"_q, target },
				{ u"pinned"_q, false },
			});
		}
	}
	action.insert(u"gifts"_q, entries);
	return Extera::Plugins::NotifyGiftAction(
		Extera::Plugins::DialogId(peer),
		action);
}

[[nodiscard]] Fn<void(const MTP::Error&)> PinError(
		std::shared_ptr<ChatHelpers::Show> show) {
	return [=](const MTP::Error &error) {
		if (show
			&& !MTP::IgnoreError(error)
			&& !Ui::ShowGiftErrorToast(show, error)) {
			MTP::ShowErrorFallback(show, error);
		}
	};
}
}

} // namespace

RecentSharedMediaGifts::RecentSharedMediaGifts(
	not_null<Main::Session*> session)
: _session(session) {
}

RecentSharedMediaGifts::~RecentSharedMediaGifts() = default;

std::vector<Data::SavedStarGift> RecentSharedMediaGifts::filterGifts(
		const std::deque<Data::SavedStarGift> &gifts,
		bool onlyPinnedToTop) {
	auto result = std::vector<Data::SavedStarGift>();
	const auto maxCount = onlyPinnedToTop ? kMaxPinnedGifts : kMaxGifts;
	for (const auto &gift : gifts) {
		if (!onlyPinnedToTop || gift.pinned) {
			result.push_back(gift);
			if (result.size() >= maxCount) {
				break;
			}
		}
	}
	return result;
}

void RecentSharedMediaGifts::request(
		not_null<PeerData*> peer,
		Fn<void(std::vector<SavedStarGift>)> done,
		bool onlyPinnedToTop,
		Fn<void(const MTP::Error&)> fail) {
	auto &entry = _recent[peer->id];
	if (entry.lastRequestTime
		&& entry.lastRequestTime + kReloadThreshold > crl::now()) {
		done(filterGifts(entry.gifts, onlyPinnedToTop));
		return;
	}
	const auto callback = [=](const MTP::Error *error) {
		if (error && fail) {
			fail(*error);
		} else {
			done(filterGifts(_recent[peer->id].gifts, onlyPinnedToTop));
		}
	};
	if (entry.requestId) {
		entry.pendingCallbacks.push_back(callback);
		return;
	}
	const auto finish = [=](const MTP::Error *error) {
		auto &entry = _recent[peer->id];
		entry.requestId = 0;
		const auto pending = base::take(entry.pendingCallbacks);
		callback(error);
		for (const auto &other : pending) {
			other(error);
		}
	};
	entry.requestId = peer->session().api().request(
		MTPpayments_GetSavedStarGifts(
			MTP_flags(0),
			peer->input(),
			MTP_int(0), // collection_id
			MTP_string(QString()),
			MTP_int(kMaxPinnedGifts)
	)).done([=](const MTPpayments_SavedStarGifts &result) {
		const auto &data = result.data();
		const auto owner = &peer->owner();
		owner->processUsers(data.vusers());
		owner->processChats(data.vchats());
		auto &entry = _recent[peer->id];
		entry.lastRequestTime = crl::now();
		entry.gifts.clear();

		for (const auto &gift : data.vgifts().v) {
			if (auto parsed = Api::FromTL(peer, gift)) {
				entry.gifts.push_back(std::move(*parsed));
			}
		}

		finish(nullptr);
	}).fail([=](const MTP::Error &error) { finish(&error); }).send();
}

void RecentSharedMediaGifts::clearLastRequestTime(
		not_null<PeerData*> peer) {
	const auto it = _recent.find(peer->id);
	if (it != _recent.end()) {
		it->second.lastRequestTime = 0;
	}
}

void RecentSharedMediaGifts::updatePinnedOrder(
		std::shared_ptr<ChatHelpers::Show> show,
		not_null<PeerData*> peer,
		const std::vector<SavedStarGift> &gifts,
		const std::vector<Data::SavedStarGiftId> &manageIds,
		Fn<void()> done) {
	auto inputs = QVector<MTPInputSavedStarGift>();
	inputs.reserve(manageIds.size());
	for (const auto &id : manageIds) {
		inputs.push_back(Api::InputSavedStarGiftId(id));
	}

	_session->api().request(MTPpayments_ToggleStarGiftsPinnedToTop(
		peer->input(),
		MTP_vector<MTPInputSavedStarGift>(std::move(inputs))
	)).done([=] {
		auto result = std::deque<SavedStarGift>();
		for (const auto &id : manageIds) {
			for (const auto &gift : gifts) {
				if (gift.manageId == id) {
					result.push_back(gift);
					break;
				}
			}
		}
		_recent[peer->id].gifts = std::move(result);
		if (done) {
			done();
		}
	}).fail(PinError(show)).send();
}

void RecentSharedMediaGifts::togglePinned(
		std::shared_ptr<ChatHelpers::Show> show,
		not_null<PeerData*> peer,
		const Data::SavedStarGiftId &manageId,
		bool pinned,
		std::shared_ptr<Data::UniqueGift> uniqueData,
		std::shared_ptr<Data::UniqueGift> replacingData,
		const Data::SavedStarGiftId &replacingId) {
	const auto limit = _session->appConfig().pinnedGiftsLimit();
	const auto performToggle = [=](const std::vector<SavedStarGift> &gifts) {
		auto manageIds = std::vector<Data::SavedStarGiftId>();

		for (const auto &gift : gifts) {
			const auto &unique = gift.info.unique;
			const auto replaced = replacingData
				&& unique
				&& (unique->id == replacingData->id);
			if (gift.pinned && !replaced && gift.manageId != manageId) {
				manageIds.push_back(gift.manageId);
			}
		}
		if (pinned) {
			if (manageIds.size() >= limit) {
				return;
			}
			manageIds.push_back(manageId);
		}
		const auto decision = GiftAction(peer, gifts, QJsonObject{
			{ u"action"_q, u"toggle"_q },
			{ u"target"_q, PluginGiftId(manageId) },
			{ u"pinned"_q, pinned },
			{ u"limit"_q, limit },
		});
		if (decision.contains(u"order"_q)) {
			const auto order = decision.value(u"order"_q).toArray();
			auto selected = std::vector<SavedStarGiftId>();
			for (const auto &value : order) {
				const auto key = value.toString();
				if (key == PluginGiftId(manageId)) {
					selected.push_back(manageId);
					continue;
				}
				for (const auto &gift : gifts) {
					if (gift.pinned && PluginGiftId(gift.manageId) == key) {
						selected.push_back(gift.manageId);
						break;
					}
				}
			}
			const auto hasTarget = ranges::find(selected, manageId)
				!= end(selected);
			if (selected.size() != order.size()
				|| selected.size() > limit
				|| hasTarget != pinned
				|| std::set<SavedStarGiftId>(
					begin(selected), end(selected)).size() != selected.size()) {
				return;
			}
			manageIds = std::move(selected);
		}

		const auto updateLocal = [=] {
				using GiftAction = Data::GiftUpdate::Action;
				if (replacingId) {
					_session->data().notifyGiftUpdate({
						.id = replacingId,
						.action = GiftAction::Unpin,
					});
				}
				_session->data().notifyGiftUpdate({
					.id = manageId,
					.action = (pinned ? GiftAction::Pin : GiftAction::Unpin),
				});
				if (pinned) {
					show->showToast({
						.title = (uniqueData
							? tr::lng_gift_pinned_done_title(
								tr::now,
								lt_gift,
								Data::UniqueGiftName(*uniqueData))
							: QString()),
						.text = (replacingData
							? tr::lng_gift_pinned_done_replaced(
								tr::now,
								lt_gift,
								TextWithEntities{
									Data::UniqueGiftName(*replacingData),
								},
								tr::marked)
							: tr::lng_gift_pinned_done(
								tr::now,
								tr::marked)),
						.duration = Ui::Toast::kDefaultDuration * 2,
					});
				}
			};

			if (!pinned) {
				updatePinnedOrder(show, peer, gifts, manageIds, updateLocal);
			} else {
				_session->api().request(MTPpayments_GetSavedStarGift(
					MTP_vector<MTPInputSavedStarGift>(
						1,
						Api::InputSavedStarGiftId(manageId))
				)).done([=](const MTPpayments_SavedStarGifts &result) {
					const auto &list = result.data().vgifts().v;
					if (list.isEmpty()) {
						return;
					}
					if (auto parsed = Api::FromTL(peer, list.front())) {
						auto updatedGifts = std::vector<SavedStarGift>();
						for (const auto &gift : gifts) {
							if (gift.pinned && gift.manageId != manageId) {
								updatedGifts.push_back(gift);
							}
						}
						parsed->pinned = true;
						updatedGifts.push_back(*parsed);
						updatePinnedOrder(
							show,
							peer,
							updatedGifts,
							manageIds,
							updateLocal);
					}
				}).send();
			}
	};

	if (pinned && !replacingData) {
		const auto i = _recent.find(peer->id);
		if (i != end(_recent)
			&& ranges::count(
				i->second.gifts,
				true,
				&SavedStarGift::pinned) >= limit) {
			clearLastRequestTime(peer);
		}
	}
	request(peer, performToggle, true, PinError(show));
}

void RecentSharedMediaGifts::reorderPinned(
		std::shared_ptr<ChatHelpers::Show> show,
		not_null<PeerData*> peer,
		int oldPosition,
		int newPosition) {
	const auto performReorder = [=](const std::vector<SavedStarGift> &gifts) {
		if (oldPosition < 0 || oldPosition >= gifts.size()
			|| newPosition < 0 || newPosition >= gifts.size()
			|| oldPosition == newPosition) {
			return;
		}

		auto manageIds = std::vector<Data::SavedStarGiftId>();
		manageIds.reserve(gifts.size());
		for (const auto &gift : gifts) {
			manageIds.push_back(gift.manageId);
		}
		base::reorder(manageIds, oldPosition, newPosition);
		const auto decision = GiftAction(peer, gifts, QJsonObject{
			{ u"action"_q, u"reorder"_q },
			{ u"from"_q, oldPosition },
			{ u"to"_q, newPosition },
		});
		if (decision.contains(u"order"_q)) {
			const auto order = decision.value(u"order"_q).toArray();
			auto selected = std::vector<SavedStarGiftId>();
			for (const auto &value : order) {
				for (const auto &gift : gifts) {
					if (PluginGiftId(gift.manageId) == value.toString()) {
						selected.push_back(gift.manageId);
						break;
					}
				}
			}
			if (selected.size() != gifts.size()
				|| std::set<SavedStarGiftId>(
					begin(selected), end(selected)).size() != selected.size()) {
				return;
			}
			manageIds = std::move(selected);
		}

		updatePinnedOrder(show, peer, gifts, manageIds, nullptr);
	};

	request(peer, performReorder, true, PinError(show));
}

} // namespace Data
