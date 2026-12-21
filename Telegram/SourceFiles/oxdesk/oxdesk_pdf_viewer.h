#pragma once

#include <QtCore/QString>

namespace Window {
class SessionController;
} // namespace Window

namespace Extera::PdfViewer {

[[nodiscard]] bool Supported();
struct Document {
	QString path;
	QString title;
};

void Show(
	not_null<Window::SessionController*> controller,
	Document document);

} // namespace Extera::PdfViewer
