#pragma once

class PeerData;

namespace Ui {
class RpWidget;
} // namespace Ui

namespace Window {
class SessionController;
} // namespace Window

namespace Extera {

void StartCompanionCache();
[[nodiscard]] bool HasBadgeCompanion(PeerData *peer);
void SetupBadgeCompanionCard(
	Ui::RpWidget *widget,
	Window::SessionController *controller,
	PeerData *peer);
void ShowBadgeCompanion(Window::SessionController *controller, PeerData *peer);
void ShowCompanionSettings(Window::SessionController *controller);

} // namespace Extera
