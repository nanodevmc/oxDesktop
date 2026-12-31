#pragma once

namespace Ui {
class VerticalLayout;
} // namespace Ui

namespace Extera::Navigation {

void ApplyMenuLayout(
		not_null<Ui::VerticalLayout*> menu);
void FillSettings(not_null<Ui::VerticalLayout*> container);

} // namespace Extera::Navigation
