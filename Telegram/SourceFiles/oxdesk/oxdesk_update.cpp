#include "oxdesk/oxdesk_update.h"
#include "oxdesk/oxdesk_update_version.h"

#include "oxdesk/oxdesk_changelog.h"
#include "extera/extera_plugins.h"
#include "version_generated.h"
#include "core/application.h"
#include "storage/localstorage.h"
#include "oxdesk/oxdesk_config.h"
#include <QtCore/QCoreApplication>
#include <QtCore/QCryptographicHash>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QSaveFile>
#include <QtCore/QJsonArray>
#include <QtCore/QProcess>

#include "base/timer.h"
#include "core/version.h"
#include "ui/basic_click_handlers.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QDateTime>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkProxy>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>

#include "ui/boxes/confirm_box.h"
#include "window/window_controller.h"
#include "ui/layers/generic_box.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/buttons.h"
#include "ui/painter.h"
#include "ui/wrap/vertical_layout.h"
#include "styles/style_boxes.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"
#include "window/window_session_controller.h"
#include "lang/lang_keys.h"

#ifdef Q_OS_WIN
#include "platform/win/launcher_win.h"
#pragma comment(lib, "dnsapi.lib")
#endif

namespace Extera::Update {
namespace {

constexpr auto kExteraBuild = 0;
constexpr auto kCheckInterval = crl::time(6) * 60 * 60 * 1000;
constexpr auto kFirstCheckDelay = 10 * crl::time(1000);

struct State {
	QNetworkAccessManager *manager = nullptr;
	rpl::variable<bool> available = false;
	QString version;
	QString changelog;
	QString url;
	QString assetUrl;
	QString assetName;
	QString assetDigest;
	QString downloaded;
	QByteArray downloadedHash;
	bool downloading = false;
	bool installAfterDownload = false;
	std::unique_ptr<base::Timer> timer;
};

State &Instance() {
	static auto result = [] {
		auto s = State();
		if (qApp) {
			QObject::connect(qApp, &QCoreApplication::aboutToQuit, [] {
				auto &st = Instance();
				st.timer.reset();
				st.manager = nullptr;
			});
		}
		return s;
	}();
	return result;
}

[[nodiscard]] std::vector<int> Current() {
	return ParseVersion(QString::fromLatin1(AppVersionStr));
}

[[nodiscard]] bool Installed() {
	const auto dir = QCoreApplication::applicationDirPath();
	return QFile::exists(dir + u"/uninstall.exe"_q)
		|| QFile::exists(dir + u"/unins000.exe"_q);
}

void RunInstaller(const QString &path) {
	const auto started = QProcess::startDetached(path, {
		u"/SILENT"_q,
		u"/DIR="_q + QCoreApplication::applicationDirPath(),
		u"/WAITPID="_q + QString::number(QCoreApplication::applicationPid()),
		u"/SUPPRESSMSGBOXES"_q,
		u"/NORESTART"_q,
		u"/CLOSEAPPLICATIONS"_q,
		u"/RESTARTAPPLICATIONS"_q,
	});
	if (started) {
		Core::Quit();
	}
}

void Download(bool confirmed) {
	auto &state = Instance();
	if (!Installed() || state.assetUrl.isEmpty() || state.assetName.isEmpty()) {
		return;
	}
	if (!state.downloaded.isEmpty() && QFile::exists(state.downloaded)) {
		if (!confirmed && Extera::Int(u"auto_update"_q) != 0) {
			return;
		}
		auto cached = QFile(state.downloaded);
		auto hash = QCryptographicHash(QCryptographicHash::Sha256);
		if (cached.open(QIODevice::ReadOnly)
			&& hash.addData(&cached)
			&& hash.result() == state.downloadedHash) {
			RunInstaller(state.downloaded);
			return;
		}
		state.downloaded.clear();
	}
	if (state.downloading) {
		state.installAfterDownload |= confirmed;
		return;
	}
	state.installAfterDownload = confirmed;
	state.downloading = true;
	const auto assetUrl = state.assetUrl;
	const auto assetDigest = state.assetDigest;
	if (!state.manager) {
		state.manager = new QNetworkAccessManager(qApp);
		state.manager->setProxy(QNetworkProxy(QNetworkProxy::NoProxy));
	}
	auto request = QNetworkRequest(QUrl(state.assetUrl));
	request.setTransferTimeout(120000);
	request.setRawHeader("User-Agent", "oxDesktop/" APP_VERSION);
	request.setAttribute(
		QNetworkRequest::RedirectPolicyAttribute,
		QNetworkRequest::NoLessSafeRedirectPolicy);
	const auto reply = state.manager->get(request);
	QObject::connect(reply, &QNetworkReply::finished, [=] {
		reply->deleteLater();
		auto &state = Instance();
		state.downloading = false;
		const auto confirmed = state.installAfterDownload;
		state.installAfterDownload = false;
		if (state.assetUrl != assetUrl || state.assetDigest != assetDigest) {
			if (state.available.current() && (confirmed || Extera::Int(u"auto_update"_q) <= 1)) {
				Download(confirmed);
			}
			return;
		}
		if (reply->error() != QNetworkReply::NoError) {
			return;
		}
		const auto bytes = reply->readAll();
		const auto hash = QCryptographicHash::hash(bytes, QCryptographicHash::Sha256);
		// Fail closed: an installer without a published SHA-256 digest is
		// never run, otherwise a missing digest silently disabled the check.
		if (bytes.size() < 1024
				|| assetDigest.isEmpty()
				|| assetDigest != u"sha256:"_q + QString::fromLatin1(hash.toHex())) {
			return;
		}
		const auto folder = QDir::tempPath() + u"/oxDesktop/update"_q;
		QDir().mkpath(folder);
		const auto path = folder + '/' + state.assetName;
		auto file = QSaveFile(path);
		if (!file.open(QIODevice::WriteOnly)
			|| file.write(bytes) != bytes.size()
			|| !file.commit()) {
			return;
		}
		state.downloaded = path;
		state.downloadedHash = hash;
		if (confirmed || Extera::Int(u"auto_update"_q) == 0) {
			RunInstaller(path);
		} else if (Extera::Int(u"auto_update"_q) == 3) {
			Install();
		}
	});
}

[[nodiscard]] QString LocalProxyPath() {
	return QCoreApplication::applicationDirPath()
		+ u"/oxWsProxy"_q
#if defined Q_OS_WIN
		+ u".exe"_q
#endif
		;
}

void CleanupProxyBackups() {
	const auto dir = QCoreApplication::applicationDirPath();
	QFile::remove(dir + u"/oxWsProxy.exe.bak"_q);
	QFile::remove(dir + u"/oxWsProxy.bak"_q);
}

void UpdateProxyEngine(
		const QUrl &proxyUrl,
		const QString &proxyDigest) {
	if (proxyUrl.isEmpty() || proxyDigest.isEmpty()) {
		return;
	}
	auto &state = Instance();
	if (!state.manager) {
		state.manager = new QNetworkAccessManager(qApp);
		state.manager->setProxy(QNetworkProxy(QNetworkProxy::NoProxy));
	}
	const auto localPath = LocalProxyPath();
	auto localHash = QByteArray();
	auto localFile = QFile(localPath);
	if (localFile.open(QIODevice::ReadOnly)) {
		localHash = QCryptographicHash::hash(localFile.readAll(), QCryptographicHash::Sha256).toHex();
		localFile.close();
	}

	if (QString::fromLatin1(localHash) == proxyDigest.mid(7)) {
		return;
	}
	auto request = QNetworkRequest(proxyUrl);
	request.setTransferTimeout(120000);
	request.setRawHeader("User-Agent", "oxDesktop/" APP_VERSION);
	request.setAttribute(
		QNetworkRequest::RedirectPolicyAttribute,
		QNetworkRequest::NoLessSafeRedirectPolicy);
	const auto reply = state.manager->get(request);
	QObject::connect(reply, &QNetworkReply::finished, [=] {
		reply->deleteLater();
		if (reply->error() != QNetworkReply::NoError) {
			return;
		}
		const auto bytes = reply->readAll();
		if (bytes.size() < 1024) {
			return;
		}
		const auto remoteHash = QCryptographicHash::hash(bytes, QCryptographicHash::Sha256).toHex();
		if (proxyDigest != u"sha256:"_q + QString::fromLatin1(remoteHash)) {
			return;
		}
		if (!localHash.isEmpty() && localHash == remoteHash) {
			return;
		}
		const auto newPath = localPath + u".new"_q;
		auto newFile = QSaveFile(newPath);
		if (!newFile.open(QIODevice::WriteOnly) || newFile.write(bytes) != bytes.size()
			|| !newFile.commit()) {
			return;
		}
#if !defined Q_OS_WIN
		if (!QFile::setPermissions(newPath, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner | QFile::ReadGroup | QFile::ExeGroup | QFile::ReadOther | QFile::ExeOther)) {
			QFile::remove(newPath);
			return;
		}
#endif
		const auto bakPath = localPath + u".bak"_q;
		QFile::remove(bakPath);
		const auto hadOriginal = QFile::exists(localPath);
		if (hadOriginal && !QFile::rename(localPath, bakPath)) {
			QFile::remove(newPath);
			return;
		}
		if (QFile::rename(newPath, localPath)) {
			QFile::remove(bakPath);
		} else {
			if (hadOriginal) {
				QFile::rename(bakPath, localPath);
			}
			QFile::remove(newPath);
		}
	});
}

void Check(const Fn<void(CheckResult)>& done = nullptr) {
	CleanupProxyBackups();
	auto &state = Instance();
	if (!state.manager) {
		state.manager = new QNetworkAccessManager(qApp);
		state.manager->setProxy(QNetworkProxy(QNetworkProxy::NoProxy));
	}
	auto request = QNetworkRequest(QUrl(
		u"https://api.github.com/repos/nanodevmc/oxDesktop/releases/latest"_q));
	request.setRawHeader("Accept", "application/vnd.github+json");
	request.setRawHeader("User-Agent", "oxDesktop/" APP_VERSION);
	request.setTransferTimeout(12000);
	const auto reply = state.manager->get(request);
	QObject::connect(reply, &QNetworkReply::finished, [=] {
		reply->deleteLater();
		if (reply->error() != QNetworkReply::NoError) {
			if (done) {
				done(CheckResult::Failed);
			}
			return;
		}
		const auto object = QJsonDocument::fromJson(
			reply->readAll()).object();
		const auto tag = object.value(u"tag_name"_q).toString();
		if (tag.isEmpty() || object.value(u"draft"_q).toBool()) {
			if (done) {
				done(CheckResult::Failed);
			}
			return;
		}
		auto &state = Instance();
		state.version = tag;
		state.changelog = object.value(u"body"_q).toString();
		state.url = object.value(u"html_url"_q).toString();
		const auto oldUrl = state.assetUrl;
		const auto oldDigest = state.assetDigest;
		state.assetDigest = QString();
		state.assetUrl = QString();
		state.assetName = QString();
		auto proxyAssetUrl = QString();
		auto proxyAssetDigest = QString();

		for (const auto &asset : object.value(u"assets"_q).toArray()) {
			const auto info = asset.toObject();
			const auto name = info.value(u"name"_q).toString();
#if defined Q_OS_WIN
			if (name.contains('/') || name.contains('\\') || name.contains(':')) {
				continue;
			}
			if (name.contains(u"setup"_q, Qt::CaseInsensitive)
				&& name.endsWith(u".exe"_q)) {
				state.assetName = name;
				state.assetDigest = info.value(u"digest"_q).toString();
				state.assetUrl = info.value(
					u"browser_download_url"_q).toString();
			} else if (name.startsWith(u"oxWsProxy"_q, Qt::CaseInsensitive) && name.endsWith(u".exe"_q)) {
				proxyAssetDigest = info.value(u"digest"_q).toString();
				proxyAssetUrl = info.value(
					u"browser_download_url"_q).toString();
			}
#elif defined Q_OS_LINUX
			if (name.contains(u"linux"_q, Qt::CaseInsensitive)
				&& (name.endsWith(u".tar.gz"_q) || name.endsWith(u".tar.xz"_q))) {
				state.assetName = name;
				state.assetDigest = info.value(u"digest"_q).toString();
				state.assetUrl = info.value(
					u"browser_download_url"_q).toString();
			} else if (name.startsWith(u"oxWsProxy"_q, Qt::CaseInsensitive) && !name.contains(u"windows"_q)) {
				proxyAssetDigest = info.value(u"digest"_q).toString();
				proxyAssetUrl = info.value(
					u"browser_download_url"_q).toString();
			}
#elif defined Q_OS_MAC
			if (name.contains(u"mac"_q, Qt::CaseInsensitive)
				&& name.endsWith(u".dmg"_q)) {
				state.assetName = name;
				state.assetDigest = info.value(u"digest"_q).toString();
				state.assetUrl = info.value(
					u"browser_download_url"_q).toString();
			}
#endif
		}
		if (state.assetUrl != oldUrl || state.assetDigest != oldDigest) {
			state.downloaded.clear();
			state.installAfterDownload = false;
		}
		const auto remoteVer = ParseVersion(tag);
		const auto currentVer = Current();
		const auto appVer = ParseVersion(QString::fromLatin1(APP_VERSION));
		if (!proxyAssetUrl.isEmpty()
			&& ((remoteVer > currentVer && remoteVer > appVer)
				|| !QFile::exists(LocalProxyPath()))) {
			UpdateProxyEngine(QUrl(proxyAssetUrl), proxyAssetDigest);
		}
		state.available = (remoteVer > currentVer);
		if (state.available.current()) {
			const auto mode = Extera::Int(u"auto_update"_q);
			if (mode == 0 || mode == 1) {
				Download(false);
			} else if (mode == 3) {
				Install();
			}
		}
		if (done) {
			if (remoteVer > currentVer) {
				done(CheckResult::Available);
			} else if (currentVer > remoteVer) {
				done(CheckResult::Beta);
			} else {
				done(CheckResult::Latest);
			}
		}
	});
}

} // namespace

void Start() {
	CleanupProxyBackups();
	auto &state = Instance();
	if (state.timer) {
		return;
	}
	state.timer = std::make_unique<base::Timer>([] {
		Check();
		Instance().timer->callOnce(kCheckInterval);
	});
	state.timer->callOnce(kFirstCheckDelay);
}

void CheckNow(const Fn<void(CheckResult)>& done) {
	Check(done);
}

int Build() {
	const auto cur = Current();
	return (cur.size() > 3) ? cur[3] : kExteraBuild;
}

QString VersionText() {
	return u"v%1"_q.arg(AppVersionStr);
}

rpl::producer<bool> AvailableValue() {
	return Instance().available.value();
}

QString AvailableVersion() {
	return Instance().version;
}

QString Changelog() {
	return Instance().changelog;
}

void ShowSdkUpdateBox(not_null<Window::SessionController*> controller) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setStyle(st::exteraInstallBox);
		box->setTitle(tr::lng_oxd_plugins_sdk_version());
		const auto content = box->verticalLayout();
		const auto label = content->add(
			object_ptr<Ui::FlatLabel>(content, QString(), st::boxLabel),
			st::exteraSdkUpdateLabelPadding);
		const auto button = content->add(
			object_ptr<Ui::RoundButton>(
				content, tr::lng_settings_check_now(), st::exteraInstallButton),
			st::exteraSdkUpdateButtonPadding);
		button->setFullRadius(true);
		button->setTextTransform(Ui::RoundButtonTextTransform::NoTransform);
		const auto read = [] {
			return Plugins::SdkStatus();
		};
		const auto refresh = [=] {
			const auto status = read();
			const auto state = status.value(u"state"_q).toString();
			const auto version = status.value(u"version"_q).toString();
			const auto current = status.value(u"current"_q).toString();
			auto text = tr::lng_settings_current_version(tr::now, lt_version, current);
			if (state == u"available"_q) {
				text += u"\n"_q + tr::lng_oxd_sdk_update_available(tr::now, lt_version, version);
			} else if (state == u"ready"_q) {
				text += u"\n"_q + tr::lng_oxd_sdk_update_ready(tr::now, lt_version, version);
			} else if (state == u"incompatible"_q) {
				text += u"\n"_q + tr::lng_oxd_sdk_update_incompatible(tr::now, lt_version, version);
			} else if (state == u"checking"_q) {
				text += u"\n"_q + tr::lng_settings_update_checking(tr::now);
			} else if (state == u"downloading"_q) {
				text += u"\n"_q + tr::lng_oxd_sdk_update_downloading(tr::now);
			} else if (state == u"error"_q) {
				text += u"\n"_q + tr::lng_settings_update_fail(tr::now);
			} else if (state == u"latest"_q) {
				text += u"\n"_q + tr::lng_settings_latest_installed(tr::now);
			}
			label->setText(text);
			button->setText(state == u"available"_q
				? tr::lng_oxd_auto_update_install()
				: state == u"ready"_q
				? tr::lng_settings_restart_now()
				: tr::lng_settings_check_now());
		};
		button->setClickedCallback([=] {
			const auto state = read().value(u"state"_q).toString();
			if (state == u"ready"_q) {
#ifdef Q_OS_WIN
				if (Core::App().preventsQuit(Core::QuitReason::Default)) {
					return;
				}
				if (!Platform::ScheduleRestart()) {
					label->setText(tr::lng_settings_update_fail(tr::now));
					return;
				}
				box->closeBox();
				Core::Quit();
#else
				box->closeBox();
				Core::Restart();
#endif
			} else if (state == u"available"_q) {
				Plugins::Call(u"sdk_update_install"_q);
			} else if (state != u"checking"_q && state != u"downloading"_q) {
				Plugins::Call(u"sdk_update_check"_q);
			}
		});
		refresh();
		Plugins::sdkChanges() | rpl::on_next(refresh, box->lifetime());
	}));
}

void ShowUpdateBox(not_null<Window::SessionController*> controller) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setStyle(st::exteraInstallBox);
		box->setWidth(st::exteraInstallWidth);
		box->setNoContentMargin(true);
		box->addTopButton(st::boxTitleClose, [=] { box->closeBox(); });

		const auto content = box->verticalLayout();

		// Header
		const auto header = content->add(
			object_ptr<Ui::RpWidget>(content),
			style::margins(24, 24, 24, 16));
		header->resize(st::exteraInstallWidth - 48, 56);
		header->paintRequest() | rpl::on_next([=] {
			auto p = QPainter(header);
			auto hq = PainterHighQualityEnabler(p);

			const auto iconRect = QRectF(0, 0, 56, 56);
			auto grad = QLinearGradient(iconRect.topLeft(), iconRect.bottomRight());
			grad.setColorAt(0.0, QColor(0xff, 0x5a, 0x5f));
			grad.setColorAt(1.0, QColor(0xff, 0x8a, 0x50));
			p.setPen(Qt::NoPen);
			p.setBrush(grad);
			p.drawEllipse(iconRect);

			static const auto logo = QImage(u":/gui/art/oxdesktop.png"_q);
			if (!logo.isNull()) {
				p.drawImage(QRect(11, 11, 34, 34), logo);
			}

			p.setPen(st::windowBoldFg);
			p.setFont(st::exteraInstallName.style.font);
			p.drawText(72, 28, u"oxDesktop"_q);

			p.setPen(st::windowSubTextFg);
			p.setFont(st::exteraInstallVersion.style.font);
			p.drawText(72, 48, VersionText());
		}, header->lifetime());

		// Card 1: Status Card (no subtitle per design specification)
		const auto statusCard = content->add(
			object_ptr<Ui::VerticalLayout>(content),
			style::margins(20, 0, 20, 12));
		statusCard->paintRequest() | rpl::on_next([=] {
			auto p = QPainter(statusCard);
			auto hq = PainterHighQualityEnabler(p);
			p.setPen(Qt::NoPen);
			p.setBrush(st::windowBgOver);
			p.drawRoundedRect(statusCard->rect(), 16., 16.);
		}, statusCard->lifetime());

		const auto currentStatusText = [=] {
			if (Instance().available.current()) {
				return tr::lng_settings_update_ready(tr::now)
					+ u" "_q + Instance().version;
			}
			if (Instance().version.isEmpty()) {
				return tr::lng_settings_current_version(
					tr::now, lt_version, VersionText());
			}
			const auto current = Current();
			const auto latest = ParseVersion(Instance().version);
			if (current > latest) {
				return tr::lng_oxd_update_latest_release(
					tr::now, lt_version, Instance().version);
			} else if (current == latest) {
				return tr::lng_settings_latest_installed(tr::now);
			}
			return tr::lng_settings_update_ready(tr::now) + u" "_q + Instance().version;
		};

		const auto statusLabel = statusCard->add(
			object_ptr<Ui::FlatLabel>(
				statusCard,
				currentStatusText(),
				st::exteraThreatTitle),
			style::margins(18, 16, 18, 16));

		// Card 2: Settings Sync Card
		const auto syncCard = content->add(
			object_ptr<Ui::VerticalLayout>(content),
			style::margins(20, 0, 20, 20));
		syncCard->paintRequest() | rpl::on_next([=] {
			auto p = QPainter(syncCard);
			auto hq = PainterHighQualityEnabler(p);
			p.setPen(Qt::NoPen);
			p.setBrush(st::windowBgOver);
			p.drawRoundedRect(syncCard->rect(), 16., 16.);
		}, syncCard->lifetime());

		syncCard->add(
			object_ptr<Ui::FlatLabel>(
				syncCard,
				tr::lng_oxd_settings_local_title(tr::now),
				st::exteraThreatTitle),
			style::margins(18, 16, 18, 4));

		const auto getSyncText = [] {
			const auto val = Extera::String(u"last_sync_time"_q);
			return tr::lng_oxd_settings_local_about(tr::now) + u"\n\n"_q
				+ tr::lng_oxd_settings_local_last(tr::now, lt_time,
					val.isEmpty() ? tr::lng_oxd_settings_local_never(tr::now) : val);
		};

		const auto syncTimeLabel = syncCard->add(
			object_ptr<Ui::FlatLabel>(
				syncCard,
				getSyncText(),
				st::exteraThreatAbout),
			style::margins(18, 0, 18, 10));

		const auto syncBtn = syncCard->add(
			object_ptr<Ui::LinkButton>(
				syncCard,
				tr::lng_oxd_settings_local_save(tr::now),
				st::boxLinkButton),
			style::margins(18, 0, 18, 16));
		syncBtn->setClickedCallback([=] {
			const auto now = QDateTime::currentDateTime().toString(u"dd.MM.yyyy hh:mm"_q);
			auto &config = Extera::Config::Instance();
			const auto previous = Extera::String(u"last_sync_time"_q);
			config.setString(u"last_sync_time"_q, now);
			if (config.saveNow()) {
				Local::writeSettings();
				syncTimeLabel->setText(getSyncText());
				syncBtn->setText(tr::lng_oxd_settings_local_saved(tr::now));
			} else {
				config.setString(u"last_sync_time"_q, previous);
				syncBtn->setText(tr::lng_oxd_settings_local_failed(tr::now));
			}
		});

		// Primary Pill Action Button
		const auto actionBtn = content->add(
			object_ptr<Ui::RoundButton>(
				content,
				Instance().available.current()
					? tr::lng_update_telegram()
					: tr::lng_settings_check_now(),
				st::exteraInstallButton),
			style::margins(20, 0, 20, 20));
		actionBtn->setFullRadius(true);
		actionBtn->setTextTransform(Ui::RoundButtonTextTransform::NoTransform);

		actionBtn->setClickedCallback([=] {
			if (Instance().available.current()) {
				box->closeBox();
				Install();
			} else {
				statusLabel->setText(tr::lng_settings_update_checking(tr::now));
				actionBtn->setText(tr::lng_settings_update_checking());
				CheckNow([=](CheckResult res) {
					if (res == CheckResult::Available) {
						statusLabel->setText(tr::lng_settings_update_ready(tr::now) + u" "_q + Instance().version);
						actionBtn->setText(tr::lng_update_telegram());
					} else if (res == CheckResult::Beta) {
						statusLabel->setText(tr::lng_oxd_update_latest_release(
							tr::now, lt_version, Instance().version));
						actionBtn->setText(tr::lng_settings_check_now());
					} else if (res == CheckResult::Latest) {
						statusLabel->setText(tr::lng_settings_latest_installed(tr::now));
						actionBtn->setText(tr::lng_settings_check_now());
					} else {
						statusLabel->setText(tr::lng_settings_update_fail(tr::now));
						actionBtn->setText(tr::lng_settings_check_now());
					}
				});
			}
		});

		box->widthValue() | rpl::on_next([=](int width) {
			actionBtn->setFullWidth(width - 40);
		}, box->lifetime());
	}));
}

void Install() {
	auto &state = Instance();
	if (Installed() && !state.assetUrl.isEmpty()) {
		if (Extera::Int(u"auto_update"_q) == 3) {
			const auto window = Core::App().activeWindow();
			if (!window || state.downloading) {
				return;
			}
			const auto downloaded = !state.downloaded.isEmpty()
				&& QFile::exists(state.downloaded);
			window->show(Ui::MakeConfirmBox({
				.text = downloaded
					? tr::lng_oxd_update_confirm_install()
					: tr::lng_oxd_update_confirm_download(),
				.confirmed = [=] { Download(downloaded); },
			}));
			return;
		}
		Download(true);
	} else {
		OpenRelease();
	}
}

void OpenRelease() {
	const auto &url = Instance().url;
	UrlClickHandler::Open(url.isEmpty()
		? u"https://github.com/nanodevmc/oxDesktop/releases/latest"_q
		: url);
}

} // namespace Extera::Update
