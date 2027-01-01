#include "oxdesk/oxdesk_settings_profile_preview.h"

#include "data/data_user.h"
#include "info/info_controller.h"
#include "info/info_memento.h"
#include "info/info_wrap_widget.h"
#include "main/main_session.h"
#include "styles/style_info.h"
#include "ui/wrap/padding_wrap.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"

namespace Settings {

void AddProfileSettingsPreview(
		not_null<Ui::VerticalLayout*> parent,
		not_null<Window::SessionController*> controller) {
	const auto frame = parent->add(object_ptr<Ui::FixedHeightWidget>(
		parent, st::infoSettingsDesiredWidth));
	auto memento = Info::Memento(controller->session().user());
	const auto profile = Ui::CreateChild<Info::WrapWidget>(
		frame, controller, Info::Wrap::Layer, &memento);
	profile->setAttribute(Qt::WA_TransparentForMouseEvents);
	frame->sizeValue() | rpl::on_next([=](QSize size) {
		if (!size.isEmpty()) {
			profile->updateGeometry(QRect(QPoint(), size), false, false, 0, size.height());
		}
	}, profile->lifetime());
	profile->showFast();
}

} // namespace Settings
