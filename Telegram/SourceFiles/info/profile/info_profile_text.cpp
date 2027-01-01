/*
This file is part of Telegram Desktop,
the official desktop application for the Telegram messaging service.

For license and copyright information please follow this link:
https://github.com/telegramdesktop/tdesktop/blob/master/LEGAL
*/
#include "info/profile/info_profile_text.h"

#include <rpl/combine.h>
#include <rpl/map.h>
#include <rpl/range.h>
#include <rpl/after_next.h>
#include "ui/widgets/labels.h"
#include "ui/wrap/slide_wrap.h"
#include "ui/wrap/vertical_layout.h"

#include "styles/style_boxes.h"
#include "styles/style_info.h"

namespace Info {
namespace Profile {

TextWithLabel CreateTextWithLabel(
		QWidget *parent,
		rpl::producer<TextWithEntities> &&label,
		rpl::producer<TextWithEntities> &&text,
		const style::FlatLabel &labelSt,
		const style::FlatLabel &textSt,
		const style::margins &padding,
		const style::PopupMenu &stMenu,
		rpl::producer<bool> shown) {
	auto result = object_ptr<Ui::SlideWrap<Ui::VerticalLayout>>(
		parent,
		object_ptr<Ui::VerticalLayout>(parent),
		padding);
	result->setDuration(st::infoSlideDuration);
	auto layout = result->entity();
	result->toggleOn(rpl::combine(
		rpl::duplicate(text) | rpl::map([](const TextWithEntities &value) {
			return !value.text.isEmpty();
		}),
		shown ? std::move(shown) : rpl::single(true)
	) | rpl::map([](bool hasText, bool enabled) {
		return hasText && enabled;
	}));
	const auto labeled = layout->add(object_ptr<Ui::FlatLabel>(
		layout,
		rpl::duplicate(text),
		textSt,
		stMenu));
	std::move(text) | rpl::on_next([=] {
		labeled->resizeToWidth(layout->widthNoMargins());
	}, labeled->lifetime());
	labeled->setSelectable(true);
	layout->add(Ui::CreateSkipWidget(layout, st::infoLabelSkip));
	const auto subtext = layout->add(object_ptr<Ui::FlatLabel>(
		layout,
		std::move(
			label
		) | rpl::after_next([=] {
			layout->resizeToWidth(layout->widthNoMargins());
		}),
		labelSt));
	result->finishAnimating();
	return { std::move(result), labeled, subtext };
}

} // namespace Profile
} // namespace Info
