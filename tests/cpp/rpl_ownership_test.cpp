#include <cstdio>
#include <functional>
#include <memory>
#include <utility>
#include <vector>

#include <rpl/rpl.h>

namespace base::assertion {

void log(const char *message, const char *file, int line) {
	std::fprintf(stderr, "%s:%d: %s\n", file, line, message);
}

} // namespace base::assertion

namespace {

rpl::producer<int> MakeValue(
		const std::shared_ptr<int> &offset,
		const rpl::event_stream<int> &updates) {
	return rpl::single(*offset) | rpl::then(
		updates.events() | rpl::map([offset](int value) {
			return value + *offset;
		}));
}

} // namespace

int main() {
	auto weak = std::weak_ptr<int>();
	{
		auto updates = rpl::event_stream<int>();
		auto offset = std::make_shared<int>(7);
		weak = offset;
		auto producer = MakeValue(offset, updates);
		offset.reset();
		{
			auto copy = producer;
			auto values = std::vector<int>();
			auto subscription = std::move(copy).start(
				[&](int value) { values.push_back(value); },
				[](rpl::no_error) {},
				[] {});
			updates.fire(5);
			if (values != std::vector<int>{ 7, 12 } || weak.expired()) {
				return 1;
			}
		}
		auto values = std::vector<int>();
		auto subscription = std::move(producer).start(
			[&](int value) { values.push_back(value); },
			[](rpl::no_error) {},
			[] {});
		updates.fire(2);
		if (values != std::vector<int>{ 7, 9 }) {
			return 2;
		}
	}
	if (!weak.expired()) {
		return 3;
	}
	{
		auto updates = rpl::event_stream<int>();
		auto offset = std::make_shared<int>(11);
		weak = offset;
		auto producer = MakeValue(offset, updates);
		offset.reset();
		auto dialog = std::function<void()>([producer]() mutable {
			auto subscription = std::move(producer).start(
				[](int) {},
				[](rpl::no_error) {},
				[] {});
		});
		auto copy = dialog;
		dialog = nullptr;
		if (weak.expired()) {
			return 4;
		}
		copy();
		copy = nullptr;
	}
	return weak.expired() ? 0 : 5;
}
