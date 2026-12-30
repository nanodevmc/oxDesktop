#include "oxdesk/oxdesk_companion.h"

#include "oxdesk/oxdesk_companion_model.h"
#include "oxdesk/oxdesk_companion_profile.h"
#include "oxdesk/oxdesk_badges.h"
#include "oxdesk/oxdesk_config.h"
#include "apiwrap.h"
#include "base/random.h"
#include "base/weak_ptr.h"
#include <crl/crl_async.h>
#include "data/data_session.h"
#include "data/data_peer.h"
#include "data/data_user.h"
#include "lang/lang_keys.h"
#include "main/main_session.h"
#include "settings.h"
#include "ui/basic_click_handlers.h"
#include "ui/boxes/single_choice_box.h"
#include "ui/color_contrast.h"
#include "ui/layers/generic_box.h"
#include "ui/rp_widget.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/checkbox.h"
#include "ui/widgets/color_editor.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/labels.h"
#include "window/window_session_controller.h"
#include "styles/style_boxes.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"

#include <QtCore/QCryptographicHash>
#include <QtCore/QDir>
#include <QtCore/QElapsedTimer>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonArray>
#include <QtCore/QSaveFile>
#include <QtCore/QJsonDocument>
#include <QtCore/QPointer>
#include <QtCore/QTimer>
#include <QtGui/QImage>
#include <QtGui/QKeyEvent>
#include <QtGui/QLinearGradient>
#include <QtGui/QMouseEvent>
#include <QtGui/QPainter>
#include <QtWidgets/QApplication>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <memory>
#include <map>
#include <optional>
#include <set>
#include <tuple>
#include <vector>

namespace Extera {
namespace {

constexpr auto kRefreshInterval = 5 * 60 * 1000;
constexpr auto kFrameInterval = 33;
constexpr auto kFrameCount = 90;
constexpr auto kFrameWidth = 240;
constexpr auto kFrameHeight = 174;

struct FrameCache {
	std::vector<QImage> images;

	void paint(QPainter &p, const QRectF &rect, qint64 elapsed) const {
		if (images.empty() || rect.isEmpty()) {
			return;
		}
		const auto index = std::min(
			int(images.size()) - 1,
			int((elapsed / kFrameInterval) % kFrameCount));
		auto size = QSizeF(kFrameWidth, kFrameHeight);
		size.scale(rect.size(), Qt::KeepAspectRatio);
		const auto target = QRectF(rect.center() - QPointF(
			size.width() / 2,
			size.height() / 2), size);
		p.save();
		p.setRenderHint(QPainter::SmoothPixmapTransform);
		p.drawImage(target, images[index]);
		p.restore();
	}
};

void ClearFrames(std::shared_ptr<FrameCache> &frames) {
	frames.reset();
}

std::shared_ptr<FrameCache> PrepareFrames(
		CompanionAppearance appearance,
		float rotation = 0) {
	using Key = std::tuple<int, int, int, int, bool, float>;
	static auto cache = std::map<Key, std::weak_ptr<FrameCache>>();
	for (auto i = cache.begin(); i != cache.end();) {
		if (i->second.expired()) {
			i = cache.erase(i);
		} else {
			++i;
		}
	}
	const auto moving = appearance.motion && !anim::Disabled();
	const auto key = Key{
		appearance.model,
		appearance.outfit,
		appearance.palette,
		appearance.customColor,
		moving,
		rotation,
	};
	const auto existing = cache.find(key);
	if (existing != cache.end()) {
		if (auto frames = existing->second.lock()) {
			return frames;
		}
	}
	auto frames = std::make_shared<FrameCache>();
	auto first = QImage(kFrameWidth, kFrameHeight,
		QImage::Format_ARGB32_Premultiplied);
	if (first.isNull()) {
		return frames;
	}
	first.fill(Qt::transparent);
	{
		auto model = CompanionModel();
		model.setAppearance(appearance);
		auto p = QPainter(&first);
		model.paint(p, QRectF(first.rect()), { moving ? 0.f : -1.f, rotation, 0.f });
	}
	frames->images.reserve(moving ? kFrameCount : 1);
	frames->images.push_back(std::move(first));
	cache[key] = frames;
	if (!moving) {
		return frames;
	}
	const auto weak = std::weak_ptr<FrameCache>(frames);
	crl::async([=] {
		auto model = CompanionModel();
		model.setAppearance(appearance);
		auto batch = std::vector<QImage>();
		for (auto i = 1; i != kFrameCount; ++i) {
			if (weak.expired()) {
				return;
			}
			auto image = QImage(kFrameWidth, kFrameHeight,
				QImage::Format_ARGB32_Premultiplied);
			if (image.isNull()) {
				return;
			}
			image.fill(Qt::transparent);
			{
				auto p = QPainter(&image);
				model.paint(p, QRectF(image.rect()), { float(i) / 30.f, rotation, 0.f });
			}
			batch.push_back(std::move(image));
			if (batch.size() == 8 || i == kFrameCount - 1) {
				crl::on_main([weak, batch = std::move(batch)]() mutable {
					if (const auto frames = weak.lock()) {
						for (auto &image : batch) {
							frames->images.push_back(std::move(image));
						}
					}
				});
				batch.clear();
			}
		}
	});
	return frames;
}

std::vector<QString> ModelNames() {
	return {
		tr::lng_oxd_companion_fox(tr::now),
		tr::lng_oxd_companion_cat(tr::now),
		tr::lng_oxd_companion_rabbit(tr::now),
		tr::lng_oxd_companion_bear(tr::now),
		tr::lng_oxd_companion_panda(tr::now),
		tr::lng_oxd_companion_wolf(tr::now),
		tr::lng_oxd_companion_dog(tr::now),
		tr::lng_oxd_companion_raccoon(tr::now),
		tr::lng_oxd_companion_otter(tr::now),
		tr::lng_oxd_companion_owl(tr::now),
		tr::lng_oxd_companion_penguin(tr::now),
		tr::lng_oxd_companion_frog(tr::now),
		tr::lng_oxd_companion_dragon(tr::now),
		tr::lng_oxd_companion_axolotl(tr::now),
		tr::lng_oxd_companion_capybara(tr::now),
	};
}

std::vector<QString> OutfitNames() {
	return {
		tr::lng_oxd_companion_no_outfit(tr::now),
		tr::lng_oxd_companion_scarf(tr::now),
		tr::lng_oxd_companion_jacket(tr::now),
		tr::lng_oxd_companion_cape(tr::now),
		tr::lng_oxd_companion_crown(tr::now),
		tr::lng_oxd_companion_wizard(tr::now),
		tr::lng_oxd_companion_space(tr::now),
		tr::lng_oxd_companion_bow(tr::now),
	};
}

std::vector<QString> PaletteNames() {
	return {
		tr::lng_oxd_companion_blue(tr::now),
		tr::lng_oxd_companion_coral(tr::now),
		tr::lng_oxd_companion_mint(tr::now),
		tr::lng_oxd_companion_ocean(tr::now),
		tr::lng_oxd_companion_lavender(tr::now),
		tr::lng_oxd_companion_rose(tr::now),
		tr::lng_oxd_companion_forest(tr::now),
		tr::lng_oxd_companion_slate(tr::now),
		tr::lng_oxd_companion_gold(tr::now),
	};
}

std::vector<QString> SizeNames() {
	return {
		tr::lng_oxd_companion_small(tr::now),
		tr::lng_oxd_companion_medium(tr::now),
		tr::lng_oxd_companion_large(tr::now),
	};
}

uint64 PeerIdValue(PeerData *peer) {
	return uint64(peerToBareMTPInt(peer->id).v);
}

class CompanionCache final : public QObject {
public:
	explicit CompanionCache(QObject *parent)
	: QObject(parent)
	, _manager(this)
	, _timer(this)
	, _directory(cWorkingDir() + u"tdata/companion_cache"_q) {
		QDir().mkpath(_directory);
		const auto files = QDir(_directory).entryList(
			{ u"*.json"_q }, QDir::Files);
		for (const auto &name : files) {
			const auto id = FileId(name);
			if (!id) {
				continue;
			}
			auto file = QFile(QDir(_directory).filePath(name));
			if (file.open(QIODevice::ReadOnly) && file.size() <= kMaxProfileBytes) {
				const auto bytes = file.readAll();
				if (ValidCompanionFile(bytes, id)) {
					_files[id] = bytes;
				}
			}
		}
		_timer.setInterval(kRefreshInterval);
		QObject::connect(&_timer, &QTimer::timeout, this, [=] { refresh(); });
	}

	void watch(uint64 id) {
		++_watchers[id];
		if (!_timer.isActive()) {
			_timer.start();
			refresh();
		}
		const auto hash = _hashes.find(id);
		const auto file = _files.find(id);
		if (hash != end(_hashes)
			&& (file == end(_files) || GitBlobHash(file->second) != hash->second)) {
			download(id, hash->second);
		}
	}

	void unwatch(uint64 id) {
		const auto i = _watchers.find(id);
		if (i != end(_watchers) && !--i->second) {
			_watchers.erase(i);
		}
		if (_watchers.empty()) {
			_timer.stop();
		}
	}

	bool ready(uint64 id) const {
		return _files.contains(id) || _offline || _failed.contains(id)
			|| (_listed && !_present.contains(id));
	}

	CompanionAppearance appearance(uint64 id, BadgeKind kind) const {
		auto result = CompanionForBadge(kind);
		const auto i = _files.find(id);
		if (i != end(_files)) {
			if (!ReadAppearance(i->second, id, kind, result)) {
				return CompanionForBadge(kind);
			}
		}
		return result;
	}

	[[nodiscard]] rpl::producer<uint64> changes() const {
		return _changes.events();
	}

private:
	static uint64 FileId(const QString &name) {
		if (!name.endsWith(u".json"_q)) {
			return 0;
		}
		const auto text = name.left(name.size() - 5);
		auto ok = false;
		const auto id = text.toULongLong(&ok);
		return (ok && id && QString::number(id) == text) ? id : 0;
	}

	QNetworkReply *get(const QString &url) {
		auto request = QNetworkRequest(QUrl(url));
		request.setRawHeader("User-Agent", "oxDesktop");
		request.setRawHeader("Cache-Control", "no-cache");
		request.setTransferTimeout(10000);
		return _manager.get(request);
	}

	void refresh() {
		if (_listing) {
			return;
		}
		_listing = true;
		const auto reply = get(u"https://api.github.com/repos/nanodevmc/oxDesktop/contents/companions?ref=main"_q);
		QObject::connect(reply, &QNetworkReply::finished, this, [=] {
			_listing = false;
			reply->deleteLater();
			if (reply->error() != QNetworkReply::NoError
				|| reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() != 200) {
				_offline = true;
				_changes.fire_copy(uint64(0));
				return;
			}
			const auto doc = QJsonDocument::fromJson(reply->readAll());
			if (!doc.isArray()) {
				_offline = true;
				_changes.fire_copy(uint64(0));
				return;
			}
			const auto entries = doc.array();
			auto present = std::set<uint64>();
			auto hashes = std::map<uint64, QByteArray>();
			for (const auto &entry : entries) {
				const auto item = entry.toObject();
				const auto id = FileId(item.value(u"name"_q).toString());
				const auto hash = item.value(u"sha"_q).toString().toLatin1().toLower();
				if (!id || item.value(u"type"_q).toString() != u"file"_q
					|| hash.size() != 40 || QByteArray::fromHex(hash).toHex() != hash) {
					continue;
				}
				present.insert(id);
				hashes.emplace(id, hash);
				const auto i = _files.find(id);
				if (_watchers.contains(id)
					&& (i == end(_files) || GitBlobHash(i->second) != hash)) {
					download(id, hash);
				}
			}
			_offline = false;
			_listed = true;
			_present = std::move(present);
			_hashes = std::move(hashes);
			_failed.clear();
			if (entries.size() < 1000) {
				for (auto i = _files.begin(); i != _files.end();) {
					if (!_present.contains(i->first)) {
						const auto id = i->first;
						i = _files.erase(i);
						QFile::remove(path(id));
						_changes.fire_copy(id);
					} else {
						++i;
					}
				}
			}
			_changes.fire_copy(uint64(0));
		});
	}

	QString path(uint64 id) const {
		return QDir(_directory).filePath(QString::number(id) + u".json"_q);
	}

	void download(uint64 id, const QByteArray &hash) {
		if (!_pending.insert(id).second) {
			return;
		}
		const auto reply = get(u"https://raw.githubusercontent.com/nanodevmc/oxDesktop/main/companions/%1.json"_q.arg(id));
		QObject::connect(reply, &QNetworkReply::finished, this, [=] {
			_pending.erase(id);
			reply->deleteLater();
			const auto failed = [=] {
				_failed.insert(id);
				_changes.fire_copy(id);
			};
			if (reply->error() != QNetworkReply::NoError
				|| reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() != 200
				|| reply->bytesAvailable() > kMaxProfileBytes) {
				failed();
				return;
			}
			const auto bytes = reply->readAll();
			if (!ValidCompanionFile(bytes, id) || GitBlobHash(bytes) != hash) {
				failed();
				return;
			}
			auto file = QSaveFile(path(id));
			if (!file.open(QIODevice::WriteOnly)
				|| file.write(bytes) != bytes.size()
				|| !file.commit()) {
				failed();
				return;
			}
			_files[id] = bytes;
			_changes.fire_copy(id);
		});
	}

	QNetworkAccessManager _manager;
	QTimer _timer;
	QString _directory;
	std::map<uint64, QByteArray> _files;
	std::map<uint64, QByteArray> _hashes;
	std::map<uint64, int> _watchers;
	std::set<uint64> _pending;
	std::set<uint64> _present;
	std::set<uint64> _failed;
	rpl::event_stream<uint64> _changes;
	bool _listing = false;
	bool _listed = false;
	bool _offline = false;
};

CompanionCache &Cache() {
	static const auto result = new CompanionCache(qApp);
	return *result;
}

class CompanionFeed final : public QObject {
public:
	CompanionFeed(
		Ui::RpWidget *widget,
		PeerData *peer,
		std::function<void(CompanionAppearance)> changed)
	: QObject(widget)
	, _peer(peer)
	, _id(PeerIdValue(peer))
	, _cache(&Cache())
	, _changed(std::move(changed)) {
		_cache->watch(_id);
		refresh();
		_cache->changes() | rpl::on_next([=](uint64 id) {
			if (!id || id == _id) {
				refresh();
			}
		}, _lifetime);
	}

	~CompanionFeed() override {
		if (_cache) {
			_cache->unwatch(_id);
		}
	}

private:
	void refresh() {
		const auto kind = BadgeKindFor(_peer);
		const auto id = PeerIdValue(_peer);
		if (kind == BadgeKind::None || !IsOxDesktopBadge(_peer)
			|| !_cache || !_cache->ready(id)) {
			return;
		}
		const auto value = _cache->appearance(id, kind);
		if (_last && _last->model == value.model
			&& _last->outfit == value.outfit
			&& _last->palette == value.palette
			&& _last->customColor == value.customColor
			&& _last->motion == value.motion
			&& _last->size == value.size) {
			return;
		}
		_last = value;
		_changed(value);
	}

	std::optional<CompanionAppearance> _last;
	PeerData *_peer = nullptr;
	const uint64 _id;
	QPointer<CompanionCache> _cache;
	std::function<void(CompanionAppearance)> _changed;
	rpl::lifetime _lifetime;
};

struct TileSpec {
	int index;
	int size;
	float ratio;
};

QImage TileImage(CompanionModel &model, const TileSpec &tile) {
	const auto [index, size, ratio] = tile;
	const auto pixelSize = int(std::ceil(float(size) * ratio));
	auto image = QImage(
		QSize(pixelSize, pixelSize),
		QImage::Format_ARGB32_Premultiplied);
	if (image.isNull()) {
		return {};
	}
	image.setDevicePixelRatio(ratio);
	image.fill(Qt::transparent);
	model.setAppearance({ .model = index, .outfit = 0 });
	auto painter = QPainter(&image);
	model.paint(painter, QRectF(0, 0, size, size), { -1.f, 0.f, 0.f });
	painter.end();
	return image;
}

struct Preview {
	bool ready = false;
	CompanionAppearance appearance;
	CompanionModel model;
	std::shared_ptr<FrameCache> frames;
	Ui::FixedHeightWidget *widget = nullptr;
	QTimer *timer = nullptr;
	QElapsedTimer clock;
	qint64 poke = -2000;
	QPointF press;
	float rotation = 0;
	float initialRotation = 0;
	bool dragging = false;
};

void UpdatePreview(Preview *preview) {
	preview->model.setAppearance(preview->appearance);
	if (preview->ready && preview->widget && preview->widget->isVisible()) {
		preview->frames = PrepareFrames(preview->appearance, preview->rotation);
		preview->clock.restart();
	} else {
		ClearFrames(preview->frames);
	}
	if (preview->timer) {
		if (preview->ready && preview->appearance.motion && !anim::Disabled()
			&& preview->widget && preview->widget->isVisible()) {
			preview->timer->start(kFrameInterval);
		} else {
			preview->timer->stop();
		}
	}
	if (preview->widget) {
		preview->widget->update();
	}
}

void AddPreview(Ui::GenericBox *box, Preview *preview) {
	const auto widget = box->addRow(
		object_ptr<Ui::FixedHeightWidget>(box, st::companionPreviewHeight),
		st::companionPadding);
	preview->widget = widget;
	preview->clock.start();
	preview->timer = new QTimer(widget);
	preview->timer->setTimerType(Qt::CoarseTimer);
	QObject::connect(preview->timer, &QTimer::timeout, widget, [=] {
		widget->update();
	});
	anim::Disables() | rpl::skip(1) | rpl::on_next([=] {
		UpdatePreview(preview);
	}, widget->lifetime());
	widget->setFocusPolicy(Qt::StrongFocus);
	widget->setAccessibleName(tr::lng_oxd_companion_hint(tr::now));
	widget->setCursor(style::cur_pointer);
	widget->paintRequest() | rpl::on_next([=] {
		auto p = QPainter(widget);
		p.setRenderHint(QPainter::Antialiasing);
		const auto rect = QRectF(widget->rect());
		auto gradient = QLinearGradient(rect.topLeft(), rect.bottomRight());
		gradient.setColorAt(0, st::windowBgOver->c);
		gradient.setColorAt(1, st::boxBg->c);
		p.setPen(Qt::NoPen);
		p.setBrush(gradient);
		p.drawRoundedRect(rect, st::companionRadius, st::companionRadius);
		p.setBrush(QColor(0, 0, 0, 30));
		p.drawEllipse(QRectF(
			rect.center().x() - rect.width() * .23,
			rect.bottom() - rect.height() * .15,
			rect.width() * .46,
			rect.height() * .09));
		const auto elapsed = preview->clock.elapsed();
		const auto since = float(elapsed - preview->poke) / 1000.f;
		const auto reaction = (preview->appearance.motion && since >= 0 && since < 1.4f)
			? std::sin(since * 3.14159265f / 1.4f)
			: 0.f;
		const auto factor = .90 + .05 * preview->appearance.size;
		const auto bounds = rect.adjusted(
			rect.width() * (1 - factor) / 2,
			rect.height() * (1 - factor) / 2,
			-rect.width() * (1 - factor) / 2,
			-rect.height() * (1 - factor) / 2);
		if (preview->dragging) {
			preview->model.paint(p, bounds, { -1.f, preview->rotation, 0.f });
		} else if (preview->frames) {
			p.save();
			p.translate(bounds.center());
			p.rotate(reaction * -5);
			p.scale(1 + reaction * .04, 1 + reaction * .04);
			p.translate(-bounds.center());
			preview->frames->paint(p, bounds, elapsed);
			p.restore();
		}
	}, widget->lifetime());
	widget->events() | rpl::on_next([=](not_null<QEvent*> event) {
		switch (event->type()) {
		case QEvent::Show:
			if (!preview->frames) {
				UpdatePreview(preview);
			}
			if (preview->ready && preview->appearance.motion && !anim::Disabled()) {
				preview->timer->start(kFrameInterval);
			}
			break;
		case QEvent::Hide:
			ClearFrames(preview->frames);
			preview->timer->stop();
			break;
		case QEvent::MouseButtonPress: {
			const auto mouse = static_cast<QMouseEvent*>(event.get());
			if (mouse->button() == Qt::LeftButton) {
				preview->press = mouse->position();
				preview->initialRotation = preview->rotation;
				preview->dragging = true;
				preview->timer->stop();
			}
		} break;
		case QEvent::MouseMove:
			if (preview->dragging) {
				const auto mouse = static_cast<QMouseEvent*>(event.get());
				preview->rotation = preview->initialRotation
					+ float(mouse->position().x() - preview->press.x()) * 1.3f;
				widget->update();
			}
			break;
		case QEvent::MouseButtonRelease:
			if (preview->dragging) {
				const auto mouse = static_cast<QMouseEvent*>(event.get());
				if ((mouse->position() - preview->press).manhattanLength()
					< st::companionDragThreshold) {
					preview->poke = preview->clock.elapsed();
				}
				preview->dragging = false;
				UpdatePreview(preview);
				widget->update();
			}
			break;
		case QEvent::KeyPress: {
			const auto key = static_cast<QKeyEvent*>(event.get())->key();
			if (key == Qt::Key_Space || key == Qt::Key_Return) {
				preview->poke = preview->clock.elapsed();
				widget->update();
			}
		} break;
		default:
			break;
		}
	}, widget->lifetime());
	UpdatePreview(preview);
}

QString Payload(CompanionAppearance value) {
	const auto color = (value.customColor < 0)
		? u"x"_q
		: QString::number(value.customColor, 16).rightJustified(6, '0');
	return u"pet1_%1_%2_%3_%4_%5_%6"_q
		.arg(value.model)
		.arg(value.outfit)
		.arg(value.palette)
		.arg(color)
		.arg(value.motion ? 1 : 0)
		.arg(value.size);
}

struct TileImages {
	qreal ratio = 0;
	std::array<QImage, kCompanionModelCount> images;
};

struct Editor {
	Preview preview;
	Ui::FixedHeightWidget *grid = nullptr;
	std::shared_ptr<TileImages> tiles;
	std::vector<std::function<void()>> refreshChoices;
	bool dirty = false;
	bool sending = false;
};

void AddHint(Ui::GenericBox *box, const QString &text) {
	box->addRow(
		object_ptr<Ui::FlatLabel>(
			box,
			rpl::single(text),
			st::boxDividerLabel),
		st::companionPadding);
}

void AddEditorChoice(
		Ui::GenericBox *box,
		Window::SessionController *controller,
		Editor *editor,
		const QString &title,
		std::vector<QString> options,
		int CompanionAppearance::*field,
		int count) {
	options.resize(count);
	const auto weak = base::make_weak(controller);
	const auto parent = base::make_weak(box);
	const auto label = box->lifetime().make_state<rpl::variable<QString>>();
	const auto refresh = [=] {
		const auto index = editor->preview.appearance.*field;
		const auto custom = editor->preview.appearance.customColor;
		const auto value = (field == &CompanionAppearance::palette && custom >= 0)
			? (u"#"_q + QString::number(custom, 16).rightJustified(6, '0').toUpper())
			: ((index >= 0 && index < int(options.size())) ? options[index] : QString());
		*label = value.isEmpty() ? title : (title + u" · "_q + value);
	};
	refresh();
	editor->refreshChoices.push_back(refresh);
	const auto button = box->addRow(object_ptr<Ui::SettingsButton>(
		box,
		label->value(),
		st::defaultSettingsButton));
	button->setClickedCallback([=] {
		if (const auto controller = weak.get()) {
			controller->show(Box([=](not_null<Ui::GenericBox*> choice) {
				SingleChoiceBox(choice, {
					.title = rpl::single(title),
					.options = options,
					.initialSelection = editor->preview.appearance.*field,
					.callback = [=](int index) {
						if (!parent) {
							return;
						}
						editor->dirty = true;
						editor->preview.appearance.*field = index;
						if (field == &CompanionAppearance::palette) {
							editor->preview.appearance.customColor = -1;
						}
						UpdatePreview(&editor->preview);
						for (const auto &refresh : editor->refreshChoices) {
							refresh();
						}
						if (editor->grid) {
							editor->grid->update();
						}
					},
				});
			}));
		}
	});
}

void AddModelGrid(Ui::GenericBox *box, Editor *editor, int count) {
	constexpr auto columns = 3;
	auto names = ModelNames();
	const auto rows = (count + columns - 1) / columns;
	const auto grid = box->addRow(
		object_ptr<Ui::FixedHeightWidget>(
			box,
			rows * st::companionTileHeight),
		st::companionPadding);
	editor->grid = grid;
	grid->setCursor(style::cur_pointer);
	grid->paintRequest() | rpl::on_next([=] {
		auto p = QPainter(grid);
		p.setRenderHint(QPainter::Antialiasing);
		const auto width = grid->width() / columns;
		const auto height = st::companionTileHeight;
		const auto size = st::companionTileImage;
		const auto ratio = grid->devicePixelRatioF();
		if (!editor->tiles || editor->tiles->ratio != ratio) {
			editor->tiles = std::make_shared<TileImages>();
			editor->tiles->ratio = ratio;
			const auto weak = std::weak_ptr<TileImages>(editor->tiles);
			const auto target = QPointer<Ui::FixedHeightWidget>(grid);
			crl::async([=] {
				auto model = CompanionModel();
				auto images = std::array<QImage, kCompanionModelCount>();
				for (auto i = 0; i != count; ++i) {
					if (weak.expired()) {
						return;
					}
					images[i] = TileImage(model, { i, size, float(ratio) });
				}
				crl::on_main([weak, target, images = std::move(images)]() mutable {
					if (const auto tiles = weak.lock()) {
						tiles->images = std::move(images);
						if (target) {
							target->update();
						}
					}
				});
			});
		}
		for (auto i = 0; i != count; ++i) {
			const auto cell = QRect(
				(i % columns) * width,
				(i / columns) * height,
				width,
				height);
			const auto card = cell.marginsRemoved(QMargins(
				st::companionGap, st::companionGap,
				st::companionGap, st::companionGap));
			p.setPen(Qt::NoPen);
			const auto selected = (i == editor->preview.appearance.model);
			const auto background = selected
				? st::windowBgActive->c
				: st::windowBgOver->c;
			p.setBrush(background);
			p.drawRoundedRect(card, st::companionRadius, st::companionRadius);
			if (!editor->tiles->images[i].isNull()) {
				p.drawImage(QRect(
					cell.center().x() - size / 2,
					cell.top() + st::companionGap,
					size, size), editor->tiles->images[i]);
			}
			auto foreground = selected
				? st::windowActiveTextFg->c
				: st::windowFg->c;
			if (Ui::CountContrast(foreground, background) < 4.5) {
				const auto black = QColor(Qt::black);
				const auto white = QColor(Qt::white);
				foreground = (Ui::CountContrast(black, background)
					> Ui::CountContrast(white, background)) ? black : white;
			}
			p.setPen(foreground);
			p.setFont(st::semiboldFont);
			p.drawText(QRect(
				cell.left() + st::companionGap,
				cell.top() + size + st::companionGap,
				width - 2 * st::companionGap,
				height - size - st::companionGap),
				Qt::AlignCenter,
				st::semiboldFont->elided(names[i], width - 2 * st::companionGap));
		}
	}, grid->lifetime());
	grid->events() | rpl::filter([](not_null<QEvent*> event) {
		return event->type() == QEvent::MouseButtonRelease;
	}) | rpl::on_next([=](not_null<QEvent*> event) {
		const auto mouse = static_cast<QMouseEvent*>(event.get());
		const auto pos = mouse->position().toPoint();
		const auto width = grid->width() / columns;
		if (!editor->preview.ready || width <= 0 || !grid->rect().contains(pos)
			|| mouse->button() != Qt::LeftButton) {
			return;
		}
		const auto index = (pos.y() / st::companionTileHeight) * columns
			+ std::min(columns - 1, pos.x() / width);
		if (index >= 0 && index < count) {
			editor->dirty = true;
			editor->preview.appearance.model = index;
			UpdatePreview(&editor->preview);
			for (const auto &refresh : editor->refreshChoices) {
				refresh();
			}
			grid->update();
		}
	}, grid->lifetime());
}

} // namespace

bool HasBadgeCompanion(PeerData *peer) {
	return peer && peer->isUser()
		&& Bool(u"companion_visible"_q)
		&& IsOxDesktopBadge(peer)
		&& BadgeKindFor(peer) != BadgeKind::None;
}

void SetupBadgeCompanionCard(
		Ui::RpWidget *widget,
		Window::SessionController *controller,
		PeerData *peer) {
	struct Card {
		bool ready = false;
		std::shared_ptr<FrameCache> frames;
		CompanionAppearance appearance;
		QElapsedTimer clock;
		QTimer *timer = nullptr;
	};
	const auto card = widget->lifetime().make_state<Card>();
	card->clock.start();
	card->timer = new QTimer(widget);
	card->timer->setTimerType(Qt::CoarseTimer);
	QObject::connect(card->timer, &QTimer::timeout, widget, [=] {
		widget->update();
	});
	const auto rebuild = [=](CompanionAppearance value) {
		card->ready = true;
		card->appearance = value;
		card->clock.restart();
		if (widget->isVisible()) {
			card->frames = PrepareFrames(value);
		} else {
			ClearFrames(card->frames);
		}
		if (value.motion && !anim::Disabled() && widget->isVisible()) {
			card->timer->start(kFrameInterval);
		} else {
			card->timer->stop();
		}
		widget->update();
	};
	anim::Disables() | rpl::skip(1) | rpl::on_next([=] {
		rebuild(card->appearance);
	}, widget->lifetime());
	new CompanionFeed(widget, peer, rebuild);
	widget->setFocusPolicy(Qt::StrongFocus);
	widget->setCursor(style::cur_pointer);
	widget->setAccessibleName(tr::lng_oxd_companion_title(tr::now));
	widget->paintRequest() | rpl::on_next([=] {
		auto p = QPainter(widget);
		p.setRenderHint(QPainter::Antialiasing);
		const auto rect = QRectF(widget->rect());
		p.setPen(Qt::NoPen);
		if (Ui::MaterialDesign() && Ui::MaterialProfiles()
			&& Bool(u"ox_md3_glow"_q, true)
			&& Bool(u"md3_glass_profiles"_q, true)) {
			auto tint = (card->appearance.customColor >= 0)
				? QColor::fromRgb(uint(card->appearance.customColor))
				: st::windowActiveTextFg->c;
			tint.setAlpha(25);
			auto gradient = QLinearGradient(rect.topLeft(), rect.bottomRight());
			gradient.setColorAt(0., st::windowBgOver->c);
			gradient.setColorAt(1., st::boxBg->c);
			p.setBrush(gradient);
			p.drawRoundedRect(rect, st::companionRadius, st::companionRadius);
			p.setBrush(tint);
		} else {
			p.setBrush(st::boxBg);
		}
		p.drawRoundedRect(rect, st::companionRadius, st::companionRadius);
		const auto compact = Bool(u"profile_compact_pet"_q);
		const auto modelWidth = std::min(
			rect.height() * (compact ? 1.05 : 1.4),
			rect.width() * (compact ? .34 : .48));
		const auto rtl = style::RightToLeft();
		const auto modelRect = QRectF(rtl ? rect.left() : rect.right() - modelWidth, rect.top(),
			modelWidth, rect.height());
		const auto textRect = QRectF((rtl ? rect.left() + modelWidth : rect.left())
			+ st::companionPadding.left(),
			rect.top(), std::max(0., rect.width() - modelWidth
				- 2 * st::companionPadding.left()), rect.height());
		const auto titleHeight = st::semiboldFont->height;
		const auto detailHeight = st::normalFont->height;
		const auto top = textRect.center().y() - (titleHeight + detailHeight) / 2.;
		p.setPen(st::windowFg->c);
		p.setFont(st::semiboldFont);
		p.drawText(QRectF(textRect.x(), top, textRect.width(), titleHeight),
			Qt::AlignVCenter | (rtl ? Qt::AlignRight : Qt::AlignLeft),
			st::semiboldFont->elided(tr::lng_oxd_companion_title(tr::now),
				int(textRect.width())));
		p.setPen(st::windowSubTextFg->c);
		p.setFont(st::normalFont);
		const auto names = ModelNames();
		const auto name = card->ready ? names[card->appearance.model] : QString();
		p.drawText(QRectF(textRect.x(), top + titleHeight, textRect.width(), detailHeight),
			Qt::AlignVCenter | (rtl ? Qt::AlignRight : Qt::AlignLeft),
			st::normalFont->elided(name, int(textRect.width())));
		const auto factor = .90 + .05 * card->appearance.size;
		const auto scaled = modelRect.adjusted(
			modelRect.width() * (1 - factor) / 2,
			modelRect.height() * (1 - factor) / 2,
			-modelRect.width() * (1 - factor) / 2,
			-modelRect.height() * (1 - factor) / 2);
		if (card->frames) {
			card->frames->paint(p, scaled, card->clock.elapsed());
		}
	}, widget->lifetime());
	const auto weak = base::make_weak(controller);
	widget->events() | rpl::on_next([=](not_null<QEvent*> event) {
		if (event->type() == QEvent::Show) {
			if (card->ready && !card->frames) {
				rebuild(card->appearance);
			}
		} else if (event->type() == QEvent::Hide) {
			ClearFrames(card->frames);
			card->timer->stop();
		}
		const auto click = event->type() == QEvent::MouseButtonRelease
			&& static_cast<QMouseEvent*>(event.get())->button() == Qt::LeftButton
			&& widget->rect().contains(
				static_cast<QMouseEvent*>(event.get())->position().toPoint());
		const auto key = event->type() == QEvent::KeyPress
			&& (static_cast<QKeyEvent*>(event.get())->key() == Qt::Key_Space
				|| static_cast<QKeyEvent*>(event.get())->key() == Qt::Key_Return);
		if (click || key) {
			if (const auto controller = weak.get()) {
				ShowBadgeCompanion(controller, peer);
			}
		}
	}, widget->lifetime());
}

void ShowBadgeCompanion(Window::SessionController *controller, PeerData *peer) {
	if (!controller || !peer || !IsOxDesktopBadge(peer)) {
		return;
	}
	const auto kind = BadgeKindFor(peer);
	if (kind == BadgeKind::None) {
		return;
	}
	const auto weak = base::make_weak(controller);
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(tr::lng_oxd_companion_title());
		box->setWidth(st::boxWideWidth);
		const auto preview = box->lifetime().make_state<Preview>();
		preview->appearance = CompanionForBadge(kind);
		AddPreview(box, preview);
		AddHint(box, tr::lng_oxd_companion_hint(tr::now));
		new CompanionFeed(preview->widget, peer, [=](CompanionAppearance value) {
			preview->ready = true;
			preview->appearance = value;
			UpdatePreview(preview);
		});
		if (peer->isSelf()) {
			box->addButton(tr::lng_oxd_companion_edit(), [=] {
				if (const auto controller = weak.get()) {
					box->closeBox();
					ShowCompanionSettings(controller);
				}
			});
		}
		box->addButton(tr::lng_close(), [=] { box->closeBox(); });
	}));
}

void ShowCompanionSettings(Window::SessionController *controller) {
	if (!controller) {
		return;
	}
	const auto self = controller->session().user();
	const auto kind = BadgeKindFor(self.get());
	const auto limits = CompanionLimitsForBadge(kind);
	const auto weak = base::make_weak(controller);
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(tr::lng_oxd_companion_settings());
		box->setWidth(st::boxWideWidth);
		if (kind == BadgeKind::None || !IsOxDesktopBadge(self.get())) {
			AddHint(box, tr::lng_oxd_companion_no_badge(tr::now));
			box->addButton(tr::lng_oxd_companion_refresh(), [=] {
				RefreshBadgeRegistry();
				box->closeBox();
			});
			box->addButton(tr::lng_close(), [=] { box->closeBox(); });
			return;
		}
		const auto editor = box->lifetime().make_state<Editor>();
		editor->preview.appearance = CompanionForBadge(kind);
		AddPreview(box, &editor->preview);
		AddHint(box, tr::lng_oxd_companion_hint(tr::now));
		AddModelGrid(box, editor, limits.models);
		AddEditorChoice(box, controller, editor, tr::lng_oxd_companion_model(tr::now),
			ModelNames(), &CompanionAppearance::model, limits.models);
		AddEditorChoice(box, controller, editor, tr::lng_oxd_companion_outfit(tr::now),
			OutfitNames(), &CompanionAppearance::outfit, limits.outfits);
		AddEditorChoice(box, controller, editor, tr::lng_oxd_companion_palette(tr::now),
			PaletteNames(), &CompanionAppearance::palette, limits.palettes);
		AddEditorChoice(box, controller, editor, tr::lng_oxd_companion_size(tr::now),
			SizeNames(), &CompanionAppearance::size, 3);
		if (limits.customColor) {
			const auto custom = box->addRow(object_ptr<Ui::SettingsButton>(
				box,
				tr::lng_oxd_companion_custom_color(),
				st::defaultSettingsButton));
			custom->setClickedCallback([=] {
				if (const auto controller = weak.get()) {
					const auto parent = base::make_weak(box);
					controller->show(Box([=](not_null<Ui::GenericBox*> colorBox) {
						colorBox->setTitle(tr::lng_oxd_companion_custom_color());
						const auto appearance = editor->preview.appearance;
						const auto current = (appearance.customColor >= 0)
							? QColor::fromRgb(uint(appearance.customColor))
							: CompanionPaletteColor(appearance.palette);
						const auto picker = colorBox->addRow(object_ptr<ColorEditor>(
							colorBox, ColorEditor::Mode::RGBA, current));
						colorBox->setWidth(picker->width());
						colorBox->setFocusCallback([=] { picker->setInnerFocus(); });
						const auto save = [=] {
							if (parent) {
								editor->dirty = true;
								editor->preview.appearance.customColor =
									int(picker->color().rgb() & 0xFFFFFF);
								UpdatePreview(&editor->preview);
								for (const auto &refresh : editor->refreshChoices) {
									refresh();
								}
							}
							colorBox->closeBox();
						};
						picker->submitRequests() | rpl::on_next(save, picker->lifetime());
						colorBox->addButton(tr::lng_settings_save(), save);
						colorBox->addButton(tr::lng_cancel(), [=] { colorBox->closeBox(); });
					}));
				}
			});
		}
		const auto motion = box->addRow(object_ptr<Ui::Checkbox>(
			box,
			tr::lng_oxd_companion_motion(tr::now),
			editor->preview.appearance.motion,
			st::defaultBoxCheckbox), st::companionCheckboxPadding);
		motion->checkedChanges() | rpl::on_next([=](bool enabled) {
			editor->dirty = true;
			editor->preview.appearance.motion = enabled;
			UpdatePreview(&editor->preview);
		}, motion->lifetime());
		const auto visible = box->addRow(object_ptr<Ui::Checkbox>(
			box,
			tr::lng_oxd_companion_visible(tr::now),
			Bool(u"companion_visible"_q),
			st::defaultBoxCheckbox), st::companionCheckboxPadding);
		AddHint(box, tr::lng_oxd_companion_restricted(tr::now));
		AddHint(box, tr::lng_oxd_companion_publish_hint(tr::now));
		const auto save = box->addButton(tr::lng_settings_save(), [=] {
			if (!editor->preview.ready || editor->sending) {
				return;
			}
			const auto showPets = visible->checked();
			if (!editor->dirty) {
				Config::Instance().setBool(u"companion_visible"_q, showPets);
				box->closeBox();
				return;
			}
			const auto value = editor->preview.appearance;
			const auto current = BadgeKindFor(self.get());
			if (current != kind || !CompanionAllowed(current, value)) {
				box->closeBox();
				if (const auto controller = weak.get()) {
					ShowCompanionSettings(controller);
				}
				return;
			}
			const auto controller = weak.get();
			if (!controller) {
				return;
			}
			editor->sending = true;
			const auto weakBox = base::make_weak(box);
			const auto failed = [weakBox, editor] {
				if (weakBox) {
					editor->sending = false;
				}
			};
			const auto payload = Payload(value);
			const auto send = [weak, weakBox, failed, payload, showPets] {
				const auto controller = weak.get();
				if (!controller) {
					return;
				}
				const auto session = &controller->session();
				const auto bot = session->data().peerByUsername(u"oxsup_bot"_q);
				if (!bot || !bot->asUser() || !bot->asUser()->isBot()) {
					failed();
					controller->showToast(tr::lng_username_not_found(
						tr::now, lt_user, u"oxsup_bot"_q));
					return;
				}
				session->api().request(MTPmessages_StartBot(
					bot->asUser()->inputUser(),
					MTP_inputPeerEmpty(),
					MTP_long(base::RandomValue<uint64>()),
					MTP_string(payload)
				)).done([=](const MTPUpdates &result) {
					session->api().applyUpdates(result);
					if (const auto box = weakBox.get()) {
						Config::Instance().setBool(u"companion_visible"_q, showPets);
						box->closeBox();
					}
					if (const auto controller = weak.get()) {
						controller->showToast(tr::lng_oxd_companion_request_sent(tr::now));
					}
				}).fail([weak, failed](const MTP::Error &error) {
					failed();
					if (const auto controller = weak.get()) {
						controller->showToast(error.type());
					}
				}).send();
			};
			const auto session = &controller->session();
			if (session->data().peerByUsername(u"oxsup_bot"_q)) {
				send();
			} else {
				session->api().request(MTPcontacts_ResolveUsername(
					MTP_flags(0),
					MTP_string("oxsup_bot"),
					MTP_string()
				)).done([=](const MTPcontacts_ResolvedPeer &result) {
					if (const auto controller = weak.get()) {
						controller->session().data().processUsers(result.data().vusers());
						controller->session().data().processChats(result.data().vchats());
						send();
					}
				}).fail([=] {
					failed();
					if (const auto controller = weak.get()) {
						controller->showToast(tr::lng_username_not_found(
							tr::now, lt_user, u"oxsup_bot"_q));
					}
				}).send();
			}
		});
		box->verticalLayout()->setEnabled(false);
		save->setDisabled(true);
		new CompanionFeed(editor->preview.widget, self.get(), [=](CompanionAppearance value) {
			editor->preview.ready = true;
			box->verticalLayout()->setEnabled(true);
			save->setDisabled(false);
			if (!editor->dirty) {
				editor->preview.appearance = value;
				motion->setChecked(
					value.motion,
					Ui::Checkbox::NotifyAboutChange::DontNotify);
				UpdatePreview(&editor->preview);
				for (const auto &refresh : editor->refreshChoices) {
					refresh();
				}
				editor->grid->update();
			}
		});
		box->addLeftButton(tr::lng_cancel(), [=] { box->closeBox(); });
	}));
}

} // namespace Extera
