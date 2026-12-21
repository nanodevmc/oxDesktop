#pragma once

#include <QtCore/QSize>

class QWidget;
class QJsonObject;

namespace Extera::Views {

void ShowSheet(const QString &payload);
QWidget *CreateInlineView(const QJsonObject &node, QWidget *parent);
void Update(const QString &payload);
void DismissSheet(int64 id);
void RenderCanvas(int64 id, QSize size, const QString &ops);
QSize DecodeBitmap(int64 id, const QByteArray &data, int sample);
double MeasureText(const QString &text, int sizePx, bool bold);
QString UiMetrics();
int64 ThemeColor(const QString &name);

} // namespace Extera::Views
