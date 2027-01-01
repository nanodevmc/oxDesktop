#pragma once

namespace Ui {
class VerticalLayout;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Extera::Plugins {

void ShowPluginCatalog(
	not_null<Window::SessionController*> controller);
void FillPluginCatalog(
	not_null<Ui::VerticalLayout*> container,
	not_null<Window::SessionController*> controller);
void FillPluginRepository(
	not_null<Ui::VerticalLayout*> container,
	not_null<Window::SessionController*> controller);

} // namespace Extera::Plugins
