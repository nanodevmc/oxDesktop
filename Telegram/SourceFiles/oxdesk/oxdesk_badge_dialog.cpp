#include "oxdesk/oxdesk_badge_dialog.h"

#include "data/data_peer.h"
#include "oxdesk/oxdesk_arrow_3d.h"
#include "oxdesk/oxdesk_badges.h"
#include "core/click_handler_types.h"
#include "lang/lang_keys.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"
#include "ui/painter.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/labels.h"
#include "ui/layers/generic_box.h"
#include "ui/vertical_list.h"
#include "window/window_session_controller.h"

#include <QtCore/QPointF>
#include <QtGui/QConicalGradient>
#include <QtGui/QLinearGradient>
#include <QtGui/QPainter>
#include <algorithm>

namespace Extera {
namespace {

[[nodiscard]] QString RoleLabel(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner: return tr::lng_oxd_badge_role_owner(tr::now);
	case BadgeKind::Developer: return tr::lng_oxd_badge_role_developer(tr::now);
	case BadgeKind::Official: return tr::lng_oxd_badge_role_official(tr::now);
	case BadgeKind::Extera: return tr::lng_oxd_badge_role_supporter(tr::now);
	case BadgeKind::Bughelper: return tr::lng_oxd_badge_role_bughunter(tr::now);
	case BadgeKind::Donor: return tr::lng_oxd_badge_role_donor(tr::now);
	case BadgeKind::Trusted: return tr::lng_oxd_badge_trusted_label(tr::now);
	case BadgeKind::Custom:
	case BadgeKind::None: return QString();
	}
	Unexpected("Badge kind");
}

[[nodiscard]] QColor RoleColor(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner:
	case BadgeKind::Developer: return QColor(0x8E, 0x6C, 0xFF);
	case BadgeKind::Official: return QColor(0x2F, 0x8C, 0xFF);
	case BadgeKind::Bughelper: return QColor(0x2E, 0xB8, 0x72);
	case BadgeKind::Donor: return QColor(0xF2, 0xA1, 0x2C);
	default: return st::windowBgActive->c;
	}
}

void PaintBadgeHero(
		QPainter &p,
		QRect rect,
		QColor accent) {
	const auto bounds = QRectF(rect).adjusted(.5, .5, -.5, -.5);
	auto start = accent;
	start.setAlphaF(.24);
	auto end = st::windowBgOver->c;
	end.setAlphaF(.96);
	auto gradient = QLinearGradient(bounds.topLeft(), bounds.bottomRight());
	gradient.setColorAt(0., start);
	gradient.setColorAt(.55, end);
	gradient.setColorAt(1., st::windowBg->c);
	p.setPen(Qt::NoPen);
	p.setBrush(gradient);
	p.drawRoundedRect(bounds, st::boxRadius, st::boxRadius);

	const auto center = QPointF(bounds.center().x(), 82.);
	auto halo = accent;
	halo.setAlphaF(.12);
	p.setBrush(halo);
	p.drawEllipse(center, 82., 82.);
	auto ring = accent;
	ring.setAlphaF(.48);
	p.setBrush(Qt::NoBrush);
	p.setPen(QPen(ring, 1.4));
	p.drawEllipse(center, 70., 70.);
	QConicalGradient sweep(center, -24.);
	for (auto i = 0; i <= 8; ++i) {
		auto color = accent;
		color.setAlphaF((i % 2) ? .1 : .55);
		sweep.setColorAt(i / 8., color);
	}
	p.setPen(QPen(QBrush(sweep), 3.));
	p.drawArc(QRectF(center.x() - 76, center.y() - 76, 152, 152), 20 * 16, 275 * 16);
}

} // namespace

void ShowBadgeProfileDialog(
		not_null<Window::SessionController*> controller,
		not_null<PeerData*> peer,
		const QString &description) {
	const auto ours = IsOxDesktopBadge(peer);
	const auto number = BadgeNumber(peer);
	const auto kind = BadgeKindFor(peer);
	const auto role = RoleLabel(kind);
	const auto roleColor = RoleColor(kind);
	const auto name = peer->name();
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setStyle(st::exteraInstallBox);
		box->setWidth(st::exteraInstallWidth + 24);
		box->setNoContentMargin(true);
		box->addTopButton(st::boxTitleClose, [=] { box->closeBox(); });

		const auto hero = box->addRow(
			object_ptr<Ui::FixedHeightWidget>(box, 198),
			style::margins(12, 8, 12, 4));
		hero->paintRequest() | rpl::on_next([=] {
			auto p = QPainter(hero);
			auto hq = PainterHighQualityEnabler(p);
			PaintBadgeHero(p, hero->rect(), roleColor);
		}, hero->lifetime());

		const auto model = Ui::CreateChild<Arrow3DWidget>(hero);
		if (ours) {
			model->setModel(Arrow3DWidget::Model::OxDelta);
		}
		model->setSupporterNumber(number);
		model->setAccentColor({ roleColor, st::boxBg->c });
		const auto modelSize = 136;
		hero->widthValue() | rpl::on_next([=](int width) {
			model->setGeometry((width - modelSize) / 2, 14,
				modelSize, modelSize);
		}, hero->lifetime());
		model->show();

		box->addRow(
			object_ptr<Ui::FlatLabel>(
				box,
				rpl::single(name),
				st::exteraBadgeProfileName),
			style::margins(22, 8, 22, 0),
			style::al_justify);
		const auto brand = ours ? u"oxDesktop"_q : u"exteraGram"_q;
		const auto subtitle = (number > 0)
			? brand + u"  ·  #"_q + QString::number(number)
			: brand;
		box->addRow(
			object_ptr<Ui::FlatLabel>(
				box,
				rpl::single(subtitle),
				st::exteraBadgeProfileSubtitle),
			style::margins(22, 4, 22, 8),
			style::al_justify);

		if (!role.isEmpty()) {
			const auto font = st::semiboldFont;
			const auto chip = box->addRow(
				object_ptr<Ui::FixedHeightWidget>(box, font->height + 12),
				style::margins(22, 0, 22, 12));
			chip->paintRequest() | rpl::on_next([=] {
				auto p = QPainter(chip);
				auto hq = PainterHighQualityEnabler(p);
				const auto height = chip->height();
				const auto width = std::min(
					font->width(role) + height + 8,
					chip->width());
				const auto rect = QRect((chip->width() - width) / 2, 0,
					width, height);
				auto tint = roleColor;
				tint.setAlphaF(.16);
				p.setPen(Qt::NoPen);
				p.setBrush(tint);
				p.drawRoundedRect(rect, height / 2., height / 2.);
				p.setFont(font);
				p.setPen(roleColor);
				p.drawText(rect, role, style::al_center);
			}, chip->lifetime());
		}

		const auto card = box->addRow(
			object_ptr<Ui::VerticalLayout>(box),
			st::exteraInstallCardMargin,
			style::al_justify);
		card->paintRequest() | rpl::on_next([=] {
			auto p = QPainter(card);
			auto hq = PainterHighQualityEnabler(p);
			p.setPen(QPen(st::windowBgRipple->c, 1.));
			p.setBrush(st::windowBgOver->c);
			p.drawRoundedRect(
				QRectF(card->rect()).adjusted(.5, .5, -.5, -.5),
				st::exteraInstallCardRadius,
				st::exteraInstallCardRadius);
			auto marker = roleColor;
			marker.setAlphaF(.8);
			p.setPen(Qt::NoPen);
			p.setBrush(marker);
			p.drawRoundedRect(QRectF(1, 16, 3, card->height() - 32), 1.5, 1.5);
		}, card->lifetime());
		const auto detail = (peer->username().compare(
			u"oxsup_bot"_q, Qt::CaseInsensitive) == 0)
			? tr::lng_oxd_support_bot_badge(tr::now)
			: description;
		card->add(
			object_ptr<Ui::FlatLabel>(
				card,
				rpl::single(detail),
				st::exteraBadgeProfileDescription),
			st::exteraInstallCardPadding,
			style::al_justify);

		box->addRow(
			object_ptr<Ui::FlatLabel>(
				box,
				ours
					? tr::lng_oxd_badge_notice()
					: tr::lng_extera_badge_notice(),
				st::boxDividerLabel),
			style::margins(22, 10, 22, 4),
			style::al_center);

		const auto buy = ours && (number == 0);
		const auto action = box->addRow(
			object_ptr<Ui::RoundButton>(
				box,
				rpl::single(buy
					? tr::lng_oxd_badge_get(tr::now)
					: tr::lng_oxd_support_title(tr::now)),
				st::exteraInstallButton),
			st::exteraInstallButtonMargin);
		action->setFullRadius(true);
		action->setTextTransform(Ui::RoundButtonTextTransform::NoTransform);
		box->widthValue() | rpl::on_next([=](int width) {
			const auto margin = st::exteraInstallButtonMargin;
			action->setFullWidth(std::max(
				0,
				width - margin.left() - margin.right()));
		}, action->lifetime());
		action->setClickedCallback([=] {
			box->closeBox();
			UrlClickHandler::Open(ours
				? (buy
					? u"https://t.me/oxsup_bot?start=buy"_q
					: u"https://t.me/oxsup_bot?start=support"_q)
				: u"https://t.me/exteraAuthBot?start=donate"_q);
		});

		const auto closeRow = box->addRow(
			object_ptr<Ui::FixedHeightWidget>(box, 46),
			st::exteraInstallCancelMargin);
		const auto close = Ui::CreateChild<Ui::RoundButton>(
			closeRow,
			rpl::single(tr::lng_close(tr::now)),
			st::exteraInstallCancel);
		close->setFullRadius(true);
		close->setTextTransform(Ui::RoundButtonTextTransform::NoTransform);
		close->setClickedCallback([=] { box->closeBox(); });
		closeRow->widthValue() | rpl::on_next([=](int width) {
			close->setGeometry(
				0,
				0,
				width,
				closeRow->height());
			close->setFullWidth(width);
		}, close->lifetime());
	}));
}

} // namespace Extera
