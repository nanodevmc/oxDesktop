/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "info/profile/info_profile_pills.h"

#include "data/data_saved_music.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "history/history_item.h"
#include "info/profile/info_profile_balance_pill.h"
#include "info/profile/info_profile_music_button.h"
#include "info/profile/info_profile_top_bar.h"
#include "oxdesk/oxdesk_config.h"
#include "ui/text/format_song_document_name.h"
#include "ui/rect.h"
#include "wallet/wallet_card_view.h"

#include "styles/style_info.h"
#include "styles/style_info_profile_top_bar.h"

namespace Info::Profile {
namespace {

[[nodiscard]] rpl::producer<DocumentData*> ProfileMusicValue(
		not_null<UserData*> user) {
	const auto savedMusic = &user->owner().savedMusic();
	const auto peerId = user->id;
	return rpl::single(
		peerId
	) | rpl::then(
		savedMusic->changed() | rpl::filter(rpl::mappers::_1 == peerId)
	) | rpl::map([=]() -> DocumentData* {
		const auto &list = savedMusic->list(peerId);
		const auto media = list.empty() ? nullptr : list.front()->media();
		return media ? media->document() : nullptr;
	}) | rpl::distinct_until_changed();
}

} // namespace

PillsRow::PillsRow(
	not_null<Ui::RpWidget*> parent,
	not_null<Window::SessionController*> controller,
	not_null<UserData*> user,
	rpl::producer<std::optional<QColor>> edgeColor,
	Fn<void()> showSavedMusic,
	bool underButtons)
: _parent(parent)
, _balance(std::make_unique<BalancePill>(
	parent,
	user,
	rpl::duplicate(edgeColor)))
, _music(std::make_unique<MusicButton>(parent)) {
	const auto balance = _balance.get();
	balance->setClickedCallback([=] {
		if (balance->actionable()) {
			Wallet::ShowCardView(controller, user, balance);
		}
	});
	const auto music = _music.get();
	music->setClickedCallback([=] {
		if (music->actionable() && showSavedMusic) {
			showSavedMusic();
		}
	});

	std::move(
		edgeColor
	) | rpl::on_next([=](std::optional<QColor> color) {
		music->setOverrideBg(color);
	}, _lifetime);

	ProfileMusicValue(
		user
	) | rpl::on_next([=](DocumentData *document) {
		if (document) {
			music->updateData({ Ui::Text::FormatSongNameFor(document) });
			music->show();
		} else {
			music->hide();
		}
	}, _lifetime);

	// Without the action buttons the row fits the gap below the status.
	if (underButtons) {
		_reserve = rpl::combine(
			balance->shownValue(),
			music->shownValue(),
			Extera::Config::Instance().boolChanges(u"profile_show_balance"_q),
			Extera::Config::Instance().boolChanges(u"profile_show_music"_q)
		) | rpl::map([](
				bool hasBalance,
				bool hasMusic,
				bool showBalance,
				bool showMusic) {
			return ((hasBalance && showBalance)
				|| (hasMusic && showMusic))
				? st::infoProfileTopBarPillsReserve
				: 0;
		});
	}

	rpl::merge(
		balance->naturalWidthValue() | rpl::to_empty,
		balance->shownValue() | rpl::to_empty,
		music->naturalWidthValue() | rpl::to_empty,
		music->shownValue() | rpl::to_empty
	) | rpl::on_next([=] {
		layout();
	}, _lifetime);
	rpl::merge(
		Extera::Config::Instance().boolChanges(u"profile_show_balance"_q)
			| rpl::to_empty,
		Extera::Config::Instance().boolChanges(u"profile_show_music"_q)
			| rpl::to_empty
	) | rpl::on_next([=] {
		layout();
	}, _lifetime);
}

PillsRow::~PillsRow() = default;

rpl::producer<int> PillsRow::reserveValue() const {
	return _reserve.value();
}

void PillsRow::place(int top, float64 progress) {
	(void)progress;
	const auto pillHeight = st::infoProfileBalancePillHeight;
	const auto fits = _parent->height() >= pillHeight;
	_top = fits ? std::clamp(top, 0, _parent->height() - pillHeight) : 0;
	_balance->setOpacity(_showBalance && fits ? 1. : 0.);
	_music->setOpacity(_showMusic && fits ? 1. : 0.);
	if (_outerWidth != _parent->width()) {
		layout();
	} else {
		_balance->move(_balance->x(), _top);
		_music->move(_music->x(), _top);
	}
}

rpl::lifetime &PillsRow::lifetime() {
	return _lifetime;
}

void PillsRow::layout() {
	_outerWidth = _parent->width();
	const auto &padding = st::infoProfileTopBarActionButtonsPadding;
	const auto available = std::max(_outerWidth - rect::m::sum::h(padding), 0);
	const auto hasBalance = !_balance->isHidden()
		&& Extera::Bool(u"profile_show_balance"_q, true);
	const auto hasMusic = !_music->isHidden()
		&& Extera::Bool(u"profile_show_music"_q, true);
	_showBalance = hasBalance && available >= _balance->minimumWidth();
	auto balanceWidth = 0;
	if (_showBalance) {
		_balance->resizeToNaturalWidth(available);
		const auto fitted = _balance->fittedWidth();
		if (fitted < _balance->width()) {
			_balance->resizeToWidth(fitted);
		}
		balanceWidth = _balance->width();
		_showBalance = balanceWidth <= available;
		if (!_showBalance) {
			balanceWidth = 0;
		}
	}
	const auto gap = _showBalance && hasMusic
		? st::infoProfileTopBarPillsGap
		: 0;
	const auto remaining = std::max(available - balanceWidth - gap, 0);
	_showMusic = hasMusic && remaining >= _music->minimumWidth();
	auto musicWidth = 0;
	if (_showMusic) {
		_music->resizeToNaturalWidth(remaining);
		musicWidth = _music->width();
		_showMusic = musicWidth <= remaining;
		if (!_showMusic) {
			musicWidth = 0;
		}
	}
	const auto actualGap = _showBalance && _showMusic ? gap : 0;
	const auto contentWidth = musicWidth + actualGap + balanceWidth;
	const auto left = std::clamp(
		padding.left() + (available - contentWidth) / 2,
		0,
		std::max(_outerWidth - contentWidth, 0));
	_music->move(left, _top);
	_balance->move(left + musicWidth + actualGap, _top);
	const auto fits = _parent->height() >= st::infoProfileBalancePillHeight;
	_balance->setOpacity(_showBalance && fits ? 1. : 0.);
	_music->setOpacity(_showMusic && fits ? 1. : 0.);
}

void TopBar::setupPills(
		not_null<Window::SessionController*> controller,
		Fn<void()> showSavedMusic) {
	const auto user = _peer->asUser();
	if (!user
		|| _savedMessages
		|| _topic
		|| !(_source == Source::Profile
			|| (_source == Source::Stories && user->isSelf()))) {
		return;
	}
	_pills = std::make_unique<PillsRow>(
		this,
		controller,
		user,
		_edgeColor.value(),
		std::move(showSavedMusic),
		_hasActions);
	_pills->reserveValue(
	) | rpl::on_next([=](int reserve) {
		applyPillsReserve(reserve);
	}, _pills->lifetime());
}

void TopBar::applyPillsReserve(int reserve) {
	const auto applied = _pillsReserve.current();
	if (applied == reserve) {
		return;
	}
	const auto base = QWidget::maximumHeight() - applied;
	QWidget::setMaximumHeight(base + reserve);
	_cachedGradient = QImage();
	_cachedClipPath = QPainterPath();
	_pillsReserve = reserve;
	updateLabelsPosition();
	update();
}

rpl::producer<int> TopBar::desiredHeightValue() const {
	return _pillsReserve.value() | rpl::map([=] {
		return QWidget::maximumHeight();
	});
}

} // namespace Info::Profile
