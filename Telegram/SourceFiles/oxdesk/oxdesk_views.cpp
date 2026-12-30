#include "oxdesk/oxdesk_views.h"
#include "oxdesk/oxdesk_config.h"

#include "core/application.h"
#include "extera/extera_plugins.h"
#include "ui/layers/generic_box.h"
#include "ui/style/style_core_scale.h"
#include "ui/rp_widget.h"
#include "ui/widgets/scroll_area.h"
#include "ui/widgets/labels.h"
#include "ui/wrap/vertical_layout.h"
#include "ui/wrap/padding_wrap.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"
#include "styles/palette.h"
#include "styles/style_layers.h"
#include "styles/style_menu_icons.h"
#include "styles/style_window.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QBuffer>
#include <QtCore/QThread>
#include <QtWidgets/QScrollBar>

#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QPointer>
#include <QtCore/QSignalBlocker>
#include <QtCore/QTimer>
#include <QtCore/QVariant>
#include <QtGui/QFontMetrics>
#include <QtGui/QGuiApplication>
#include <QtGui/QImageReader>
#include <QtGui/QMouseEvent>
#include <QtGui/QPainter>
#include <QtGui/QPainterPath>
#include <QtGui/QRegion>
#include <QtGui/QPalette>
#include <QtGui/QResizeEvent>
#include <QtGui/QStyleHints>
#include <QtGui/QLinearGradient>
#include <QtGui/QRadialGradient>
#include <QtWidgets/QLabel>
#include <QtWidgets/QGridLayout>
#include <QtWidgets/QApplication>
#include <QtWidgets/QLineEdit>
#include <QtWidgets/QProgressBar>
#include <QtWidgets/QScrollArea>
#include <QtWidgets/QSlider>
#include <QtWidgets/QStyle>
#include <QtWidgets/QVBoxLayout>

#include <QGraphicsOpacityEffect>
#include <QParallelAnimationGroup>
#include <QPropertyAnimation>
#include <QVariantAnimation>

#include <cmath>

namespace Extera::Views {
namespace {

class SheetHolder : public Ui::RpWidget {
public:
	using Ui::RpWidget::RpWidget;

	void setContent(not_null<QWidget*> widget) {
		content = widget;
		scroll = new QScrollArea(this);
		scroll->setFrameShape(QFrame::NoFrame);
		scroll->setAutoFillBackground(false);
		scroll->viewport()->setAutoFillBackground(false);
		scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
		scroll->setWidget(widget);
		widget->setAutoFillBackground(false);
		scroll->show();
		widget->show();
	}

	void remeasure() {
		resizeToWidth(widthNoMargins());
	}

	void setViewportHeight(int height) {
		viewportHeight = height;
		remeasure();
	}

protected:
	int resizeGetHeight(int newWidth) override {
		if (!content) {
			return heightNoMargins();
		}
		const auto height = content->hasHeightForWidth()
			? int(content->heightForWidth(newWidth))
			: content->sizeHint().height();
		const auto maximum = std::max(120, window()->height()
			* std::clamp(Int(u"plugins_window_height_percent"_q), 40, 100) / 100);
		const auto result = viewportHeight > 0
			? std::min(viewportHeight, maximum)
			: std::clamp(height, 0, maximum);
		scroll->setGeometry(0, 0, newWidth, result);
		const auto width = scroll->viewport()->width();
		const auto contentHeight = content->hasHeightForWidth()
			? content->heightForWidth(width)
			: content->sizeHint().height();
		content->resize(width, std::max(contentHeight, result));
		return result;
	}

private:
	QPointer<QWidget> content;
	QScrollArea *scroll = nullptr;
	int viewportHeight = 0;

};

class SheetResizeGrip final : public QWidget {
public:
	SheetResizeGrip(
		QWidget *parent,
		Ui::GenericBox *box,
		SheetHolder *holder)
	: QWidget(parent)
	, _box(box)
	, _holder(holder) {
		setCursor(Qt::SizeFDiagCursor);
	}

protected:
	void mousePressEvent(QMouseEvent *event) override {
		if (event->button() == Qt::LeftButton && _box && _holder) {
			_start = event->globalPosition().toPoint();
			_size = QSize(_box->width(), _holder->height());
			_dragging = true;
		}
	}

	void mouseMoveEvent(QMouseEvent *event) override {
		if (!_dragging || !_box || !_holder) {
			return;
		}
		const auto delta = event->globalPosition().toPoint() - _start;
		const auto width = std::clamp(_size.width() + 2 * delta.x(), 200,
			std::max(200, _holder->window()->width() - int(st::boxPadding.left() + st::boxPadding.right())));
		const auto height = std::clamp(_size.height() + 2 * delta.y(), 120,
			std::max(120, int(_holder->window()->height())));
		_box->setWidth(width);
		_holder->setViewportHeight(height);
	}

	void mouseReleaseEvent(QMouseEvent *event) override {
		if (event->button() == Qt::LeftButton) {
			_dragging = false;
		}
	}

	void paintEvent(QPaintEvent *event) override {
		auto painter = QPainter(this);
		painter.setRenderHint(QPainter::Antialiasing);
		painter.setPen(QPen(st::windowSubTextFg->c, style::ConvertScale(1)));
		const auto r = rect().adjusted(style::ConvertScale(6), style::ConvertScale(6),
			-style::ConvertScale(6), -style::ConvertScale(6));
		painter.drawLine(r.right() - r.height(), r.bottom(), r.right(), r.top());
		painter.drawLine(r.right() - r.height() / 2, r.bottom(), r.right(), r.bottom() - r.height() / 2);
	}

private:
	QPointer<Ui::GenericBox> _box;
	QPointer<SheetHolder> _holder;
	QPoint _start;
	QSize _size;
	bool _dragging = false;
};

struct SheetEntry {
	QPointer<QWidget> root;
	QPointer<SheetHolder> holder;
	Fn<void()> close;
};

auto &Sheets() {
	static auto result = std::map<int64, SheetEntry>();
	return result;
}
auto &Widgets() {
	static auto result = std::map<int64, QPointer<QWidget>>();
	return result;
}

constexpr auto kPressScaleDuration = crl::time(120);

class PressScaleEffect final : public QGraphicsEffect {
public:
	explicit PressScaleEffect(QObject *parent) : QGraphicsEffect(parent) {
		_animation = new QVariantAnimation(this);
		_animation->setDuration(kPressScaleDuration);
		_animation->setEasingCurve(QEasingCurve::OutQuad);
		QObject::connect(_animation, &QVariantAnimation::valueChanged, this, [=](const QVariant &value) {
			_scale = value.toDouble();
			update();
		});
	}

	void setScale(double scale) {
		_animation->stop();
		_animation->setStartValue(_scale);
		_animation->setEndValue(std::clamp(scale, 0.9, 1.));
		_animation->start();
	}

	void setAlpha(double value) {
		_alpha = std::clamp(value, 0., 1.);
		update();
	}

	void setScaleX(double value) {
		_scaleX = std::clamp(value, -100., 100.);
		update();
	}

	void setScaleY(double value) {
		_scaleY = std::clamp(value, -100., 100.);
		update();
	}

	void setRotation(double value) {
		_rotation = std::remainder(value, 360.);
		update();
	}

protected:
	void draw(QPainter *painter) override {
		auto offset = QPoint();
		const auto source = sourcePixmap(Qt::LogicalCoordinates, &offset, NoPad);
		const auto rect = QRectF(offset, source.size() / source.devicePixelRatio());
		const auto size = rect.size() * _scale;
		const auto target = QRectF(rect.center() - QPointF(size.width() / 2., size.height() / 2.), size);
		painter->save();
		painter->setOpacity(painter->opacity() * _alpha);
		painter->translate(target.center());
		painter->rotate(_rotation);
		painter->scale(_scaleX, _scaleY);
		painter->translate(-target.center());
		painter->drawPixmap(target, source, QRectF(source.rect()));
		painter->restore();
	}

private:
	QVariantAnimation *_animation = nullptr;
	double _scale = 1.;
	double _scaleX = 1.;
	double _scaleY = 1.;
	double _rotation = 0.;
	double _alpha = 1.;
};

class TouchBridge final : public QObject {
public:
	TouchBridge(QWidget *widget, int64 id)
	: QObject(widget)
	, _id(id) {
		widget->installEventFilter(this);
	}

	void setEnabled(bool enabled) {
		_enabled = enabled;
	}

	void installTree(QWidget *widget) {
		widget->installEventFilter(this);
		for (auto child : widget->findChildren<QWidget*>(
			QString(), Qt::FindDirectChildrenOnly)) {
			installTree(child);
		}
	}

protected:
	bool eventFilter(QObject*, QEvent *event) override {
		if (!_enabled) {
			return false;
		}
		auto action = -1;
		switch (event->type()) {
		case QEvent::MouseButtonPress:
			action = 0;
			break;
		case QEvent::MouseButtonRelease:
			action = 1;
			break;
		case QEvent::MouseMove:
			action = 2;
			break;
		default:
			return false;
		}
		const auto mouse = static_cast<QMouseEvent*>(event);
		if (action == 2 && mouse->buttons() == Qt::NoButton) {
			return false;
		}
		const auto root = qobject_cast<QWidget*>(parent());
		const auto position = root
			? root->mapFromGlobal(mouse->globalPos())
			: mouse->pos();
		return Extera::Plugins::Call(u"view_touch"_q, QJsonObject{
			{ u"id"_q, double(_id) },
			{ u"action"_q, action },
			{ u"x"_q, position.x() },
			{ u"y"_q, position.y() },
			{ u"raw_x"_q, mouse->globalPos().x() },
			{ u"raw_y"_q, mouse->globalPos().y() },
		}).toBool();
	}

private:
	const int64 _id = 0;
	bool _enabled = true;
};
auto &TouchBridges() {
	static auto result = std::map<int64, QPointer<TouchBridge>>();
	return result;
}
QMutex CanvasMutex;
auto &Canvases() {
	static auto result = std::map<int64, QImage>();
	return result;
}
auto &DecodedBitmaps() {
	static auto result = std::map<int64, QImage>();
	return result;
}
qint64 DecodedBitmapBytes = 0;
QMutex MetricsMutex;
double DpScale = 0.;
int WidthPx = 0;
int HeightPx = 0;

void SetTouchListenerEnabled(QWidget *widget, int64 id, bool enabled) {
	auto i = TouchBridges().find(id);
	if (i == TouchBridges().end() || !i->second) {
		if (!enabled) {
			return;
		}
		auto bridge = new TouchBridge(widget, id);
		bridge->installTree(widget);
		TouchBridges()[id] = bridge;
		QObject::connect(widget, &QObject::destroyed, [=] {
			TouchBridges().erase(id);
		});
		i = TouchBridges().find(id);
	}
	i->second->setEnabled(enabled);
}

[[nodiscard]] Window::SessionController *ActiveController() {
	if (const auto window = Core::App().activePrimaryWindow()) {
		return window->sessionController();
	}
	return nullptr;
}

class ClickLabel : public QLabel {
public:
	using QLabel::QLabel;

	Fn<void()> handler;

	void updateInput() {
		setAttribute(Qt::WA_TransparentForMouseEvents,
			!property("plugin_clickable").toBool()
			&& !property("plugin_long_clickable").toBool()
			&& !property("plugin_touch_listener").toBool());
	}

protected:
	void mouseReleaseEvent(QMouseEvent *event) override {
		if (property("plugin_clickable").toBool()
			&& rect().contains(event->pos()) && handler) {
			handler();
		}
		QLabel::mouseReleaseEvent(event);
	}

};

class PluginLineEdit final : public QLineEdit {
public:
	using QLineEdit::QLineEdit;

protected:
	void paintEvent(QPaintEvent *event) override {
		QLineEdit::paintEvent(event);
		if (!hasFocus() || hasSelectedText() || !property("cursor_color").isValid()) {
			return;
		}
		auto caret = cursorRect();
		caret.setLeft(caret.center().x());
		const auto width = property("cursor_width").toInt();
		const auto height = property("cursor_size").toInt();
		caret.setWidth(std::max(1, width));
		if (height > 0 && height < caret.height()) {
			caret.moveTop(caret.top() + (caret.height() - height) / 2);
			caret.setHeight(height);
		}
		auto painter = QPainter(this);
		painter.fillRect(caret, property("cursor_color").value<QColor>());
	}

};

class ElidingLabel final : public ClickLabel {
public:
	using ClickLabel::ClickLabel;

	void setSourceText(const QString &text) {
		_source = text;
		refresh();
	}

	void setElideMode(const QString &mode) {
		_mode = (mode == u"START"_q) ? Qt::ElideLeft
			: (mode == u"MIDDLE"_q) ? Qt::ElideMiddle
			: (mode == u"END"_q) ? Qt::ElideRight
			: Qt::ElideNone;
		refresh();
	}

protected:
	void resizeEvent(QResizeEvent *event) override {
		ClickLabel::resizeEvent(event);
		refresh();
	}

private:
	void refresh() {
		const auto width = std::max(0, contentsRect().width() - 2 * margin());
		setText((_mode == Qt::ElideNone)
			? _source
			: fontMetrics().elidedText(_source, _mode, width));
	}

	QString _source;
	Qt::TextElideMode _mode = Qt::ElideNone;

};

class ViewInteraction final : public QObject {
public:
	ViewInteraction(QWidget *widget, int64 id)
	: QObject(widget)
	, _widget(widget)
	, _id(id) {
		setObjectName(u"oxdesk_view_interaction"_q);
		widget->installEventFilter(this);
		_timer.setSingleShot(true);
		QObject::connect(&_timer, &QTimer::timeout, this, [this] {
			_handled = Extera::Plugins::Call(u"view_long_click"_q, QJsonObject{
				{ u"id"_q, double(_id) },
			}).toBool();
		});
	}

	void setLongClick(bool enabled) {
		_longClick = enabled;
		if (!enabled) {
			_timer.stop();
		}
	}

	void setClip(bool enabled) {
		_widget->setProperty("clip_to_outline", enabled);
		_clip = enabled;
		updateClip();
	}

protected:
	bool eventFilter(QObject*, QEvent *event) override {
		if (event->type() == QEvent::Resize) {
			updateClip();
		} else if (event->type() == QEvent::MouseButtonPress) {
			const auto mouse = static_cast<QMouseEvent*>(event);
			_handled = false;
			_start = mouse->pos();
			if (_longClick && mouse->button() == Qt::LeftButton) {
				_timer.start(QApplication::styleHints()->mousePressAndHoldInterval());
			}
		} else if (event->type() == QEvent::MouseMove) {
			const auto mouse = static_cast<QMouseEvent*>(event);
			if ((mouse->pos() - _start).manhattanLength()
				> QApplication::startDragDistance()) {
				_timer.stop();
			}
		} else if (event->type() == QEvent::MouseButtonRelease) {
			_timer.stop();
			if (_handled) {
				_handled = false;
				return true;
			}
		} else if (event->type() == QEvent::Leave) {
			_timer.stop();
		}
		return false;
	}

private:
	void updateClip() {
		const auto radius = _widget->property("outline_radius").toDouble();
		if (!_clip || radius <= 0.) {
			_widget->clearMask();
			return;
		}
		auto path = QPainterPath();
		path.addRoundedRect(QRectF(_widget->rect()), radius, radius);
		_widget->setMask(QRegion(path.toFillPolygon().toPolygon()));
	}

	QWidget *_widget;
	const int64 _id;
	QTimer _timer;
	QPoint _start;
	bool _longClick = false;
	bool _clip = false;
	bool _handled = false;

};

ViewInteraction *Interaction(QWidget *widget, int64 id) {
	const auto existing = widget->findChild<QObject*>(
		u"oxdesk_view_interaction"_q, Qt::FindDirectChildrenOnly);
	return existing
		? static_cast<ViewInteraction*>(existing)
		: new ViewInteraction(widget, id);
}

class ClickWidget final : public QWidget {
public:
	ClickWidget(QWidget *parent, int64 id, bool clickable)
	: QWidget(parent)
	, _id(id)
	, _clickable(clickable) {
	}

	void setClickable(bool clickable) {
		_clickable = clickable;
	}

protected:
	void mouseReleaseEvent(QMouseEvent *event) override {
		if (_clickable && rect().contains(event->pos())) {
			Extera::Plugins::Call(u"view_click"_q, QJsonObject{
				{ u"id"_q, double(_id) },
			});
		}
		QWidget::mouseReleaseEvent(event);
	}

private:
	const int64 _id;
	bool _clickable = false;
};

class ImageLabel final : public ClickLabel {
public:
	using ClickLabel::ClickLabel;

	QSize sizeHint() const override {
		const auto image = pixmap();
		return image.isNull() ? QSize(0, 0) : image.deviceIndependentSize().toSize();
	}

	QSize minimumSizeHint() const override {
		return QSize(0, 0);
	}

protected:
	void paintEvent(QPaintEvent *event) override {
		const auto image = pixmap();
		if (image.isNull()) {
			ClickLabel::paintEvent(event);
			return;
		}
		const auto mode = property("scale_type").toInt();
		auto target = QRectF(rect());
		auto source = QRectF(image.rect());
		if (mode == 1) {
			const auto scale = std::max(
				target.width() / source.width(), target.height() / source.height());
			const auto size = QSizeF(target.width() / scale, target.height() / scale);
			source = QRectF(QPointF(), size);
			source.moveCenter(QRectF(image.rect()).center());
		} else if (mode != 3) {
			auto size = source.size();
			if (mode != 2) {
				if (mode == 4) {
					size /= image.devicePixelRatio();
				}
				if (mode != 4 || size.width() > target.width()
					|| size.height() > target.height()) {
					size.scale(target.size(), Qt::KeepAspectRatio);
				}
			}
			target = QRectF(QPointF(), size);
			target.moveCenter(QRectF(rect()).center());
		}
		auto painter = QPainter(this);
		painter.setRenderHint(QPainter::SmoothPixmapTransform);
		painter.drawPixmap(target, image, source);
	}
};

class AspectLayout final : public QGridLayout {
public:
	using QGridLayout::QGridLayout;

	void setGeometry(const QRect &rect) override {
		const auto ratio = parentWidget()->property("aspect_ratio").toDouble();
		if (ratio <= 0. || rect.isEmpty()) {
			QGridLayout::setGeometry(rect);
			return;
		}
		const auto mode = parentWidget()->property("resize_mode").toInt();
		auto size = rect.size();
		if (mode != 3) {
			const auto width = int(size.height() * ratio);
			if ((width > size.width()) != (mode == 4)) {
				size.setHeight(int(size.width() / ratio));
			} else {
				size.setWidth(width);
			}
		}
		auto target = QRect(QPoint(), size);
		target.moveCenter(rect.center());
		QGridLayout::setGeometry(target);
	}
};

[[nodiscard]] QColor FromArgb(int64 value) {
	const auto argb = uint32(int32(value));
	return QColor(
		int((argb >> 16) & 0xFF),
		int((argb >> 8) & 0xFF),
		int(argb & 0xFF),
		int((argb >> 24) & 0xFF));
}

[[nodiscard]] int SheetWidth() {
	const auto available = std::max(200,
		WidthPx - int(st::boxPadding.left() + st::boxPadding.right()));
	return std::max(200, available
		* std::clamp(Int(u"plugins_window_width_percent"_q), 40, 100) / 100);
}

[[nodiscard]] Qt::Alignment AlignmentFromGravity(int gravity) {
	auto result = Qt::Alignment();
	if (gravity & 0x1) result |= Qt::AlignHCenter;
	if (gravity & 0x2) result |= Qt::AlignLeft;
	if (gravity & 0x4) result |= Qt::AlignRight;
	if (gravity & 0x10) result |= Qt::AlignVCenter;
	if (gravity & 0x20) result |= Qt::AlignTop;
	if (gravity & 0x40) result |= Qt::AlignBottom;
	if (gravity & 0x200) result |= Qt::AlignRight;
	if (!result) result = Qt::AlignLeft | Qt::AlignVCenter;
	return result;
}

void ApplySize(QWidget *widget, const QJsonObject &params) {
	const auto w = params.contains(u"w"_q) ? params.value(u"w"_q).toInt() : -2;
	const auto h = params.contains(u"h"_q) ? params.value(u"h"_q).toInt() : -2;
	if (w > 0) {
		const auto maximum = std::max(200, WidthPx
			- int(st::boxPadding.left() + st::boxPadding.right()));
		widget->setFixedWidth(std::min(w, maximum));
	} else if (w == -1) {
		widget->setSizePolicy(QSizePolicy::Expanding, widget->sizePolicy().verticalPolicy());
	}
	if (h > 0) {
		widget->setFixedHeight(h);
	} else if (h == -1) {
		widget->setSizePolicy(widget->sizePolicy().horizontalPolicy(), QSizePolicy::Expanding);
	}
}

void ApplyBackground(QWidget *widget, const QJsonObject &data) {
	if (data.isEmpty()) {
		return;
	}
	widget->setProperty("outline_radius", data.value(u"radius"_q).toDouble());
	const auto kind = data.value(u"kind"_q).toString();
	if (kind == u"bitmap"_q) {
		return;
	}
	auto parts = QStringList();
	if (data.contains(u"color"_q)) {
		parts << u"background-color: %1"_q
			.arg(FromArgb(data.value(u"color"_q).toInteger()).name(QColor::HexArgb));
	}
	if (data.contains(u"radius"_q) && data.value(u"radius"_q).toDouble() > 0.) {
		parts << u"border-radius: %1px"_q.arg(
			int(data.value(u"radius"_q).toDouble()));
	}
	const auto stroke = data.value(u"stroke"_q).toArray();
	if (stroke.size() == 2) {
		parts << u"border: %1px solid %2"_q
			.arg(int(stroke[0].toDouble()))
			.arg(FromArgb(stroke[1].toInteger()).name(QColor::HexArgb));
	}
	widget->setStyleSheet(parts.join(u"; "_q));
}

[[nodiscard]] QWidget *BuildNode(
	const QJsonObject &node,
	QWidget *parent);

void AddFrameChild(
		not_null<QGridLayout*> layout,
		not_null<QWidget*> parent,
		const QJsonObject &entry) {
	auto child = BuildNode(entry.value(u"view"_q).toObject(), parent);
	if (!child) {
		return;
	}
	const auto params = entry.value(u"params"_q).toObject();
	ApplySize(child, params);
	const auto margins = params.value(u"margins"_q).toArray();
	auto placed = child;
	if (margins.size() == 4
		&& (margins[0].toInt() || margins[1].toInt()
			|| margins[2].toInt() || margins[3].toInt())) {
		placed = new QWidget(parent);
		auto inner = new QVBoxLayout(placed);
		inner->setContentsMargins(
			margins[0].toInt(), margins[1].toInt(),
			margins[2].toInt(), margins[3].toInt());
		inner->setSpacing(0);
		inner->addWidget(child);
	}
	const auto gravity = params.value(u"gravity"_q);
	auto alignment = Qt::Alignment();
	if (gravity.isDouble()) {
		const auto flags = gravity.toInt();
		if (params.value(u"w"_q).toInt(-2) != -1) {
			if (flags & 0x1) alignment |= Qt::AlignHCenter;
			if (flags & 0x2) alignment |= Qt::AlignLeft;
			if (flags & (0x4 | 0x200)) alignment |= Qt::AlignRight;
		}
		if (params.value(u"h"_q).toInt(-2) != -1) {
			if (flags & 0x10) alignment |= Qt::AlignVCenter;
			if (flags & 0x20) alignment |= Qt::AlignTop;
			if (flags & 0x40) alignment |= Qt::AlignBottom;
		}
	}
	layout->addWidget(placed, 0, 0, alignment);
	placed->raise();
}

void AddBoxChild(
		const QJsonObject &node,
		const QJsonObject &entry,
		not_null<QBoxLayout*> layout,
		not_null<QWidget*> parent,
		bool frame,
		int index) {
	const auto params = entry.value(u"params"_q).toObject();
	auto child = BuildNode(entry.value(u"view"_q).toObject(), parent);
	if (!child) {
		return;
	}
	ApplySize(child, params);
	const auto gravity = params.value(u"gravity"_q);
	const auto weight = int(params.value(u"weight"_q).toDouble() * 100);
	const auto margins = params.value(u"margins"_q).toArray();
	auto wrapped = child;
	if (margins.size() == 4
		&& (margins[0].toInt() || margins[1].toInt()
			|| margins[2].toInt() || margins[3].toInt())) {
		auto holder = new QWidget(parent);
		auto inner = new QVBoxLayout(holder);
		inner->setContentsMargins(
			margins[0].toInt(), margins[1].toInt(),
			margins[2].toInt(), margins[3].toInt());
		inner->setSpacing(0);
		inner->addWidget(child);
		child->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
		wrapped = holder;
	}
	auto alignment = Qt::Alignment();
	if (frame && gravity.isDouble()) {
		alignment = AlignmentFromGravity(gravity.toInt());
	} else if (!frame && node.contains(u"child_gravity"_q)) {
		alignment = AlignmentFromGravity(node.value(u"child_gravity"_q).toInt());
	}
	layout->insertWidget(index, wrapped, weight, alignment);
}

void BuildChildren(
		const QJsonObject &node,
		not_null<QBoxLayout*> layout,
		not_null<QWidget*> parent,
		bool frame) {
	for (const auto &value : node.value(u"children"_q).toArray()) {
		AddBoxChild(node, value.toObject(), layout, parent, frame, layout->count());
	}
}

[[nodiscard]] QBoxLayout *MakeLayout(const QJsonObject &node) {
	const auto vertical = node.value(u"orientation"_q).toInt(0) == 0;
	auto layout = vertical
		? static_cast<QBoxLayout*>(new QVBoxLayout())
		: static_cast<QBoxLayout*>(new QHBoxLayout());
	layout->setContentsMargins(0, 0, 0, 0);
	layout->setSpacing(0);
	return layout;
}

void ApplyCommon(QWidget *widget, const QJsonObject &node) {
	if (const auto label = dynamic_cast<ClickLabel*>(widget)) {
		label->setProperty("plugin_clickable", node.value(u"clickable"_q).toBool());
		label->setProperty("plugin_long_clickable", node.value(u"long_clickable"_q).toBool());
		label->setProperty("plugin_touch_listener", node.value(u"touch_listener"_q).toBool());
		label->updateInput();
	}
	Widgets()[int64(node.value(u"id"_q).toDouble())] = widget;
	if (node.contains(u"description"_q)) {
		widget->setAccessibleDescription(node.value(u"description"_q).toString());
	}
	if (node.value(u"focusable"_q).toBool()) {
		widget->setFocusPolicy(Qt::StrongFocus);
	}
	if (node.value(u"touch_listener"_q).toBool()) {
		SetTouchListenerEnabled(
			widget,
			int64(node.value(u"id"_q).toDouble()),
			true);
	}
	const auto padding = node.value(u"padding"_q).toArray();
	if (padding.size() == 4 && widget->layout()) {
		widget->layout()->setContentsMargins(
			padding[0].toInt(), padding[1].toInt(),
			padding[2].toInt(), padding[3].toInt());
	}
	ApplyBackground(widget, node.value(u"bg"_q).toObject());
	const auto longClick = node.value(u"long_clickable"_q).toBool();
	const auto clip = node.value(u"clip_to_outline"_q).toBool();
	if (longClick || clip) {
		const auto interaction = Interaction(widget, int64(node.value(u"id"_q).toDouble()));
		interaction->setLongClick(longClick);
		interaction->setClip(clip);
	}
	if (node.value(u"cursor_color"_q).isDouble()) {
		widget->setProperty("cursor_color", FromArgb(node.value(u"cursor_color"_q).toInteger()));
	}
	for (const auto key : { "cursor_size", "cursor_width", "ime_options" }) {
		const auto value = node.value(QLatin1String(key));
		if (value.isDouble()) {
			widget->setProperty(key, value.toInt());
		}
	}
	if (node.value(u"hint_color"_q).isDouble()) {
		auto palette = widget->palette();
		palette.setColor(QPalette::PlaceholderText,
			FromArgb(node.value(u"hint_color"_q).toInteger()));
		widget->setPalette(palette);
	}
	const auto inputType = node.value(u"input_type"_q).toInt() & 15;
	if (inputType == 2 || inputType == 3) {
		widget->setInputMethodHints(Qt::ImhDigitsOnly);
	}
	const auto visibility = node.value(u"visibility"_q).toInt(0);
	if (widget->parentWidget()) {
		widget->setVisible(visibility == 0);
	} else if (visibility != 0) {
		widget->hide();
	}
}

[[nodiscard]] QPixmap CanvasPixmap(int64 id) {
	{
		QMutexLocker lock(&CanvasMutex);
		const auto decoded = DecodedBitmaps().find(id);
		if (decoded != DecodedBitmaps().end()) {
			return QPixmap::fromImage(decoded->second);
		}
		const auto it = Canvases().find(id);
		if (it != Canvases().end()) {
			return QPixmap::fromImage(it->second);
		}
	}
	return QPixmap();
}

void RefreshResource(QLabel *label) {
	const auto name = label->property("resource").toString().toLower();
	if (name.isEmpty()) {
		label->clear();
		return;
	}
	const auto more = name.contains(u"more"_q) || name.contains(u"ellipsis"_q);
	const auto blur = name.contains(u"blur"_q) || name.contains(u"secret"_q);
	if (more || blur) {
		const auto ratio = style::DevicePixelRatio();
		auto pixmap = QPixmap(QSize(24, 24) * ratio);
		pixmap.setDevicePixelRatio(ratio);
		pixmap.fill(Qt::transparent);
		auto p = QPainter(&pixmap);
		p.setRenderHint(QPainter::Antialiasing);
		auto color = st::windowSubTextFg->c;
		if (const auto tint = label->property("tint"); tint.isValid()) {
			color = FromArgb(tint.toLongLong());
		}
		p.setPen(Qt::NoPen);
		p.setBrush(color);
		if (more) {
			for (const auto y : { 6, 12, 18 }) {
				p.drawEllipse(QPointF(12, y), 1.7, 1.7);
			}
		} else {
			for (const auto x : { 6, 12, 18 }) {
				for (const auto y : { 6, 12, 18 }) {
					p.drawEllipse(QPointF(x, y), 1.8, 1.8);
				}
			}
			if (name.contains(u"off"_q)) {
				p.setPen(QPen(color, 2., Qt::SolidLine, Qt::RoundCap));
				p.drawLine(QPointF(4, 20), QPointF(20, 4));
			}
		}
		p.end();
		label->setPixmap(pixmap);
		return;
	}
	const auto icon = name.contains(u"filter"_q) || name.contains(u"list"_q)
		? &st::menuIconTagFilter
		: name.contains(u"search"_q) ? &st::menuIconSearch
		: name.contains(u"close"_q) || name.contains(u"clear"_q)
		? &st::menuIconCancel
		: name.contains(u"settings"_q) ? &st::menuIconSettings
		: name.contains(u"fullscreen"_q) || name.contains(u"zoom"_q)
		? &st::menuIconExpand
		: name.contains(u"open"_q) || name.contains(u"website"_q)
		? &st::menuIconLink
		: name.contains(u"mute"_q) || name.contains(u"tone_off"_q)
		? &st::menuIconMute
		: name.contains(u"sound"_q) || name.contains(u"tone"_q)
		? &st::menuIconUnmute
		: &st::menuIconFile;
	auto pixmap = QPixmap(icon->size() * style::DevicePixelRatio());
	pixmap.setDevicePixelRatio(style::DevicePixelRatio());
	pixmap.fill(Qt::transparent);
	{
		auto p = QPainter(&pixmap);
		icon->paint(p, 0, 0, icon->width(), st::windowSubTextFg->c);
		if (const auto tint = label->property("tint"); tint.isValid()) {
			p.setCompositionMode(QPainter::CompositionMode_SourceIn);
			p.fillRect(pixmap.rect(), FromArgb(tint.toLongLong()));
		}
	}
	if (name.contains(u"play"_q) || name.contains(u"pause"_q)) {
		const auto style = QApplication::style();
		pixmap = style->standardIcon(name.contains(u"pause"_q)
			? QStyle::SP_MediaPause
			: QStyle::SP_MediaPlay).pixmap(
				style->pixelMetric(QStyle::PM_SmallIconSize),
				style->pixelMetric(QStyle::PM_SmallIconSize));
		if (const auto tint = label->property("tint"); tint.isValid()) {
			auto p = QPainter(&pixmap);
			p.setCompositionMode(QPainter::CompositionMode_SourceIn);
			p.fillRect(pixmap.rect(), FromArgb(tint.toLongLong()));
		}
	}
	label->setPixmap(pixmap);
}

[[nodiscard]] QWidget *BuildNode(
		const QJsonObject &node,
		QWidget *parent) {
	const auto id = int64(node.value(u"id"_q).toDouble());
	const auto type = node.value(u"type"_q).toString();
	LOG(("PluginViews: build type=%1 id=%2 children=%3").arg(
		type).arg(id).arg(node.value(u"children"_q).toArray().size()));
	if (type == u"progressbar"_q) {
		auto progress = new QProgressBar(parent);
		progress->setRange(0, 0);
		progress->setTextVisible(false);
		ApplyCommon(progress, node);
		return progress;
	}
	if (type == u"scrollview"_q || type == u"horizontalscrollview"_q) {
		auto area = new Ui::ScrollArea(parent);
		const auto children = node.value(u"children"_q).toArray();
		const auto horizontal = (type == u"horizontalscrollview"_q);
		const auto inner = children.isEmpty() ? nullptr : BuildNode(
			children[0].toObject().value(u"view"_q).toObject(), nullptr);
		if (inner) {
			area->setWidget(inner);
			area->setWidgetResizable(!horizontal);
			if (horizontal) {
				inner->adjustSize();
			}
		}
		if (horizontal) {
			area->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
			if (!node.value(u"horizontal_scrollbar"_q).toBool(true)) {
				area->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
			}
		} else {
			area->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
			if (!node.value(u"vertical_scrollbar"_q).toBool(true)) {
				area->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
			}
		}
		ApplyCommon(area, node);
		Widgets()[id] = area;
		return area;
	}
	if (type == u"textview"_q || type == u"edittext"_q) {
		if (type == u"edittext"_q) {
			auto edit = new PluginLineEdit(parent);
			if (const auto limit = node.value(u"max_length"_q); limit.isDouble()) {
				edit->setMaxLength(limit.toInt());
			}
			edit->setText(node.value(u"text"_q).toString());
			edit->setPlaceholderText(node.value(u"hint"_q).toString());
			QObject::connect(edit, &QLineEdit::textChanged, [=](const QString &text) {
				Extera::Plugins::Call(u"text_changed"_q, QJsonObject{
					{ u"id"_q, double(id) },
					{ u"text"_q, text },
				});
			});
			QObject::connect(edit, &QLineEdit::returnPressed, [=] {
				Extera::Plugins::Call(u"view_editor_action"_q, QJsonObject{
					{ u"id"_q, double(id) },
					{ u"action_id"_q, edit->property("ime_options").toInt() & 255 },
				});
			});
			ApplySize(edit, QJsonObject());
			ApplyCommon(edit, node);
			return edit;
		}
		auto label = new ElidingLabel(parent);
		label->setTextFormat(Qt::PlainText);
		label->setSourceText(node.value(u"text"_q).toString());
		label->setElideMode(node.value(u"ellipsize"_q).toString());
		const auto single = node.value(u"single_line"_q).toBool(false);
		label->setWordWrap(!single);
		auto font = label->font();
		const auto size = node.value(u"size"_q);
		if (size.isDouble()) {
			font.setPixelSize(size.toInt());
		}
		font.setBold(node.value(u"bold"_q).toBool(false));
		label->setFont(font);
		const auto color = node.value(u"color"_q);
		if (color.isDouble()) {
			label->setStyleSheet(u"color: %1"_q
				.arg(FromArgb(color.toInteger()).name(QColor::HexArgb)));
		}
		const auto gravity = node.value(u"gravity"_q);
		if (gravity.isDouble()) {
			label->setAlignment(AlignmentFromGravity(gravity.toInt()));
		}
		label->handler = [=] {
			Extera::Plugins::Call(u"view_click"_q, QJsonObject{
				{ u"id"_q, double(id) },
			});
		};
		ApplySize(label, QJsonObject());
		ApplyCommon(label, node);
		return label;
	}
	if (type == u"imageview"_q) {
		auto label = new ImageLabel(parent);
		label->setProperty("scale_type", node.value(u"scale_type"_q).toInt());
		const auto bitmap = node.value(u"bitmap"_q);
		if (bitmap.isDouble()) {
			label->setPixmap(CanvasPixmap(int64(bitmap.toDouble())));
		} else if (node.contains(u"resource"_q)) {
			label->setProperty("resource", node.value(u"resource"_q).toString());
			if (node.contains(u"tint"_q)) {
				label->setProperty("tint", node.value(u"tint"_q).toInteger());
			}
			RefreshResource(label);
		}
		label->setAlignment(Qt::AlignCenter);
		label->handler = [=] {
			Extera::Plugins::Call(u"view_click"_q, QJsonObject{
				{ u"id"_q, double(id) },
			});
		};
		ApplySize(label, QJsonObject());
		ApplyCommon(label, node);
		return label;
	}
	if (type == u"seekbar"_q) {
		auto slider = new QSlider(Qt::Horizontal, parent);
		slider->setRange(0, 10000);
		slider->setValue(int(std::clamp(
			node.value(u"progress"_q).toDouble(), 0., 1.) * 10000.));
		QObject::connect(slider, &QSlider::sliderPressed, [=] {
			Extera::Plugins::Call(u"view_seek_event"_q, QJsonObject{
				{ u"id"_q, double(id) },
				{ u"event"_q, u"pressed"_q },
			});
		});
		QObject::connect(slider, &QSlider::valueChanged, [=](int value) {
			Extera::Plugins::Call(u"view_seek_event"_q, QJsonObject{
				{ u"id"_q, double(id) },
				{ u"event"_q, u"dragged"_q },
				{ u"progress"_q, double(value) / 10000. },
			});
		});
		QObject::connect(slider, &QSlider::sliderReleased, [=] {
			Extera::Plugins::Call(u"view_seek_event"_q, QJsonObject{
				{ u"id"_q, double(id) },
				{ u"event"_q, u"released"_q },
				{ u"progress"_q, double(slider->value()) / 10000. },
			});
		});
		ApplySize(slider, QJsonObject());
		ApplyCommon(slider, node);
		return slider;
	}
	auto widget = new ClickWidget(parent, id, node.value(u"clickable"_q).toBool());
	widget->setAttribute(Qt::WA_TransparentForMouseEvents, false);
	if (type == u"framelayout"_q || type == u"aspectratio"_q) {
		widget->setProperty("aspect_ratio", node.value(u"aspect_ratio"_q).toDouble());
		widget->setProperty("resize_mode", node.value(u"resize_mode"_q).toInt());
		auto layout = (type == u"aspectratio"_q)
			? static_cast<QGridLayout*>(new AspectLayout(widget))
			: new QGridLayout(widget);
		layout->setContentsMargins(0, 0, 0, 0);
		layout->setSpacing(0);
		for (const auto &entry : node.value(u"children"_q).toArray()) {
			AddFrameChild(layout, widget, entry.toObject());
		}
		ApplyCommon(widget, node);
		return widget;
	}
	auto layout = MakeLayout(node);
	const auto frame = type == u"framelayout"_q;
	BuildChildren(node, layout, widget, frame);
	widget->setLayout(layout);
	ApplyCommon(widget, node);
	Widgets()[id] = widget;
	return widget;
}

void RebuildChildren(QWidget *widget, const QJsonObject &payload) {
	const auto frame = qobject_cast<QGridLayout*>(widget->layout()) != nullptr;
	const auto box = qobject_cast<QBoxLayout*>(widget->layout());
	const auto direction = box ? box->direction() : QBoxLayout::TopToBottom;
	const auto children = payload.value(u"children"_q).toArray();
	for (const auto &value : children) {
		const auto view = value.toObject().value(u"view"_q).toObject();
		const auto id = int64(view.value(u"id"_q).toDouble());
		const auto it = Widgets().find(id);
		if (it != Widgets().end() && it->second) {
			it->second->deleteLater();
			Widgets().erase(it);
		}
	}
	delete widget->layout();
	const auto leftovers = widget->findChildren<QWidget*>(
		QString(),
		Qt::FindDirectChildrenOnly);
	for (auto child : leftovers) {
		child->deleteLater();
	}
	if (frame) {
		auto layout = new QGridLayout(widget);
		layout->setContentsMargins(0, 0, 0, 0);
		layout->setSpacing(0);
		for (const auto &value : children) {
			AddFrameChild(layout, widget, value.toObject());
		}
		return;
	}
	auto layout = new QBoxLayout(direction, widget);
	layout->setContentsMargins(0, 0, 0, 0);
	layout->setSpacing(0);
	for (const auto &value : children) {
		AddBoxChild(QJsonObject(), value.toObject(), layout, widget,
			false, layout->count());
	}
}

void RunAnimation(QWidget *widget, const QJsonObject &op) {
	auto group = new QParallelAnimationGroup(widget);
	auto effect = widget->graphicsEffect();
	if (op.contains(u"alpha"_q)) {
		if (!effect || !qobject_cast<QGraphicsOpacityEffect*>(effect)) {
			effect = new QGraphicsOpacityEffect(widget);
			widget->setGraphicsEffect(effect);
		}
		auto fade = new QPropertyAnimation(effect, "opacity", group);
		fade->setDuration(int(op.value(u"duration"_q).toInt()));
		fade->setStartValue(qobject_cast<QGraphicsOpacityEffect*>(effect)->opacity());
		fade->setEndValue(op.value(u"alpha"_q).toDouble());
		fade->setEasingCurve(QEasingCurve(QEasingCurve::OutQuad));
		group->addAnimation(fade);
	}
	if (op.contains(u"tx"_q)) {
		auto shift = new QPropertyAnimation(widget, "pos", group);
		shift->setDuration(int(op.value(u"duration"_q).toInt()));
		shift->setStartValue(widget->pos());
		shift->setEndValue(widget->pos()
			+ QPoint(int(op.value(u"tx"_q).toDouble()), 0));
		shift->setEasingCurve(QEasingCurve(QEasingCurve::OutQuad));
		group->addAnimation(shift);
	}
	if (op.contains(u"ty"_q)) {
		auto shift = new QPropertyAnimation(widget, "pos", group);
		shift->setDuration(int(op.value(u"duration"_q).toInt()));
		shift->setStartValue(widget->pos());
		shift->setEndValue(widget->pos()
			+ QPoint(0, int(op.value(u"ty"_q).toDouble())));
		shift->setEasingCurve(QEasingCurve(QEasingCurve::OutQuad));
		group->addAnimation(shift);
	}
	group->start(QAbstractAnimation::DeleteWhenStopped);
}

void ApplyUpdate(const QJsonObject &payload) {
	const auto id = int64(payload.value(u"id"_q).toDouble());
	LOG(("PluginViews: op=%1 id=%2").arg(
		payload.value(u"op"_q).toString()).arg(id));
	const auto op = payload.value(u"op"_q).toString();
	if (op == u"add_view"_q) {
		const auto parentIt = Widgets().find(
			int64(payload.value(u"parent"_q).toDouble()));
		if (parentIt == Widgets().end() || !parentIt->second) {
			return;
		}
		const auto parentWidget = parentIt->second;
		if (auto layout = qobject_cast<QGridLayout*>(parentWidget->layout())) {
			AddFrameChild(layout, parentWidget.data(), payload);
		} else if (auto layout = qobject_cast<QBoxLayout*>(parentWidget->layout())) {
			const auto index = payload.value(u"index"_q).toInt(layout->count());
			AddBoxChild(QJsonObject(), payload, layout, parentWidget.data(),
				false, std::clamp(index, 0, layout->count()));
		}
		return;
	}
	auto it = Widgets().find(id);
	if (it == Widgets().end() || !it->second) {
		return;
	}
	auto widget = it->second;
	const auto transformEffect = [&] {
		auto effect = dynamic_cast<PressScaleEffect*>(widget->graphicsEffect());
		if (!effect) {
			effect = new PressScaleEffect(widget);
			widget->setGraphicsEffect(effect);
		}
		return effect;
	};
	if (op == u"clickable"_q) {
		if (const auto clickable = dynamic_cast<ClickWidget*>(widget.data())) {
			clickable->setClickable(payload.value(u"value"_q).toBool());
		} else if (const auto label = dynamic_cast<ClickLabel*>(widget.data())) {
			label->setProperty("plugin_clickable", payload.value(u"value"_q).toBool());
			label->updateInput();
		}
	} else if (op == u"long_clickable"_q) {
		Interaction(widget, id)->setLongClick(payload.value(u"value"_q).toBool());
		if (const auto label = dynamic_cast<ClickLabel*>(widget.data())) {
			label->setProperty("plugin_long_clickable", payload.value(u"value"_q).toBool());
			label->updateInput();
		}
	} else if (op == u"clip_to_outline"_q) {
		Interaction(widget, id)->setClip(payload.value(u"value"_q).toBool());
	} else if (op == u"scale_type"_q) {
		widget->setProperty("scale_type", payload.value(u"value"_q).toInt());
		widget->update();
	} else if (op == u"aspect_ratio"_q || op == u"resize_mode"_q) {
		widget->setProperty(op.toUtf8().constData(), payload.value(u"value"_q).toVariant());
		if (const auto layout = widget->layout()) {
			layout->invalidate();
			layout->activate();
		}
	} else if (op == u"visibility"_q) {
		widget->setVisible(payload.value(u"value"_q).toInt() == 0);
	} else if (op == u"press_scale"_q) {
		transformEffect()->setScale(payload.value(u"value"_q).toDouble(1.));
	} else if (op == u"alpha"_q) {
		transformEffect()->setAlpha(payload.value(u"value"_q).toDouble());
	} else if (op == u"scale_x"_q) {
		transformEffect()->setScaleX(payload.value(u"value"_q).toDouble(1.));
	} else if (op == u"scale_y"_q) {
		transformEffect()->setScaleY(payload.value(u"value"_q).toDouble(1.));
	} else if (op == u"rotation"_q) {
		transformEffect()->setRotation(payload.value(u"value"_q).toDouble());
	} else if (op == u"translation_x"_q) {
		widget->move(widget->x() + int(payload.value(u"value"_q).toDouble()), widget->y());
	} else if (op == u"translation_y"_q) {
		widget->move(widget->x(), widget->y() + int(payload.value(u"value"_q).toDouble()));
	} else if (op == u"child_gravity"_q) {
		if (auto layout = widget->layout()) {
			const auto alignment = AlignmentFromGravity(
				payload.value(u"value"_q).toInt());
			for (auto i = 0; i != layout->count(); ++i) {
				layout->itemAt(i)->setAlignment(alignment);
			}
		}
	} else if (op == u"params"_q) {
		ApplySize(widget, payload);
		if (auto layout = widget->layout()) {
			const auto gravity = payload.value(u"gravity"_q);
			if (gravity.isDouble() && layout->count()) {
				layout->itemAt(0)->setAlignment(
					AlignmentFromGravity(gravity.toInt()));
			}
		}
	} else if (op == u"description"_q) {
		widget->setAccessibleDescription(payload.value(u"value"_q).toString());
	} else if (op == u"resource"_q || op == u"tint"_q) {
		if (const auto label = qobject_cast<QLabel*>(widget)) {
			label->setProperty(
				op == u"resource"_q ? "resource" : "tint",
				payload.value(u"value"_q).toVariant());
			RefreshResource(label);
		}
	} else if (op == u"text"_q) {
		if (auto label = dynamic_cast<ElidingLabel*>(widget.data())) {
			label->setSourceText(payload.value(u"value"_q).toString());
		} else if (auto label = qobject_cast<QLabel*>(widget)) {
			label->setText(payload.value(u"value"_q).toString());
		} else if (auto edit = qobject_cast<QLineEdit*>(widget)) {
			edit->setText(payload.value(u"value"_q).toString());
		}
	} else if (op == u"color"_q) {
		widget->setStyleSheet(u"color: %1"_q
			.arg(FromArgb(payload.value(u"value"_q).toInteger())
				.name(QColor::HexArgb)));
	} else if (op == u"size"_q) {
		auto font = widget->font();
		font.setPixelSize(payload.value(u"value"_q).toInt());
		widget->setFont(font);
	} else if (op == u"bold"_q) {
		auto font = widget->font();
		font.setBold(payload.value(u"value"_q).toBool());
		widget->setFont(font);
	} else if (op == u"gravity"_q) {
		if (auto label = qobject_cast<QLabel*>(widget)) {
			label->setAlignment(AlignmentFromGravity(payload.value(u"value"_q).toInt()));
		}
	} else if (op == u"single_line"_q) {
		if (auto label = qobject_cast<QLabel*>(widget)) {
			label->setWordWrap(!payload.value(u"value"_q).toBool());
		}
	} else if (op == u"ellipsize"_q) {
		if (auto label = dynamic_cast<ElidingLabel*>(widget.data())) {
			label->setElideMode(payload.value(u"value"_q).toString());
		}
	} else if (op == u"cursor_color"_q) {
		widget->setProperty("cursor_color", FromArgb(payload.value(u"value"_q).toInteger()));
		widget->update();
	} else if (op == u"cursor_size"_q || op == u"cursor_width"_q || op == u"ime_options"_q) {
		widget->setProperty(op.toUtf8().constData(), payload.value(u"value"_q).toInt());
		widget->update();
	} else if (op == u"hint_color"_q) {
		auto palette = widget->palette();
		palette.setColor(QPalette::PlaceholderText,
			FromArgb(payload.value(u"value"_q).toInteger()));
		widget->setPalette(palette);
	} else if (op == u"input_type"_q) {
		const auto type = payload.value(u"value"_q).toInt() & 15;
		widget->setInputMethodHints((type == 2 || type == 3)
			? Qt::ImhDigitsOnly : Qt::ImhNone);
	} else if (op == u"hint"_q) {
		if (auto edit = qobject_cast<QLineEdit*>(widget)) {
			edit->setPlaceholderText(payload.value(u"value"_q).toString());
		}
	} else if (op == u"max_length"_q) {
		if (auto edit = qobject_cast<QLineEdit*>(widget)) {
			edit->setMaxLength(payload.value(u"value"_q).toInt());
		}
	} else if (op == u"touch_listener"_q) {
		SetTouchListenerEnabled(
			widget,
			id,
			payload.value(u"enabled"_q).toBool());
		if (const auto label = dynamic_cast<ClickLabel*>(widget.data())) {
			label->setProperty("plugin_touch_listener", payload.value(u"enabled"_q).toBool());
			label->updateInput();
		}
	} else if (op == u"seek_progress"_q) {
		if (auto slider = qobject_cast<QSlider*>(widget)) {
			const auto blocker = QSignalBlocker(slider);
			slider->setValue(int(std::clamp(
				payload.value(u"value"_q).toDouble(), 0., 1.) * 10000.));
		}
	} else if (op == u"progress"_q) {
		if (auto progress = qobject_cast<QProgressBar*>(widget)) {
			const auto blocker = QSignalBlocker(progress);
			progress->setRange(0, 100);
			progress->setValue(std::clamp(payload.value(u"value"_q).toInt(), 0, 100));
		}
	} else if (op == u"indeterminate"_q) {
		if (auto progress = qobject_cast<QProgressBar*>(widget)) {
			const auto blocker = QSignalBlocker(progress);
			progress->setRange(0, payload.value(u"value"_q).toBool() ? 0 : 100);
		}
	} else if (op == u"bitmap"_q) {
		if (auto label = qobject_cast<QLabel*>(widget)) {
			label->setPixmap(CanvasPixmap(int64(payload.value(u"value"_q).toDouble())));
		}
	} else if (op == u"bg"_q) {
		widget->setStyleSheet(QString());
		ApplyBackground(widget, payload.value(u"value"_q).toObject());
		const auto interaction = widget->findChild<QObject*>(
			u"oxdesk_view_interaction"_q, Qt::FindDirectChildrenOnly);
		if (interaction) {
			static_cast<ViewInteraction*>(interaction)->setClip(
				widget->property("clip_to_outline").toBool());
		}
	} else if (op == u"padding"_q) {
		const auto padding = payload.value(u"value"_q).toArray();
		if (padding.size() == 4 && widget->layout()) {
			widget->layout()->setContentsMargins(
				padding[0].toInt(), padding[1].toInt(),
				padding[2].toInt(), padding[3].toInt());
		}
	} else if (op == u"orientation"_q) {
		const auto vertical = payload.value(u"value"_q).toInt(0) == 0;
		const auto old = widget->layout();
		auto items = std::vector<QPair<QWidget*, QMargins>>();
		if (old) {
			for (auto i = 0; i != old->count(); ++i) {
				const auto item = old->takeAt(0);
				if (item->widget()) {
					items.emplace_back(item->widget(), item->widget()->contentsMargins());
				}
			}
			delete old;
		}
		auto layout = vertical
			? static_cast<QBoxLayout*>(new QVBoxLayout(widget))
			: static_cast<QBoxLayout*>(new QHBoxLayout(widget));
		layout->setContentsMargins(0, 0, 0, 0);
		layout->setSpacing(0);
		for (auto &[child, margins] : items) {
			layout->addWidget(child);
		}
		widget->setLayout(layout);
	} else if (op == u"children"_q) {
		RebuildChildren(widget, payload);
	} else if (op == u"animate"_q) {
		RunAnimation(widget, payload);
	} else if (op == u"animate_cancel"_q) {
	} else if (op == u"bring_to_front"_q) {
		widget->raise();
	} else if (op == u"scroll_to"_q) {
		if (auto area = qobject_cast<QScrollArea*>(widget)) {
			area->verticalScrollBar()->setValue(payload.value(u"y"_q).toInt());
		}
	}
}

void EnsureMetrics() {
	QMutexLocker lock(&MetricsMutex);
	if (DpScale > 0.) {
		return;
	} else if (QThread::currentThread() != QCoreApplication::instance()->thread()) {
		// Plugins may call ui_metrics() from their own Python threads, and
		// windows and screens can only be read on the main thread. Answer
		// with the scale alone; the main thread fills in the sizes.
		const auto scale = style::ConvertScale(100) / 100.;
		WidthPx = int(360 * scale);
		HeightPx = int(640 * scale);
		crl::on_main([] {
			{
				QMutexLocker lock(&MetricsMutex);
				DpScale = 0.;
			}
			EnsureMetrics();
		});
		DpScale = scale;
		return;
	}
	const auto window = Core::App().activePrimaryWindow();
	const auto screen = QGuiApplication::primaryScreen();
	const auto size = screen ? screen->availableSize() : QSize(1080, 1920);
	const auto usable = window ? window->widget()->size() : size;
	DpScale = style::ConvertScale(100) / 100.;
	WidthPx = std::min(usable.width(), size.width());
	HeightPx = std::min(usable.height(), size.height());
}

void PaintOps(QPainter &p, const QJsonArray &ops) {
	const auto pathFrom = [](const QJsonArray &commands) {
		auto path = QPainterPath();
		for (const auto &command : commands) {
			const auto a = command.toArray();
			if (a.isEmpty()) continue;
			const auto kind = a[0].toString();
			if (kind == u"move"_q && a.size() >= 3) {
				path.moveTo(a[1].toDouble(), a[2].toDouble());
			} else if (kind == u"line"_q && a.size() >= 3) {
				path.lineTo(a[1].toDouble(), a[2].toDouble());
			} else if (kind == u"quad"_q && a.size() >= 5) {
				path.quadTo(a[1].toDouble(), a[2].toDouble(),
					a[3].toDouble(), a[4].toDouble());
			} else if (kind == u"cubic"_q && a.size() >= 7) {
				path.cubicTo(a[1].toDouble(), a[2].toDouble(),
					a[3].toDouble(), a[4].toDouble(),
					a[5].toDouble(), a[6].toDouble());
			} else if (kind == u"close"_q) {
				path.closeSubpath();
			} else if (kind == u"circle"_q && a.size() >= 4) {
				path.addEllipse(QPointF(a[1].toDouble(), a[2].toDouble()),
					a[3].toDouble(), a[3].toDouble());
			} else if (kind == u"rrect"_q && a.size() >= 7) {
				path.addRoundedRect(QRectF(a[1].toDouble(), a[2].toDouble(),
					a[3].toDouble() - a[1].toDouble(),
					a[4].toDouble() - a[2].toDouble()),
					a[5].toDouble(), a[6].toDouble());
			}
		}
		return path;
	};
	auto saved = 0;
	for (const auto &value : ops) {
		const auto op = value.toObject();
		const auto name = op.value(u"op"_q).toString();
		if (name == u"save"_q) {
			p.save();
			++saved;
			continue;
		} else if (name == u"restore"_q) {
			if (saved > 0) { p.restore(); --saved; }
			continue;
		} else if (name == u"translate"_q || name == u"scale"_q
			|| name == u"rotate"_q) {
			const auto a = op.value(u"values"_q).toArray();
			if (name == u"translate"_q && a.size() >= 2) {
				p.translate(a[0].toDouble(), a[1].toDouble());
			} else if (name == u"scale"_q && a.size() >= 2) {
				p.scale(a[0].toDouble(), a[1].toDouble());
			} else if (name == u"rotate"_q && !a.isEmpty()) {
				const auto pivot = a.size() >= 3;
				if (pivot) p.translate(a[1].toDouble(), a[2].toDouble());
				p.rotate(a[0].toDouble());
				if (pivot) p.translate(-a[1].toDouble(), -a[2].toDouble());
			}
			continue;
		} else if (name == u"clip_path"_q) {
			p.setClipPath(pathFrom(op.value(u"path"_q).toArray()), Qt::IntersectClip);
			continue;
		} else if (name == u"clip_rect"_q) {
			const auto a = op.value(u"rect"_q).toArray();
			if (a.size() >= 4) p.setClipRect(QRectF(a[0].toDouble(), a[1].toDouble(),
				a[2].toDouble() - a[0].toDouble(),
				a[3].toDouble() - a[1].toDouble()), Qt::IntersectClip);
			continue;
		}
		const auto paint = op.value(u"paint"_q).toObject();
		auto color = FromArgb(paint.value(u"color"_q).toInteger(0xFF000000));
		color.setAlpha(color.alpha() * paint.value(u"alpha"_q).toInt(255) / 255);
		const auto style = paint.value(u"style"_q).toInt(0);
		QPen pen(color);
		if (style == 1) {
			pen.setWidthF(paint.value(u"stroke_width"_q).toDouble(1.));
			p.setPen(pen);
			p.setBrush(Qt::NoBrush);
		} else {
			p.setPen(Qt::NoPen);
			p.setBrush(color);
		}
		const auto gradient = paint.value(u"gradient"_q).toObject();
		const auto points = gradient.value(u"points"_q).toArray();
		const auto radial = gradient.value(u"radial"_q).toArray();
		const auto colors = gradient.value(u"colors"_q).toArray();
		if (style != 1 && points.size() == 4 && colors.size() >= 2) {
			auto brush = QLinearGradient(points[0].toDouble(), points[1].toDouble(),
				points[2].toDouble(), points[3].toDouble());
			const auto positions = gradient.value(u"positions"_q).toArray();
			for (auto i = 0; i != colors.size(); ++i) {
				brush.setColorAt(positions.size() == colors.size()
					? positions[i].toDouble() : double(i) / double(colors.size() - 1),
					FromArgb(colors[i].toInteger()));
			}
			p.setBrush(brush);
		} else if (style != 1 && radial.size() == 3 && colors.size() >= 2
			&& radial[2].toDouble() > 0) {
			auto brush = QRadialGradient(radial[0].toDouble(),
				radial[1].toDouble(), radial[2].toDouble());
			const auto positions = gradient.value(u"positions"_q).toArray();
			for (auto i = 0; i != colors.size(); ++i) {
				brush.setColorAt(positions.size() == colors.size()
					? positions[i].toDouble() : double(i) / double(colors.size() - 1),
					FromArgb(colors[i].toInteger()));
			}
			p.setBrush(brush);
		}
		if (name == u"rrect"_q) {
			const auto rect = op.value(u"rect"_q).toArray();
			if (rect.size() < 4) continue;
			p.drawRoundedRect(
				QRectF(
					rect[0].toDouble(), rect[1].toDouble(),
					rect[2].toDouble() - rect[0].toDouble(),
					rect[3].toDouble() - rect[1].toDouble()),
				op.value(u"rx"_q).toDouble(),
				op.value(u"ry"_q).toDouble());
		} else if (name == u"rect"_q) {
			const auto rect = op.value(u"rect"_q).toArray();
			if (rect.size() < 4) continue;
			p.drawRect(QRectF(
				rect[0].toDouble(), rect[1].toDouble(),
				rect[2].toDouble() - rect[0].toDouble(),
				rect[3].toDouble() - rect[1].toDouble()));
		} else if (name == u"circle"_q) {
			p.drawEllipse(
				QPointF(op.value(u"cx"_q).toDouble(), op.value(u"cy"_q).toDouble()),
				op.value(u"radius"_q).toDouble(),
				op.value(u"radius"_q).toDouble());
		} else if (name == u"image"_q) {
			const auto data = QByteArray::fromBase64(op.value(u"data"_q).toString().toLatin1());
			const auto image = QImage::fromData(data, "PNG");
			if (!image.isNull()) p.drawImage(QPointF(0, 0), image);
		} else if (name == u"line"_q) {
			if (style != 1) p.setPen(pen);
			const auto from = op.value(u"from"_q).toArray();
			const auto to = op.value(u"to"_q).toArray();
			if (from.size() < 2 || to.size() < 2) continue;
			p.drawLine(
				QPointF(from[0].toDouble(), from[1].toDouble()),
				QPointF(to[0].toDouble(), to[1].toDouble()));
		} else if (name == u"arc"_q) {
			const auto rect = op.value(u"rect"_q).toArray();
			if (rect.size() < 4) continue;
			p.drawArc(
				QRectF(
					rect[0].toDouble(), rect[1].toDouble(),
					rect[2].toDouble() - rect[0].toDouble(),
					rect[3].toDouble() - rect[1].toDouble()),
				int(op.value(u"start"_q).toDouble() * 16.),
				int(op.value(u"sweep"_q).toDouble() * 16.));
		} else if (name == u"path"_q) {
			p.drawPath(pathFrom(op.value(u"path"_q).toArray()));
		} else if (name == u"text"_q) {
			auto font = QGuiApplication::font();
			font.setPixelSize(int(paint.value(u"text_size"_q).toDouble(16.)));
			font.setBold(paint.value(u"bold"_q).toBool(false));
			p.setFont(font);
			p.setPen(color);
			const auto text = op.value(u"text"_q).toString();
			const auto x = op.value(u"x"_q).toDouble();
			const auto y = op.value(u"y"_q).toDouble();
			const auto align = paint.value(u"text_align"_q).toInt(0);
			const auto width = QFontMetricsF(font).horizontalAdvance(text);
			auto point = QPointF(x, y);
			if (align == 1) {
				point.setX(x - width / 2.);
			} else if (align == 2) {
				point.setX(x - width);
			}
			p.drawText(point, text);
		} else if (name == u"bitmap"_q) {
			QMutexLocker lock(&CanvasMutex);
			const auto id = op.value(u"bitmap"_q).toInteger();
			const auto decoded = DecodedBitmaps().find(id);
			const auto it = Canvases().find(id);
			const auto image = (decoded != DecodedBitmaps().end())
				? &decoded->second
				: (it != Canvases().end() ? &it->second : nullptr);
			if (image) {
				const auto rect = op.value(u"rect"_q).toArray();
				if (rect.size() == 4) {
					p.drawImage(QRectF(rect[0].toDouble(), rect[1].toDouble(),
						rect[2].toDouble() - rect[0].toDouble(),
						rect[3].toDouble() - rect[1].toDouble()), *image);
				} else {
					p.drawImage(QPointF(op.value(u"x"_q).toDouble(),
						op.value(u"y"_q).toDouble()), *image);
				}
			}
		}
	}
	while (saved-- > 0) p.restore();
}

[[nodiscard]] int64 ColorByName(const QString &name) {
	const auto mapped = (name == u"windowFg"_q)
		? st::windowFg
		: (name == u"windowSubFg"_q)
		? st::windowSubTextFg
		: (name == u"windowActiveTextFg"_q)
		? st::windowActiveTextFg
		: (name == u"windowBg"_q)
		? st::windowBg
		: st::windowFg;
	const auto c = mapped->c;
	return int64((uint32(c.alpha()) << 24)
		| (uint32(c.red()) << 16)
		| (uint32(c.green()) << 8)
		| uint32(c.blue()));
}

} // namespace

QWidget *CreateInlineView(const QJsonObject &node, QWidget *parent) {
	return BuildNode(node, parent);
}

void ShowSheet(const QString &payload) {
	const auto data = QJsonDocument::fromJson(payload.toUtf8()).object();
	const auto id = int64(data.value(u"id"_q).toDouble());
	const auto rootJson = data.value(u"root"_q).toObject();
	crl::on_main([=] {
		const auto controller = ActiveController();
		if (!controller) {
			return;
		}
		EnsureMetrics();
		auto root = BuildNode(rootJson, nullptr);
		if (!root) {
			return;
		}
		Sheets()[id].root = root;
		const auto width = SheetWidth();
		controller->show(Box([=](not_null<Ui::GenericBox*> box) {
			box->setNoContentMargin(true);
			box->setWidth(width);
			auto holder = object_ptr<SheetHolder>(new SheetHolder(box));
			const auto holderRaw = holder.data();
			holderRaw->setContent(root);
			holderRaw->setViewportHeight(std::max(120,
				box->window()->height()
				* std::clamp(Int(u"plugins_window_height_percent"_q), 40, 100) / 100));
			box->addRow(std::move(holder), QMargins());
			auto gripRow = object_ptr<Ui::FixedHeightWidget>(box, style::ConvertScale(28));
			const auto gripParent = gripRow.data();
			const auto grip = new SheetResizeGrip(gripParent, box, holderRaw);
			gripParent->sizeValue() | rpl::on_next([=](QSize size) {
				grip->setGeometry(size.width() - style::ConvertScale(36), 0,
					style::ConvertScale(36), size.height());
			}, gripParent->lifetime());
			box->addRow(std::move(gripRow), QMargins());
			Extera::Config::Instance().intChanges(u"plugins_window_width_percent"_q)
			| rpl::on_next([=](int) {
				box->setWidth(SheetWidth());
			}, holderRaw->lifetime());
			Extera::Config::Instance().intChanges(u"plugins_window_height_percent"_q)
			| rpl::on_next([=](int value) {
				holderRaw->setViewportHeight(std::max(120,
					box->window()->height() * std::clamp(value, 40, 100) / 100));
			}, holderRaw->lifetime());
			Sheets()[id].holder = holderRaw;
			Sheets()[id].close = crl::guard(holderRaw, [=] {
				box->closeBox();
			});
			QObject::connect(holderRaw, &QObject::destroyed, [=] {
				LOG(("PluginViews: sheet holder destroyed id=%1").arg(id));
				Extera::Plugins::Call(u"event"_q, QJsonObject{
					{ u"type"_q, u"sheet_closed"_q },
					{ u"id"_q, double(id) },
				});
				Sheets().erase(id);
			});
			for (const auto delay : { 100, 1000, 4000 }) {
				QTimer::singleShot(delay, crl::guard(holderRaw, [=] {
					LOG(("PluginViews: sheet check id=%1 delay=%2"
						" holder=%3x%4 pos=%5,%6 visible=%7 root=%8x%9"
						" window=%10x%11").arg(
							id
						).arg(delay
						).arg(holderRaw->width()
						).arg(holderRaw->height()
						).arg(holderRaw->x()
						).arg(holderRaw->y()
						).arg(holderRaw->isVisible()
						).arg(root->width()
						).arg(root->height()
						).arg(holderRaw->window()->width()
						).arg(holderRaw->window()->height()));
				}));
			}
		}));
	});
}

void Update(const QString &payload) {
	const auto data = QJsonDocument::fromJson(payload.toUtf8()).object();
	crl::on_main([=] {
		ApplyUpdate(data);
		for (auto &pair : Sheets()) {
			if (pair.second.holder && pair.second.root) {
				pair.second.holder->remeasure();
			}
		}
	});
}

void DismissSheet(int64 id) {
	crl::on_main([=] {
		const auto it = Sheets().find(id);
		if (it != Sheets().end() && it->second.close) {
			it->second.close();
		}
		Sheets().erase(id);
		for (auto wit = Widgets().begin(); wit != Widgets().end(); ) {
			if (!wit->second) {
				wit = Widgets().erase(wit);
			} else {
				++wit;
			}
		}
	});
}

void RenderCanvas(int64 id, QSize size, const QString &ops) {
	const auto width = size.width();
	const auto height = size.height();
	if (width <= 0 || height <= 0) {
		return;
	}
	const auto ratio = style::DevicePixelRatio();
	if (qint64(width) * height * ratio * ratio > qint64(16) * 1024 * 1024) {
		return;
	}
	auto image = QImage(width * ratio, height * ratio,
		QImage::Format_ARGB32_Premultiplied);
	if (image.isNull()) {
		return;
	}
	image.setDevicePixelRatio(ratio);
	image.fill(Qt::transparent);
	{
		QPainter p(&image);
		p.setRenderHint(QPainter::Antialiasing);
		p.setRenderHint(QPainter::SmoothPixmapTransform);
		PaintOps(p, QJsonDocument::fromJson(ops.toUtf8()).array());
	}
	QMutexLocker lock(&CanvasMutex);
	Canvases()[id] = std::move(image);
	if (Canvases().size() > 128) {
		Canvases().erase(Canvases().begin());
	}
}

QSize DecodeBitmap(int64 id, const QByteArray &data, int sample) {
	if (data.size() > qint64(8) * 1024 * 1024) {
		return {};
	}
	auto buffer = QBuffer();
	buffer.setData(data);
	buffer.open(QIODevice::ReadOnly);
	auto reader = QImageReader(&buffer);
	const auto size = reader.size();
	if (!size.isValid() || qint64(size.width()) * size.height() > qint64(16) * 1024 * 1024) {
		return {};
	}
	if (sample > 1) {
		reader.setScaledSize(QSize(
			std::max(1, size.width() / sample),
			std::max(1, size.height() / sample)));
	}
	auto image = reader.read();
	if (image.isNull()) {
		return {};
	}
	const auto result = image.size();
	QMutexLocker lock(&CanvasMutex);
	const auto previous = DecodedBitmaps().find(id);
	if (previous != DecodedBitmaps().end()) {
		DecodedBitmapBytes -= previous->second.sizeInBytes();
	}
	DecodedBitmapBytes += image.sizeInBytes();
	DecodedBitmaps()[id] = std::move(image);
	while (DecodedBitmapBytes > qint64(128) * 1024 * 1024 && DecodedBitmaps().size() > 1) {
		DecodedBitmapBytes -= DecodedBitmaps().begin()->second.sizeInBytes();
		DecodedBitmaps().erase(DecodedBitmaps().begin());
	}
	return result;
}

double MeasureText(const QString &text, int sizePx, bool bold) {
	auto font = QGuiApplication::font();
	font.setPixelSize(std::max(1, sizePx));
	font.setBold(bold);
	return QFontMetricsF(font).horizontalAdvance(text);
}

QString UiMetrics() {
	EnsureMetrics();
	QJsonObject data;
	{
		QMutexLocker lock(&MetricsMutex);
		data = QJsonObject{
			{ u"dp"_q, DpScale },
			{ u"width"_q, SheetWidth() },
			{ u"height"_q, HeightPx },
		};
	}
	return QJsonDocument(data).toJson(QJsonDocument::Compact);
}

int64 ThemeColor(const QString &name) {
	return ColorByName(name);
}

} // namespace Extera::Views
