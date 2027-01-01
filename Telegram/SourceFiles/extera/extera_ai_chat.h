#pragma once

#include "base/basic_types.h"

#include <QtCore/QByteArray>
#include <QtCore/QString>

namespace Window {
class SessionController;
} // namespace Window

namespace Ui {
class VerticalLayout;
} // namespace Ui

namespace Extera {
void SetAiProvider(int provider);

void ShowAiChat(not_null<Window::SessionController*> controller);
<<<<<<< HEAD
=======
void FillAiChat(
	not_null<Ui::VerticalLayout*> container,
	not_null<Window::SessionController*> controller);
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
void ShowModelBox(not_null<Window::SessionController*> controller);
void ShowKeyBox(not_null<Window::SessionController*> controller);
void TestAiConnection(
	not_null<Window::SessionController*> controller,
	bool openKeyBoxIfMissing = true);
void SendPrompt(
	const QString &prompt,
	const QByteArray &pngBytes,
	Fn<void(QString text, QString error)> done);

} // namespace Extera
