#include "oxdesk/oxdesk_settings_profile_preview.h"

#include "data/data_birthday.h"
#include "data/data_channel.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "lang/lang_keys.h"
#include "main/main_session.h"
#include "oxdesk/oxdesk_config.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"
#include "ui/painter.h"

#include <QtCore/QStringList>
#include <QtGui/QPainter>

namespace Settings {
namespace {

[[nodiscard]] bool Enabled(QStringView key) {
	return Extera::Config::Instance().boolValue(key.toString());
}

void PaintProfileHeader(QPainter &p, const QString &name) {
	p.setPen(Qt::NoPen);
	p.setBrush(st::windowBg);
	p.drawEllipse(QRect(18, 18, 56, 56));
	p.setPen(st::activeButtonFg);
	p.setFont(st::semiboldFont);
	p.drawText(QRect(18, 18, 56, 56), Qt::AlignCenter,
		name.left(1).toUpper());
	p.setPen(st::windowFg);
	p.drawText(QRect(88, 18, 250, 25), Qt::AlignVCenter,
		st::semiboldFont->elided(name, 250));
	p.setFont(st::normalFont);
	p.setPen(st::windowSubTextFg);
	p.drawText(QRect(88, 47, 250, 22), Qt::AlignVCenter,
		tr::lng_extera_profile(tr::now));
}

} // namespace

QPixmap MakeProfileSettingsPreview(not_null<Main::Session*> session) {
	constexpr auto kWidth = 360;
	constexpr auto kHeight = 304;
	auto result = QPixmap(kWidth, kHeight);
	result.fill(Qt::transparent);
	auto p = QPainter(&result);
	auto hq = PainterHighQualityEnabler(p);
	p.setPen(Qt::NoPen);
	p.setBrush(st::windowBg);
	p.drawRoundedRect(QRect(0, 0, kWidth, kHeight), 14, 14);

	p.setBrush(st::activeButtonBg);
	p.drawRoundedRect(QRect(0, 0, kWidth, 92), 14, 14);
	p.drawRect(QRect(0, 70, kWidth, 22));
	const auto user = session->user();
	PaintProfileHeader(p, user->name());

	auto rows = QStringList();
	if (Enabled(u"profile_show_username") && !user->username().isEmpty()) {
		rows.push_back(u"@"_q + user->username());
	}
	if (Enabled(u"profile_show_phone") && !user->phone().isEmpty()) {
		rows.push_back(user->phone());
	}
	if (Enabled(u"profile_show_birthday") && user->birthday()) {
		rows.push_back(Data::BirthdayText(user->birthday()));
	}
	if (Enabled(u"profile_show_personal_channel")
		&& user->personalChannelId()) {
		const auto channelName = session->data()
			.channel(user->personalChannelId())->name();
		if (!channelName.isEmpty()) {
			rows.push_back(channelName);
		}
	}
	auto y = 112;
	for (const auto &text : rows) {
		p.setPen(st::windowFg);
		p.setFont(st::normalFont);
		p.drawText(QRect(20, y, kWidth - 40, 22), Qt::AlignVCenter,
			st::normalFont->elided(text, kWidth - 40));
		y += 30;
	}

	auto extras = QStringList();
	if (Enabled(u"profile_show_music")) {
		extras.push_back(tr::lng_oxd_profile_preview_music(tr::now));
	}
	if (Enabled(u"profile_show_balance")) {
		extras.push_back(tr::lng_oxd_profile_preview_balance(tr::now));
	}
	if (!extras.isEmpty()) {
		p.setPen(Qt::NoPen);
		p.setBrush(st::boxBg);
		p.drawRoundedRect(QRect(16, kHeight - 44, kWidth - 32, 32), 9, 9);
		p.setPen(st::windowFg);
		p.setFont(st::normalFont);
		const auto text = extras.join(u"  ·  "_q);
		p.drawText(QRect(28, kHeight - 41, kWidth - 56, 26),
			Qt::AlignVCenter, st::normalFont->elided(text, kWidth - 56));
	}
	return result;
}

} // namespace Settings
