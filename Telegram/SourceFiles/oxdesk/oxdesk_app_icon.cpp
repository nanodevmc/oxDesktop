#include "oxdesk/oxdesk_app_icon.h"

#include "oxdesk/oxdesk_config.h"
#include "lang/lang_keys.h"
#include "core/application.h"
#include "main/main_domain.h"
#include "tray.h"
#include "ui/painter.h"
#include "window/main_window.h"
#ifdef Q_OS_LINUX
#include "platform/platform_specific.h"
#endif

#include <QtCore/QBuffer>
#include <QtCore/QDateTime>
#include <QtCore/QDir>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QSettings>
#include <QtCore/QSaveFile>
#include <QtCore/QStandardPaths>
#include <QtCore/QTime>
#include <QtCore/QTimer>
#include <QtGui/QPainterPath>

#include <algorithm>

#ifdef Q_OS_WIN
#include <shlobj.h>
#include <shobjidl.h>
#endif

namespace Extera::AppIcon {
namespace {

[[nodiscard]] QColor Lighter(QColor color, float64 amount) {
	return QColor(
		color.red() + int((255 - color.red()) * amount),
		color.green() + int((255 - color.green()) * amount),
		color.blue() + int((255 - color.blue()) * amount));
}

[[nodiscard]] QColor AccentColor() {
#ifdef Q_OS_WIN
	const auto settings = QSettings(
		u"HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\DWM"_q,
		QSettings::NativeFormat);
	const auto value = settings.value(u"AccentColor"_q);
	if (value.isValid()) {
		const auto abgr = value.toUInt();
		return QColor(int(abgr & 0xFF), int((abgr >> 8) & 0xFF), int((abgr >> 16) & 0xFF));
	}
#endif
	return QColor(218, 48, 24);
}

[[nodiscard]] const QImage &Glyph(const QString &customPath = QString()) {
	if (customPath.isEmpty() || customPath == u":/gui/art/app_icon_glyph.png"_q) {
		static const auto result = QImage(u":/gui/art/app_icon_glyph.png"_q)
			.convertToFormat(QImage::Format_ARGB32_Premultiplied);
		return result;
	}
	static auto cache = base::flat_map<QString, QImage>();
	auto it = cache.find(customPath);
	if (it == cache.end()) {
		it = cache.emplace(
			customPath,
			QImage(customPath).convertToFormat(QImage::Format_ARGB32_Premultiplied)
		).first;
	}
	return it->second;
}

[[nodiscard]] QString BaseVariantId() {
	return Extera::String(u"app_icon"_q);
}

[[nodiscard]] QString ScheduledVariantIdAt(const QDateTime &now) {
<<<<<<< HEAD
	const auto fallback = BaseVariantId();
=======
	auto fallback = BaseVariantId();
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
	if (!Extera::Bool(u"app_icon_schedule_enabled"_q)) {
		return fallback;
	}
	const auto dates = QJsonDocument::fromJson(
		Extera::String(u"app_icon_schedule_dates"_q).toUtf8()).array();
	for (const auto &value : dates) {
		const auto date = value.toObject();
		if (date.value(u"enabled"_q).toBool(true)
			&& date.value(u"month"_q).toInt() == now.date().month()
			&& date.value(u"day"_q).toInt() == now.date().day()) {
			const auto id = date.value(u"icon"_q).toString();
			if (!id.isEmpty()) {
				return id;
			}
		}
	}
	const auto periodTime = [](const QString &key, const char *fallback) {
		const auto result = QTime::fromString(Extera::String(key), u"HH:mm"_q);
		return result.isValid() ? result : QTime::fromString(
			QString::fromLatin1(fallback), u"HH:mm"_q);
	};
	const auto dawn = periodTime(u"app_icon_schedule_dawn_time"_q, "05:00");
	const auto day = periodTime(u"app_icon_schedule_day_time"_q, "08:00");
	const auto sunset = periodTime(u"app_icon_schedule_sunset_time"_q, "18:00");
	const auto night = periodTime(u"app_icon_schedule_night_time"_q, "21:00");
	const auto time = now.time();
	const auto period = (time < dawn || time >= night)
		? u"night"_q
		: (time < day)
		? u"dawn"_q
		: (time < sunset)
		? u"day"_q
		: u"sunset"_q;
	const auto id = Extera::String(u"app_icon_schedule_"_q + period);
	return id.isEmpty() ? fallback : id;
}

void EnsureScheduleTimer() {
	if (!qApp) {
		return;
	}
	static auto timer = [] {
		auto result = new QTimer(qApp);
		result->setInterval(30 * 1000);
		QObject::connect(result, &QTimer::timeout, [=] {
			if (!Extera::Bool(u"app_icon_schedule_enabled"_q)) {
				return;
			}
			const auto current = ScheduledVariantId();
			static auto last = current;
			if (last != current) {
				last = current;
				Apply();
			}
		});
		return result;
	}();
	if (!timer->isActive()) {
		timer->start();
	}
}

#ifdef Q_OS_WIN
[[nodiscard]] QString IconPath() {
	return QStandardPaths::writableLocation(
		QStandardPaths::AppDataLocation) + u"/oxDesktop.ico"_q;
}

[[nodiscard]] QByteArray IconFile(const QString &id, bool square) {
	const auto sizes = std::vector<int>{ 16, 24, 32, 48, 64, 128, 256 };
	auto images = std::vector<QByteArray>();
	for (const auto size : sizes) {
		auto bytes = QByteArray();
		auto buffer = QBuffer(&bytes);
		buffer.open(QIODevice::WriteOnly);
		Render(size, id, square).save(&buffer, "PNG");
		images.push_back(bytes);
	}
	auto result = QByteArray();
	const auto push16 = [&](int value) {
		result.append(char(value & 0xFF));
		result.append(char((value >> 8) & 0xFF));
	};
	const auto push32 = [&](int value) {
		push16(value & 0xFFFF);
		push16((value >> 16) & 0xFFFF);
	};
	push16(0);
	push16(1);
	push16(int(sizes.size()));
	auto offset = 6 + 16 * int(sizes.size());
	for (auto i = 0; i != int(sizes.size()); ++i) {
		const auto size = sizes[i];
		result.append(char(size >= 256 ? 0 : size));
		result.append(char(size >= 256 ? 0 : size));
		result.append(char(0));
		result.append(char(0));
		push16(1);
		push16(32);
		push32(int(images[i].size()));
		push32(offset);
		offset += int(images[i].size());
	}
	for (const auto &image : images) {
		result.append(image);
	}
	return result;
}

void SetShortcutIcon(const QString &link, const QString &icon) {
	if (!QFile::exists(link)) {
		return;
	}
	const auto hr = CoInitialize(nullptr);
	auto shellLink = (IShellLinkW*)nullptr;
	if (SUCCEEDED(CoCreateInstance(
			CLSID_ShellLink,
			nullptr,
			CLSCTX_INPROC_SERVER,
			IID_PPV_ARGS(&shellLink)))) {
		auto file = (IPersistFile*)nullptr;
		if (SUCCEEDED(shellLink->QueryInterface(IID_PPV_ARGS(&file)))) {
			const auto path = QDir::toNativeSeparators(link).toStdWString();
			if (SUCCEEDED(file->Load(path.c_str(), STGM_READWRITE))) {
				const auto location = QDir::toNativeSeparators(icon)
					.toStdWString();
				shellLink->SetIconLocation(location.c_str(), 0);
				file->Save(nullptr, TRUE);
			}
			file->Release();
		}
		shellLink->Release();
	}
	if (SUCCEEDED(hr)) {
		CoUninitialize();
	}
}
void UpdatePinned(const QString &icon) {
	const auto folder = QDir::fromNativeSeparators(qEnvironmentVariable("APPDATA"))
		+ u"/Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar"_q;
	const auto exe = QDir::toNativeSeparators(
		QCoreApplication::applicationFilePath()).toLower();
	const auto files = QDir(folder).entryInfoList(
		{ u"*.lnk"_q },
		QDir::Files);
	for (const auto &info : files) {
		auto shellLink = (IShellLinkW*)nullptr;
		if (FAILED(CoCreateInstance(
				CLSID_ShellLink,
				nullptr,
				CLSCTX_INPROC_SERVER,
				IID_PPV_ARGS(&shellLink)))) {
			continue;
		}
		auto file = (IPersistFile*)nullptr;
		auto matches = false;
		if (SUCCEEDED(shellLink->QueryInterface(IID_PPV_ARGS(&file)))) {
			const auto path = QDir::toNativeSeparators(
				info.absoluteFilePath()).toStdWString();
			if (SUCCEEDED(file->Load(path.c_str(), STGM_READ))) {
				WCHAR target[MAX_PATH] = { 0 };
				if (SUCCEEDED(shellLink->GetPath(target, MAX_PATH, nullptr, 0))) {
					matches = (QString::fromWCharArray(target).toLower() == exe);
				}
			}
			file->Release();
		}
		shellLink->Release();
		if (matches) {
			SetShortcutIcon(info.absoluteFilePath(), icon);
		}
	}
}
#endif

} // namespace

std::vector<Variant> Variants() {
	const auto accent = AccentColor();
	// The window icon is built for the crash notice too, before the
	// application and its language pack exist; tr::now needs both.
	const auto launched = Core::IsAppLaunched();
	const auto name = [&](auto phrase, const char *fallback) {
		return launched ? phrase(tr::now) : QString::fromUtf8(fallback);
	};
	return {
		{
			QString(),
			u"Aero Delta"_q,
			QColor(218, 48, 24),
			QColor(255, 108, 42),
			Qt::white,
			QString(),
		},
		{
			u"ox_monogram"_q,
			u"OX Monogram"_q,
			QColor(218, 48, 24),
			QColor(255, 108, 42),
			Qt::white,
			u":/gui/art/app_icon_glyph_ox_monogram.png"_q,
		},
		{
			u"cyber_ox"_q,
			u"Cyber-Ox"_q,
			QColor(218, 48, 24),
			QColor(255, 108, 42),
			Qt::white,
			u":/gui/art/app_icon_glyph_cyber_ox.png"_q,
		},
		{
			u"telegram"_q,
			name(tr::lng_oxd_app_icon_telegram, "Telegram"),
			QColor(34, 135, 203),
			QColor(85, 190, 240),
			Qt::white,
			QString(),
		},
		{
			u"accent"_q,
			name(tr::lng_oxd_app_icon_accent, "Accent"),
			accent,
			Lighter(accent, 0.35),
			Qt::white,
			QString(),
		},
		{
			u"dark"_q,
			name(tr::lng_oxd_app_icon_dark, "Dark"),
			QColor(28, 28, 32),
			QColor(58, 58, 66),
			QColor(255, 108, 42),
			QString(),
		},
		{
			u"light"_q,
			name(tr::lng_oxd_app_icon_light, "Light"),
			QColor(240, 240, 244),
			QColor(255, 255, 255),
			QColor(218, 48, 24),
			QString(),
		},
		{ u"ocean"_q, name(tr::lng_oxd_app_icon_ocean, "Ocean"),
			QColor(0, 94, 168), QColor(0, 185, 210), Qt::white, {} },
		{ u"forest"_q, name(tr::lng_oxd_app_icon_forest, "Forest"),
			QColor(14, 108, 78), QColor(74, 186, 95), Qt::white, {} },
		{ u"violet"_q, name(tr::lng_oxd_app_icon_violet, "Violet"),
			QColor(76, 52, 164), QColor(160, 92, 238), Qt::white, {} },
		{ u"sunset"_q, name(tr::lng_oxd_app_icon_sunset, "Sunset"),
			QColor(187, 45, 99), QColor(255, 151, 59), Qt::white, {} },
		{ u"rose"_q, name(tr::lng_oxd_app_icon_rose, "Rose"),
			QColor(169, 42, 110), QColor(245, 110, 169), Qt::white,
			u":/gui/art/app_icon_glyph_ox_monogram.png"_q },
		{ u"custom"_q, name(tr::lng_oxd_app_icon_custom, "Custom color"),
			QColor(121, 85, 200), QColor(167, 144, 219), Qt::white, {} },
		{ u"oxdesktop_birthday"_q,
			name(tr::lng_oxd_app_icon_birthday, "oxDesktop Birthday"),
			QColor(90, 62, 166), QColor(225, 96, 167), Qt::white,
			u":/gui/art/app_icon_glyph_ox_monogram.png"_q },
	};
}

bool UsesCustomIcon() {
	return Extera::Bool(u"app_icon_schedule_enabled"_q)
		|| !Extera::String(u"app_icon"_q).isEmpty()
		|| Extera::Bool(u"app_icon_square"_q);
}

QString ScheduledVariantId() {
	return ScheduledVariantIdAt(QDateTime::currentDateTime());
}

QImage Render(
		int size,
		const QString &id,
		bool square,
		const QColor &custom,
		int radius) {
	const auto variants = Variants();
	const auto i = ranges::find(variants, id, &Variant::id);
	auto variant = (i != end(variants)) ? *i : variants.front();
	if (id == u"custom"_q) {
		const auto color = custom.isValid()
			? custom
			: QColor(Extera::String(u"app_icon_color"_q));
		if (color.isValid()) {
			variant.from = color;
			variant.to = Lighter(color, 0.35);
		}
	}
	if (radius < 0) {
		radius = Extera::Int(u"app_icon_radius"_q);
	}

	if (size <= 0) {
		return {};
	}
	auto result = QImage(
		QSize(size, size),
		QImage::Format_ARGB32_Premultiplied);
	if (result.isNull()) {
		return {};
	}
	result.fill(Qt::transparent);

	auto glyph = Glyph(variant.glyph).scaled(
		size,
		size,
		Qt::IgnoreAspectRatio,
		Qt::SmoothTransformation);
	if (!glyph.isNull()) {
		auto p = QPainter(&glyph);
		p.setCompositionMode(QPainter::CompositionMode_SourceIn);
		p.fillRect(glyph.rect(), variant.fg);
	}

	auto p = QPainter(&result);
	auto hq = PainterHighQualityEnabler(p);
	auto gradient = QLinearGradient(0, size, size, 0);
	gradient.setColorAt(0., variant.from);
	gradient.setColorAt(1., variant.to);
	p.setPen(Qt::NoPen);
	p.setBrush(gradient);
	const auto rect = QRectF(0, 0, size, size);
	if (square) {
		const auto rounding = size * std::clamp(radius, 0, 50) / 100.;
		p.drawRoundedRect(rect, rounding, rounding);
	} else {
		p.drawEllipse(rect);
	}
	p.drawImage(0, 0, glyph);
	if (id == u"oxdesktop_birthday"_q) {
		const auto spark = [&](qreal x, qreal y, qreal radius) {
			auto path = QPainterPath();
			path.moveTo(x, y - radius);
			path.lineTo(x + radius * 0.22, y - radius * 0.22);
			path.lineTo(x + radius, y);
			path.lineTo(x + radius * 0.22, y + radius * 0.22);
			path.lineTo(x, y + radius);
			path.lineTo(x - radius * 0.22, y + radius * 0.22);
			path.lineTo(x - radius, y);
			path.lineTo(x - radius * 0.22, y - radius * 0.22);
			path.closeSubpath();
			return path;
		};
		p.setPen(Qt::NoPen);
		p.setBrush(QColor(255, 224, 122));
		p.drawPath(spark(size * 0.2, size * 0.22, size * 0.055));
		p.drawPath(spark(size * 0.8, size * 0.27, size * 0.04));
		p.setBrush(QColor(255, 255, 255, 220));
		p.drawEllipse(QPointF(size * 0.76, size * 0.75), size * 0.025, size * 0.025);
	}
	return result;
}

QImage Current(int size) {
	EnsureScheduleTimer();
	const auto id = ScheduledVariantId();
	return Render(
		size,
		id,
		Extera::Bool(u"app_icon_square"_q));
}

void ApplyToShortcuts() {
#ifdef Q_OS_WIN
	const auto id = ScheduledVariantId();
	const auto square = Extera::Bool(u"app_icon_square"_q);
	auto icon = QCoreApplication::applicationFilePath();
	if (!id.isEmpty() || square) {
		const auto path = IconPath();
		QDir().mkpath(QFileInfo(path).absolutePath());
		auto file = QSaveFile(path);
		const auto bytes = IconFile(id, square);
		if (!bytes.isEmpty() && file.open(QIODevice::WriteOnly)
			&& file.write(bytes) == bytes.size() && file.commit()) {
			icon = path;
		}
	}
	for (const auto location : {
			QStandardPaths::ApplicationsLocation,
			QStandardPaths::DesktopLocation }) {
		for (const auto &folder : QStandardPaths::standardLocations(
				location)) {
			SetShortcutIcon(folder + u"/oxDesktop.lnk"_q, icon);
			SetShortcutIcon(folder + u"/oxDesktop/oxDesktop.lnk"_q, icon);
		}
	}
	UpdatePinned(icon);
	SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, nullptr, nullptr);
#elif defined(Q_OS_LINUX)
	const auto iconPath = QStandardPaths::writableLocation(
		QStandardPaths::GenericDataLocation)
		+ u"/icons/hicolor/256x256/apps/"_q
		+ Platform::ApplicationIconName()
		+ u".png"_q;
	QDir().mkpath(QFileInfo(iconPath).absolutePath());
	Current(256).save(iconPath, "PNG");
#endif
}

void Apply() {
	EnsureScheduleTimer();
	ApplyToShortcuts();
	Window::RefreshLogo();
	Window::OverrideApplicationIcon(Window::Logo());
	Core::App().refreshApplicationIcon();
	Core::App().tray().updateIconCounters();
	Core::App().domain().notifyUnreadBadgeChanged();
}

} // namespace Extera::AppIcon
