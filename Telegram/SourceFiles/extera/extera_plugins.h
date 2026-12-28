#pragma once

#include "ui/text/text_entity.h"

#include <QtCore/QByteArray>
#include <QtCore/QJsonValue>
#include <QtCore/QJsonObject>
#include <QtGui/QColor>
#include <optional>
#include <vector>

class History;
class HistoryItem;
class PeerData;

namespace Extera::Plugins {

enum class SendStrategy {
	Default,
	Cancel,
	Modify,
};

struct SendResult {
	SendStrategy strategy = SendStrategy::Default;
	QString text;
	EntitiesInText entities;
	bool quote = false;
};

struct MenuItem {
	QString id;
	QString text;
};

void Start();
void Shutdown();
[[nodiscard]] int ExportableCount();
int ExportAll(const QString &folder);
int RunIsolatedWorker();

[[nodiscard]] bool Available();
[[nodiscard]] bool Started();
[[nodiscard]] QString RuntimeError();

QJsonValue Call(
	const QString &method,
	const QJsonObject &args = QJsonObject());

[[nodiscard]] bool Bypassing();
[[nodiscard]] SendResult OnSendMessage(
	not_null<History*> history,
	const QString &text,
	int64 replyTo);

[[nodiscard]] std::vector<MenuItem> MenuItems(const QString &type);
void ClickMenuItem(const QString &id, QJsonObject context);

// Rows plugins add to a desktop info table through Android table hooks
// (StarGiftSheet.set -> TableView.addRow). Empty when no plugin is active.
struct TableRow {
	QString label;
	QString value;
	QString button;
	QString token;
};
[[nodiscard]] std::vector<TableRow> CollectTableRows(
	const QString &screen,
	const QJsonObject &args);
void ClickTableRow(const QString &token);
[[nodiscard]] QJsonObject ProfileRowStyle(int64 dialog, int position);

void NotifyNewMessage(not_null<HistoryItem*> item);
void NotifyAppEvent(const QString &name);
void NotifyChatScreen(int64 dialog);
void NotifyProfileScreen(int64 dialog, bool open);
[[nodiscard]] QByteArray TransformPluginData(
	const QString &type,
	int64 dialog,
	const QByteArray &data);
[[nodiscard]] QJsonObject NotifyGiftAction(
	int64 dialog,
	const QJsonObject &action);
QJsonObject NotifyChatInput(int64 dialog, const QString &method, const QString &phase, const QString &text = QString());
[[nodiscard]] bool InterceptLocalUrl(const QString &url);

[[nodiscard]] int64 DialogId(not_null<PeerData*> peer);
[[nodiscard]] bool IsTrustedSource(not_null<PeerData*> peer);

[[nodiscard]] rpl::producer<> listChanges();
[[nodiscard]] QJsonObject SdkStatus();
[[nodiscard]] rpl::producer<> sdkChanges();
[[nodiscard]] rpl::producer<QString> settingsChanges();
void notifyListChanged();

struct UiOverride {
	QString shape;
	float64 widthScale = 1.0;
	float64 heightScale = 1.0;
	float64 cornerRadius = -1.0;
	std::optional<QColor> bgColor;
	std::optional<QColor> borderColor;
	float64 borderWidth = -1.0;
	int alpha = -1;
	bool visible = true;
};

void SetUiOverride(
	const QString &pluginId,
	const QString &target,
	const UiOverride &props);
struct UiOverrideSelector {
	QString pluginId;
	QString target;
};

void ClearUiOverrides(const UiOverrideSelector &selector);
[[nodiscard]] std::optional<UiOverride> GetUiOverride(const QString &target);

} // namespace Extera::Plugins
