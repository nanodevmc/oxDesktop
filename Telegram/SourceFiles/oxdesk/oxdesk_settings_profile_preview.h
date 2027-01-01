#pragma once

namespace Ui { class VerticalLayout; }
namespace Window { class SessionController; }

namespace Settings {

void AddProfileSettingsPreview(
	not_null<Ui::VerticalLayout*> parent,
	not_null<Window::SessionController*> controller);

} // namespace Settings
