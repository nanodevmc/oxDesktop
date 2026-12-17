#pragma once

class PeerData;

namespace Ui {
class RpWidget;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Extera {

[[nodiscard]] bool HasBadgeCompanion(PeerData *peer);
[[nodiscard]] Ui::RpWidget *CreateBadgeCompanion(
	Ui::RpWidget *parent,
	Window::SessionController *controller,
	PeerData *peer);
void ShowBadgeCompanion(Window::SessionController *controller, PeerData *peer);
void ShowCompanionSettings(Window::SessionController *controller);

} // namespace Extera
