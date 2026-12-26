#include "oxdesk/oxdesk_portable_settings.h"

#include <QtCore/QJsonDocument>

namespace Extera {
namespace {

// Only explicitly portable preferences belong in a file users may share.
struct PortableOption {
	QString key;
	int min = 0;
	int max = 0;
	int step = 1;

	[[nodiscard]] bool accepts(const QJsonValue &value) const {
		if (key == QStringLiteral("video_seek_step")) {
			if (!value.isDouble()) {
				return false;
			}
			const auto seconds = value.toInt();
			return seconds == 5 || seconds == 10 || seconds == 15 || seconds == 30;
		}
		if (!max) {
			return value.isBool();
		}
		if (!value.isDouble()) {
			return false;
		}
		const auto number = value.toInt(-2);
		return number >= min && number <= max && (number - min) % step == 0;
	}
};

[[nodiscard]] const auto &PortableOptions() {
	static const PortableOption result[] = {
		{ QStringLiteral("disable_number_rounding") },
		{ QStringLiteral("time_with_seconds") },
		{ QStringLiteral("filter_zalgo") },
		{ QStringLiteral("relative_last_seen") },
		{ QStringLiteral("lastseen_local") },
		{ QStringLiteral("monet_colors") },
		{ QStringLiteral("monet_theme_accent") },
		{ QStringLiteral("monet_image_enabled") },
		{ QStringLiteral("monet_image_seed"), -1, 0xFFFFFF },
		{ QStringLiteral("hide_archive") },
		{ QStringLiteral("avatar_corners"), 0, 28 },
		{ QStringLiteral("single_corner_radius") },
		{ QStringLiteral("hide_status") },
		{ QStringLiteral("hide_stories") },
		{ QStringLiteral("sender_mini_avatars") },
		{ QStringLiteral("folder_title_style"), 0, 2 },
		{ QStringLiteral("folder_counter"), 0, 1 },
		{ QStringLiteral("folder_unmuted_only") },
		{ QStringLiteral("hide_all_chats") },
		{ QStringLiteral("feed_in_menu") },
		{ QStringLiteral("feed_wide_posts") },
		{ QStringLiteral("wide_posts_group") },
		{ QStringLiteral("feed_unread_counter") },
		{ QStringLiteral("ox_md3_chats") },
		{ QStringLiteral("ox_md3_glow") },
		{ QStringLiteral("md3_glass_media") },
		{ QStringLiteral("md3_glass_profiles") },
		{ QStringLiteral("md3_glass_headers") },
		{ QStringLiteral("md3_glass_player") },
		{ QStringLiteral("md3_expressive_cards") },
		{ QStringLiteral("md3_settings_catalog") },
		{ QStringLiteral("md3_chat_list") },
		{ QStringLiteral("md3_profile_gifts") },
		{ QStringLiteral("md3_menus_media") },
		{ QStringLiteral("rounded_menu_panels") },
		{ QStringLiteral("rounded_panel_radius"), 0, 100 },
		{ QStringLiteral("menu_item_separators") },
		{ QStringLiteral("sticker_size"), 4, 20 },
		{ QStringLiteral("sticker_time"), 0, 2 },
		{ QStringLiteral("unlimited_recent_stickers") },
		{ QStringLiteral("hide_reactions_private") },
		{ QStringLiteral("hide_reactions_groups") },
		{ QStringLiteral("hide_reactions_channels") },
		{ QStringLiteral("double_click_incoming"), 0, 5 },
		{ QStringLiteral("double_click_outgoing"), 0, 5 },
		{ QStringLiteral("disable_greeting_sticker") },
		{ QStringLiteral("disable_markdown") },
		{ QStringLiteral("comma_after_mention") },
		{ QStringLiteral("hide_copy_toast") },
		{ QStringLiteral("chars_counter") },
		{ QStringLiteral("select_service") },
		{ QStringLiteral("name_accent") },
		{ QStringLiteral("inline_math") },
		{ QStringLiteral("remove_message_tail") },
		{ QStringLiteral("edited_icon") },
		{ QStringLiteral("online_indicator") },
		{ QStringLiteral("forward_count") },
		{ QStringLiteral("hide_share_button") },
		{ QStringLiteral("menu_copy_photo") },
		{ QStringLiteral("menu_save") },
		{ QStringLiteral("menu_repeat") },
		{ QStringLiteral("menu_quick_row") },
		{ QStringLiteral("menu_history") },
		{ QStringLiteral("menu_details") },
		{ QStringLiteral("menu_clean_link") },
		{ QStringLiteral("show_report_button") },
		{ QStringLiteral("video_seek_step") },
		{ QStringLiteral("pause_on_minimize_video") },
		{ QStringLiteral("pause_on_minimize_voice") },
		{ QStringLiteral("pause_on_minimize_round") },
		{ QStringLiteral("md3_switches") },
		{ QStringLiteral("md3_motion") },
		{ QStringLiteral("md3_sliders") },
		{ QStringLiteral("material_design") },
		{ QStringLiteral("custom_chat_themes") },
		{ QStringLiteral("bottom_button"), 0, 2 },
		{ QStringLiteral("wide_posts") },
		{ QStringLiteral("mini_player_always_on_top") },
		{ QStringLiteral("mini_player_compact") },
		{ QStringLiteral("gapless_playback") },
		{ QStringLiteral("lyrics_quote_card") },
		{ QStringLiteral("hud_quick_switcher") },
		{ QStringLiteral("audio_looper_enabled") },
		{ QStringLiteral("pitch_preserved_speed") },
		{ QStringLiteral("deleted_opacity"), 0, 80, 10 },
		{ QStringLiteral("amoled_pure_black") },
	};
	return result;
}

} // namespace

QJsonObject SelectPortableSettings(const QJsonObject &values) {
    auto result = QJsonObject();
    for (const auto &option : PortableOptions()) {
        const auto value = values.value(option.key);
        if (option.accepts(value)) {
            result.insert(option.key, value);
        }
    }
    return result;
}

[[nodiscard]] QJsonObject ReadPortableSettings(const QByteArray &data) {
	if (data.size() > kMaxPortableSettingsBytes) {
		return {};
	}
	const auto root = QJsonDocument::fromJson(data).object();
	auto values = root;
	if (root.contains(QStringLiteral("format"))) {
		if (root.value(QStringLiteral("format")).toString() != QStringLiteral("oxDesktop-settings")
			|| root.value(QStringLiteral("version")).toInt() != 1) {
			return {};
		}
		values = root.value(QStringLiteral("settings")).toObject();
	}
	auto result = QJsonObject();
	for (const auto &option : PortableOptions()) {
		const auto value = values.value(option.key);
		if (!value.isUndefined()) {
			if (!option.accepts(value)) {
				return {};
			}
			result.insert(option.key, value);
		}
	}
	return result;
}

} // namespace Extera
