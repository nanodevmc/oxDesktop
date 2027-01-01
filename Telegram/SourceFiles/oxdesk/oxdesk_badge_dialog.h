#pragma once

#include "base/basic_types.h"

#include <QtCore/QString>

class PeerData;

namespace Window {
class SessionController;
} // namespace Window

namespace Extera {

void ShowBadgeProfileDialog(
	not_null<Window::SessionController*> controller,
	not_null<PeerData*> peer,
	const QString &description);

} // namespace Extera
