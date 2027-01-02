#include "oxdesk/oxdesk_config.h"
#include "oxdesk/oxdesk_portable_settings.h"
#include "storage/extera_private_storage.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonArray>
#include <QtCore/QFile>
#include <QtCore/QSaveFile>
#include <QtCore/QFileInfo>
#include <QtCore/QDir>
#include <QtWidgets/QApplication>
#include <QtWidgets/QLineEdit>
#include <QtWidgets/QPlainTextEdit>
#include <QtWidgets/QTextEdit>

#include "logs.h"

#include <optional>

namespace Extera {
namespace {

constexpr auto kSaveDelay = crl::time(1000);

bool IsPrivateAiKey(const QString &key) {
	if (key == u"ai_chat_key"_q) {
		return true;
	}
	for (auto provider = 0; provider != 6; ++provider) {
		if (key == u"ai_chat_provider_%1_key"_q.arg(provider)) {
			return true;
		}
	}
	return false;
}

bool WritePrivateKeys(
		const Config::PrivateRead &read,
		const Config::PrivateWrite &write,
		const QJsonObject &keys) {
	const auto bytes = QJsonDocument(keys).toJson(QJsonDocument::Compact);
	if (!write(bytes)) {
		return false;
	}
	const auto verified = read();
	return verified.state == Storage::ExteraPrivateValue::State::Read
		&& verified.bytes == bytes;
}

void PreservePrivateKey(QJsonObject &keys, const QString &name, const QJsonValue &value) {
	if (!value.isString() || value.toString().isEmpty() || keys.value(name) == value) {
		return;
	}
	auto recovery = keys.value(u"_recovery"_q).toArray();
	const auto entry = QJsonObject{ { u"name"_q, name }, { u"value"_q, value } };
	if (!recovery.contains(entry)) {
		recovery.append(entry);
		keys.insert(u"_recovery"_q, recovery);
	}
}


[[nodiscard]] const QJsonObject &Defaults() {
	static const auto result = QJsonObject{
		{ u"translate_button"_q, true },
		{ u"translate_chats"_q, false },
		{ u"translate_provider"_q, 0 },
		{ u"ocr_enabled"_q, true },
		{ u"ocr_show_button"_q, true },
		{ u"translate_target"_q, QString() },
		{ u"translate_follow_app"_q, false },
		{ u"translate_skip"_q, QString() },
		{ u"disable_number_rounding"_q, false },
		{ u"time_with_seconds"_q, true },
		{ u"filter_zalgo"_q, true },
		{ u"download_boost"_q, 0 },
		{ u"upload_boost"_q, false },
		{ u"relative_last_seen"_q, false },
		{ u"lastseen_local"_q, true },
		{ u"hide_phone"_q, true },
		{ u"monet_colors"_q, false },
		{ u"companion_visible"_q, true },
		{ u"profile_compact_pet"_q, true },
		{ u"profile_show_phone"_q, true },
		{ u"profile_show_username"_q, true },
		{ u"profile_show_birthday"_q, true },
		{ u"profile_show_personal_channel"_q, true },
		{ u"profile_show_music"_q, true },
		{ u"profile_show_balance"_q, true },
		{ u"badge_preview_motion"_q, true },
		{ u"monet_theme_accent"_q, false },
		{ u"monet_image_enabled"_q, false },
		{ u"monet_image_seed"_q, -1 },
		{ u"show_id_dc"_q, 1 },
		{ u"hide_archive"_q, false },

		{ u"avatar_corners"_q, 28 },
		{ u"single_corner_radius"_q, true },
		{ u"hide_status"_q, false },
		{ u"hide_stories"_q, false },
		{ u"sender_mini_avatars"_q, false },
		{ u"folder_title_style"_q, 0 },
		{ u"folder_counter"_q, 0 },
		{ u"folder_unmuted_only"_q, false },
		{ u"hide_all_chats"_q, false },
		{ u"streamer_mode"_q, false },
		{ u"streamer_full"_q, false },
		{ u"streamer_capture"_q, 0 },
		{ u"menu_order"_q, QString() },
		{ u"menu_hidden"_q, QString() },
		{ u"streamer_name"_q, true },
		{ u"streamer_avatar"_q, true },
		{ u"streamer_profile"_q, true },
		{ u"streamer_private"_q, true },
		{ u"streamer_channels"_q, true },
		{ u"streamer_phone"_q, 0 },
		{ u"streamer_username"_q, 0 },
		{ u"streamer_id"_q, 0 },
		{ u"streamer_private_avatar"_q, true },
		{ u"streamer_private_name"_q, true },
		{ u"streamer_private_text"_q, true },
		{ u"streamer_bots_avatar"_q, true },
		{ u"streamer_bots_name"_q, true },
		{ u"streamer_bots_text"_q, true },
		{ u"streamer_groups_avatar"_q, true },
		{ u"streamer_groups_name"_q, true },
		{ u"streamer_groups_text"_q, true },
		{ u"streamer_channels_avatar"_q, false },
		{ u"streamer_channels_name"_q, false },
		{ u"streamer_channels_text"_q, true },
		{ u"streamer_shown"_q, QString() },
		{ u"streamer_hidden"_q, QString() },
		{ u"feed_in_menu"_q, true },
		{ u"feed_wide_posts"_q, true },
		{ u"wide_posts_group"_q, true },
		{ u"ox_md3_chats"_q, true },
		{ u"ox_md3_glow"_q, true },
		{ u"md3_glass_media"_q, true },
		{ u"md3_glass_profiles"_q, true },
		{ u"md3_glass_headers"_q, true },
		{ u"md3_glass_player"_q, true },
		{ u"ox_md3_glow_blur_percent"_q, 35 },
		{ u"main_menu_width"_q, 274 },
		{ u"feed_unread_counter"_q, true },
		{ u"feed_include_archived"_q, true },
		{ u"feed_hidden"_q, QString() },
		{ u"feed_categories"_q, QString() },
		{ u"feed_category"_q, 0 },
		{ u"system_emoji"_q, false },

		{ u"sticker_size"_q, 14 },
		{ u"sticker_time"_q, 0 },
		{ u"unlimited_recent_stickers"_q, true },
		{ u"hide_reactions_private"_q, false },
		{ u"hide_reactions_groups"_q, false },
		{ u"hide_reactions_channels"_q, false },
		{ u"double_click_incoming"_q, 0 },
		{ u"double_click_outgoing"_q, 0 },
		{ u"disable_notification_delay"_q, false },
		{ u"disable_telegram_ai"_q, false },
		{ u"telegram_ai_editor"_q, true },
		{ u"telegram_ai_summaries"_q, true },
		{ u"disable_greeting_sticker"_q, false },
		{ u"disable_markdown"_q, false },
		{ u"comma_after_mention"_q, false },
		{ u"hide_copy_toast"_q, false },
		{ u"chars_counter"_q, true },
		{ u"select_service"_q, true },
		{ u"gif_bot"_q, QString() },
		{ u"favorite_emoji"_q, QString() },
		{ u"auto_update"_q, 1 },
		{ u"plugins_no_auto_safe"_q, false },
		{ u"quote_reply"_q, false },
		{ u"quote_deleted_text"_q, true },
		{ u"quote_deleted_author"_q, true },
		{ u"name_accent"_q, false },
		{ u"inline_math"_q, true },
		{ u"hide_send_as"_q, false },
		{ u"remove_message_tail"_q, false },
		{ u"edited_icon"_q, true },
		{ u"online_indicator"_q, true },
		{ u"forward_count"_q, true },
		{ u"hide_share_button"_q, false },
		{ u"menu_copy_photo"_q, true },
		{ u"menu_save"_q, true },
		{ u"menu_repeat"_q, false },
		{ u"menu_quick_row"_q, true },
		{ u"menu_quick_items"_q, u"reply,delete,copy,forward,pin"_q },
		{ u"menu_history"_q, true },
		{ u"menu_details"_q, true },
		{ u"menu_clean_link"_q, true },
		{ u"show_report_button"_q, false },
		{ u"always_send_hd"_q, true },
		{ u"video_seek_step"_q, 5 },
		{ u"prefer_original_quality"_q, true },
		{ u"pause_on_minimize_video"_q, false },
		{ u"pause_on_minimize_voice"_q, false },
		{ u"pause_on_minimize_round"_q, false },

		{ u"md3_switches"_q, true },
		{ u"md3_motion"_q, true },
		{ u"message_animations"_q, true },
		{ u"chat_preview_hover"_q, true },
		{ u"settings_preview_mode"_q, 0 },
		{ u"md3_sliders"_q, true },
		{ u"md3_expressive_cards"_q, true },
		{ u"md3_settings_catalog"_q, true },
		{ u"md3_chat_list"_q, true },
		{ u"md3_profile_gifts"_q, true },
		{ u"md3_menus_media"_q, true },
		{ u"rounded_menu_panels"_q, true },
		{ u"rounded_panel_radius"_q, 100 },
		{ u"menu_item_separators"_q, false },
		{ u"ox_md3_chats"_q, true },
		{ u"ox_md3_glow"_q, true },
		{ u"ox_md3_glow_blur_percent"_q, 35 },
		{ u"main_menu_width"_q, 274 },
		{ u"material_design"_q, true },
		{ u"custom_chat_themes"_q, true },
		{ u"app_icon"_q, QString() },
		{ u"app_icon_square"_q, false },
		{ u"app_icon_color"_q, u"#7955C8"_q },
		{ u"app_icon_radius"_q, 23 },
		{ u"app_icon_schedule_enabled"_q, false },
		{ u"app_icon_schedule_dawn_time"_q, u"05:00"_q },
		{ u"app_icon_schedule_day_time"_q, u"08:00"_q },
		{ u"app_icon_schedule_sunset_time"_q, u"18:00"_q },
		{ u"app_icon_schedule_night_time"_q, u"21:00"_q },
		{ u"app_icon_schedule_dawn"_q, u"ocean"_q },
		{ u"app_icon_schedule_day"_q, u"light"_q },
		{ u"app_icon_schedule_sunset"_q, u"sunset"_q },
		{ u"app_icon_schedule_night"_q, u"dark"_q },
		{ u"app_icon_schedule_dates"_q,
			u"[{\"day\":4,\"enabled\":true,\"icon\":\"oxdesktop_birthday\",\"month\":11,\"name\":\"oxDesktop Birthday\"}]"_q },
		{ u"full_members"_q, true },
		{ u"ws_proxy"_q, false },
		{ u"ws_proxy_auto"_q, false },
		{ u"ws_proxy_auto_timeout_ms"_q, 15000 },
		{ u"ws_proxy_secret"_q, QString() },
		{ u"ws_proxy_port"_q, 0 },
		{ u"welcome_shown"_q, false },
		{ u"wizard_shown"_q, false },
		{ u"changelog_seen"_q, 0 },
		{ u"notify_sound"_q, QString() },
		{ u"local_premium_emoji"_q, true },
		{ u"poll_results_before_voting"_q, true },
		{ u"bottom_button"_q, 0 },
		{ u"wide_posts"_q, false },
		{ u"ai_chat_provider"_q, 0 },
		{ u"ai_chat_custom_url"_q, QString() },
		{ u"ai_chat_custom_model"_q, QString() },
		{ u"sponsor_subscribed"_q, false },
		{ u"ai_chat_key"_q, QString() },
		{ u"ai_chat_model"_q, 0 },
		{ u"ai_chat_role"_q, 0 },
		{ u"ai_chat_history"_q, 3 },
		{ u"ai_chat_streaming"_q, true },
		{ u"ai_chat_temperature"_q, 10 },
		{ u"plugins_enabled"_q, true },
		{ u"plugins_icon_packs_active"_q, QString() },
		{ u"plugins_pinned"_q, QString() },
		{ u"plugins_sort_mode"_q, 0 },
		{ u"plugins_developer_mode"_q, false },
		{ u"plugins_compact_view"_q, false },
		{ u"plugins_window_width_percent"_q, 100 },
		{ u"plugins_window_height_percent"_q, 100 },
		{ u"plugins_unknown_sources"_q, false },
		// New opt-in key prevents the previous default-on preference from
		// enabling an unverified worker after upgrade.
		{ u"plugins_safe_mode"_q, false },

		{ u"queue_reply"_q, true },
		{ u"static_reactions_enabled"_q, false },
		{ u"static_reactions_list"_q, u"❤️,👍,🔥,🎉,👏,⚡,🥰,😂,🤩,🙏"_q },
		{ u"smart_bug_report_helper"_q, true },
		{ u"mini_player_always_on_top"_q, false },
		{ u"window_always_on_top"_q, false },
		{ u"mini_player_compact"_q, false },
		{ u"media_deduplication"_q, true },
		{ u"polls_in_pm"_q, true },
		{ u"default_forward_mode"_q, 0 },
		{ u"gapless_playback"_q, true },
		{ u"lyrics_quote_card"_q, true },
		{ u"shadow_drafts_enabled"_q, true },
		{ u"hud_quick_switcher"_q, true },
		{ u"audio_looper_enabled"_q, true },
		{ u"pitch_preserved_speed"_q, true },
		{ u"ghost_mode"_q, true },
		{ u"ghost_hide_online"_q, true },
		{ u"ghost_hide_read_channels"_q, true },
		{ u"ghost_hide_read_groups"_q, true },
		{ u"ghost_hide_read_pms"_q, true },
		{ u"ghost_hide_typing"_q, true },
		{ u"anti_delete"_q, true },
		{ u"deleted_mark_text"_q, u"Удалено"_q },
		{ u"deleted_mark_color"_q, u"#e53935"_q },
		{ u"deleted_opacity"_q, 30 },
		{ u"local_audio_player"_q, true },
		{ u"player_cover_system_viewer"_q, true },
		{ u"custom_font_enabled"_q, false },
		{ u"custom_font_family"_q, QString() },
		{ u"custom_font_path"_q, QString() },
		{ u"amoled_pure_black"_q, false },
	};
	return result;
}

[[nodiscard]] const QHash<QString, QJsonValue> &DefaultsIndex() {
	static const auto result = [] {
		const auto &defaults = Defaults();
		auto index = QHash<QString, QJsonValue>();
		index.reserve(defaults.size());
		for (auto i = defaults.constBegin(); i != defaults.constEnd(); ++i) {
			index.insert(i.key(), i.value());
		}
		return index;
	}();
	return result;
}


} // namespace

Config &Config::Instance() {
	static const auto result = new Config();
	return *result;
}

Config::Config()
: _saveTimer([=] { saveNow(); }) {
}

void Config::setWorkingDir(const QString &path) {
	_path = QDir(path).filePath(u"tdata/extera.json"_q);
	_loaded = false;
	_values = QJsonObject();
	_index.clear();
	load();
}

void Config::openPrivateStorage(PrivateRead read, PrivateWrite write) {
	using State = Storage::ExteraPrivateValue::State;
	load();
	const auto stored = read();
	if (stored.state == State::Broken) {
		LOG(("Extera: Could not read protected AI keys."));
		return;
	}
	auto keys = QJsonObject();
	if (stored.state == State::Read) {
		const auto document = QJsonDocument::fromJson(stored.bytes);
		if (document.isObject()) {
			keys = document.object();
		} else {
			keys.insert(u"ai_chat_key"_q, QString::fromUtf8(stored.bytes));
		}
	}
	const auto import = [&](const QJsonObject &source) {
		for (auto i = source.begin(); i != source.end(); ++i) {
			if (!IsPrivateAiKey(i.key()) || !i.value().isString()) {
				continue;
			}
			if (!keys.contains(i.key())) {
				keys.insert(i.key(), i.value());
			} else {
				PreservePrivateKey(keys, i.key(), i.value());
			}
		}
	};
	import(_values);
	const auto dir = QFileInfo(path()).dir();
	for (const auto index : { 1, 2, 3 }) {
		auto source = QFile(dir.filePath(u"extera_config.backup.%1.json"_q.arg(index)));
		if (source.open(QIODevice::ReadOnly)) {
			const auto document = QJsonDocument::fromJson(source.readAll());
			if (document.isObject()) {
				const auto object = document.object();
				for (auto i = object.begin(); i != object.end(); ++i) {
					if (IsPrivateAiKey(i.key())) {
						PreservePrivateKey(keys, i.key(), i.value());
					}
				}
			}
		}
	}
	if (!WritePrivateKeys(read, write, keys)) {
		LOG(("Extera: Could not migrate protected AI keys."));
		return;
	}
	_readPrivate = std::move(read);
	_writePrivate = std::move(write);
	_privateKeys = keys;
	for (auto i = keys.begin(); i != keys.end(); ++i) {
		if (!IsPrivateAiKey(i.key())) {
			continue;
		}
		const auto changed = (_values.value(i.key()) != i.value());
		_values.insert(i.key(), i.value());
		_index.insert(i.key(), i.value());
		if (changed) {
			_changes.fire_copy(i.key());
		}
	}
	if (!saveNow()) {
		LOG(("Extera: Could not clean up legacy AI keys."));
	}
}

void Config::closePrivateStorage() {
	if (!_writePrivate) {
		return;
	}
	_readPrivate = {};
	_writePrivate = {};
	for (auto i = _privateKeys.begin(); i != _privateKeys.end(); ++i) {
		if (IsPrivateAiKey(i.key())) {
			_values.insert(i.key(), QString());
			_index.insert(i.key(), QString());
		}
	}
	_privateKeys = QJsonObject();
}

QString Config::path() const {
	return _path;
}

void Config::load() {
	if (_loaded) {
		return;
	}
	if (_path.isEmpty()) {
		return;
	}
	_loaded = true;
	_values = Defaults();
	// A missing or damaged extera.json (killed mid-write by an older build,
	// disk errors) used to reset every setting; take the newest readable
	// backup instead.
	const auto read = [](const QString &path) -> std::optional<QJsonObject> {
		auto file = QFile(path);
		if (!file.open(QIODevice::ReadOnly)) {
			return std::nullopt;
		}
		const auto document = QJsonDocument::fromJson(file.readAll());
		if (!document.isObject() || document.object().isEmpty()) {
			return std::nullopt;
		}
		return document.object();
	};
	auto loaded = read(path());
	if (!loaded) {
		const auto dir = QFileInfo(path()).dir().absolutePath();
		for (const auto index : { 1, 2, 3 }) {
			const auto backup = dir
				+ u"/extera_config.backup.%1.json"_q.arg(index);
			loaded = read(backup);
			if (loaded) {
				LOG(("Extera Config: restored settings from %1.").arg(backup));
				_saveTimer.callOnce(kSaveDelay);
				break;
			}
		}
	}
	const auto existing = loaded.has_value();
	if (loaded) {
		for (auto i = loaded->constBegin(); i != loaded->constEnd(); ++i) {
			_values.insert(i.key(), i.value());
		}
	}
#if defined Q_OS_WIN || defined Q_OS_LINUX
#ifdef Q_OS_WIN
	const auto installDir = QCoreApplication::applicationDirPath();
#else
	const auto image = qEnvironmentVariable("APPIMAGE");
	const auto installDir = QDir::isAbsolutePath(image)
		? QFileInfo(image).absolutePath()
		: QString();
#endif
	auto components = QFile(QDir(installDir).filePath(
		u"modules/infos/ox-components.ini"_q));
	if (!components.exists() && !installDir.isEmpty()) {
		components.setFileName(QDir(installDir).filePath(u"ox-components.ini"_q));
	}
	if (!installDir.isEmpty() && components.open(QIODevice::ReadOnly)) {
		const auto choices = components.read(8).trimmed();
		const auto marker = u"installer_components"_q;
		const auto previous = _values.value(marker).toString().toLatin1();
		if (choices.size() == 3 && choices != previous
			&& choices.count('0') + choices.count('1') == 3) {
			const auto apply = [&](int index, const QString &key) {
				const auto enabled = choices[index] == '1';
				if (!existing || (previous.size() == 3
						? previous[index] != choices[index]
						: !enabled)) {
					_values.insert(key, enabled);
				}
			};
			apply(0, u"ocr_enabled"_q);
			apply(1, u"plugins_enabled"_q);
			apply(2, u"ws_proxy_auto"_q);
			_values.insert(marker, QString::fromLatin1(choices));
			saveNow();
		}
	}
#endif
	_index.clear();
	_index.reserve(_values.size());
	for (auto i = _values.constBegin(); i != _values.constEnd(); ++i) {
		_index.insert(i.key(), i.value());
	}
}

bool Config::hasKey(const QString &key) const {
	return DefaultsIndex().contains(key);
}

QJsonValue Config::value(const QString &key) const {
	if (!_loaded) {
		const_cast<Config*>(this)->load();
	}
	if (_loaded) {
		const auto i = _index.constFind(key);
		if (i != _index.constEnd()) {
			return *i;
		}
	}
	return DefaultsIndex().value(key);
}

void Config::set(const QString &key, const QJsonValue& value) {
	if (IsPrivateAiKey(key)) {
		if (!setNow(key, value)) {
			LOG(("Extera: Could not save protected AI key."));
		}
		return;
	}
	load();
	if (const auto i = _index.constFind(key)
		; i != _index.constEnd() && *i == value) {
		return;
	}
	_values.insert(key, value);
	_index.insert(key, value);
	if (key.startsWith(u"plugins_"_q)) {
		saveNow();
	} else {
		_saveTimer.callOnce(kSaveDelay);
	}
	_changes.fire_copy(key);
}

bool Config::setNow(const QString &key, const QJsonValue& value) {
	load();
	if (IsPrivateAiKey(key)) {
		if (!_writePrivate || !value.isString()) {
			return false;
		}
		if (_privateKeys.contains(key) && _privateKeys.value(key) == value) {
			return true;
		}
		auto keys = _privateKeys;
		keys.insert(key, value);
		if (!WritePrivateKeys(_readPrivate, _writePrivate, keys)) {
			return false;
		}
		_privateKeys = std::move(keys);
		_values.insert(key, value);
		_index.insert(key, value);
		_changes.fire_copy(key);
		return true;
	}
	if (const auto i = _index.constFind(key)
		; i != _index.constEnd() && *i == value) {
		return true;
	}
	const auto previous = _values.value(key);
	_values.insert(key, value);
	_index.insert(key, value);
	if (!saveNow()) {
		_values.insert(key, previous);
		_index.insert(key, previous);
		_saveTimer.callOnce(kSaveDelay);
		return false;
	}
	_changes.fire_copy(key);
	return true;
}

bool Config::boolValue(const QString &key) const {
	return value(key).toBool();
}

int Config::intValue(const QString &key) const {
	return value(key).toInt();
}

QString Config::stringValue(const QString &key) const {
	return value(key).toString();
}

void Config::setBool(const QString &key, bool value) {
	set(key, value);
}

void Config::setInt(const QString &key, int value) {
	set(key, value);
}

void Config::setString(const QString &key, const QString &value) {
	set(key, value);
}

rpl::producer<bool> Config::boolChanges(const QString &key) const {
	return rpl::single(
		boolValue(key)
	) | rpl::then(_changes.events(
	) | rpl::filter(
		rpl::mappers::_1 == key
	) | rpl::map([=] {
		return boolValue(key);
	})) | rpl::distinct_until_changed();
}

rpl::producer<QString> Config::stringChanges(const QString &key) const {
	return rpl::single(
		stringValue(key)
	) | rpl::then(_changes.events(
	) | rpl::filter(
		rpl::mappers::_1 == key
	) | rpl::map([=] {
		return stringValue(key);
	})) | rpl::distinct_until_changed();
}

rpl::producer<int> Config::intChanges(const QString &key) const {
	return rpl::single(
		intValue(key)
	) | rpl::then(_changes.events(
	) | rpl::filter(
		rpl::mappers::_1 == key
	) | rpl::map([=] {
		return intValue(key);
	})) | rpl::distinct_until_changed();
}

rpl::producer<QString> Config::changes() const {
	return _changes.events();
}

bool Config::exportToFile(const QString &destination) const {
	const auto target = QFileInfo(destination);
	const auto config = QFileInfo(path());
	if (destination.isEmpty()
		|| target.absoluteFilePath() == config.absoluteFilePath()
		|| (config.exists() && target == config)) {
		return false;
	}
	const_cast<Config*>(this)->load();
	auto values = Defaults();
	for (auto i = _values.constBegin(); i != _values.constEnd(); ++i) {
		values.insert(i.key(), i.value());
	}
	const auto settings = SelectPortableSettings(values);
	const auto data = QJsonDocument(QJsonObject{
		{ u"format"_q, u"oxDesktop-settings"_q },
		{ u"version"_q, 1 },
		{ u"settings"_q, settings },
	}).toJson(QJsonDocument::Indented);
	auto file = QSaveFile(destination);
	return file.open(QIODevice::WriteOnly)
		&& file.write(data) == data.size()
		&& file.commit();
}

bool Config::CanImportJson(const QByteArray &data) {
	return !ReadPortableSettings(data).isEmpty();
}

QJsonObject Config::importChanges(const QByteArray &data) {
	load();
	const auto imported = ReadPortableSettings(data);
	auto result = QJsonObject();
	for (auto i = imported.constBegin(); i != imported.constEnd(); ++i) {
		const auto current = value(i.key());
		if (current != i.value()) {
			result.insert(i.key(), QJsonObject{
				{ u"before"_q, current },
				{ u"after"_q, i.value() },
			});
		}
	}
	return result;
}

bool Config::importJson(const QByteArray &data) {
	const auto imported = ReadPortableSettings(data);
	if (imported.isEmpty()) {
		return false;
	}
	load();
	const auto previous = _values;
	auto changed = QStringList();
	for (auto i = imported.constBegin(); i != imported.constEnd(); ++i) {
		if (value(i.key()) != i.value()) {
			_values.insert(i.key(), i.value());
			changed.push_back(i.key());
		}
	}
	if (changed.isEmpty()) {
		return true;
	}
	if (!saveNow()) {
		_values = previous;
		_saveTimer.callOnce(kSaveDelay);
		return false;
	}
	for (const auto &key : changed) {
		_index.insert(key, _values.value(key));
	}
	for (const auto &key : changed) {
		_changes.fire_copy(key);
	}
	return true;
}

void Config::reset() {
	load();
	const auto keys = _values.keys();
	for (const auto &key : keys) {
		if (key == u"installer_components"_q) {
			continue;
		}
		set(key, IsPrivateAiKey(key) ? QJsonValue(QString()) : Defaults().value(key));
	}
}

bool Config::saveNow() {
	_saveTimer.cancel();
	if (_path.isEmpty()) {
		return false;
	}
	// Rolling config backup rotation (keep up to 3 versions)
	if (!QDir().mkpath(QFileInfo(path()).absolutePath())) {
		LOG(("Extera: Could not create config directory for %1").arg(path()));
		return false;
	}
	const auto p = path();
	const auto readable = [&] {
		auto file = QFile(p);
		return file.open(QIODevice::ReadOnly)
			&& QJsonDocument::fromJson(file.readAll()).isObject();
	};
	if (QFile::exists(p) && readable()) {
		const auto dir = QFileInfo(p).dir().absolutePath();
		const auto b1 = dir + u"/extera_config.backup.1.json"_q;
		const auto b2 = dir + u"/extera_config.backup.2.json"_q;
		const auto b3 = dir + u"/extera_config.backup.3.json"_q;
		if (QFile::exists(b2)) {
			QFile::remove(b3);
			QFile::rename(b2, b3);
		}
		if (QFile::exists(b1)) {
			QFile::rename(b1, b2);
		}
		QFile::copy(p, b1);
	}
	auto file = QSaveFile(path());
	if (!file.open(QIODevice::WriteOnly)) {
		LOG(("Extera: Could not open config %1: %2").arg(path(), file.errorString()));
		return false;
	}
	auto persisted = _values;
	for (auto i = _values.begin(); i != _values.end(); ++i) {
		if (IsPrivateAiKey(i.key())) {
			if (!_writePrivate && !i.value().toString().isEmpty()) {
				LOG(("Extera: Protected AI key storage is unavailable."));
				return false;
			}
			persisted.remove(i.key());
		}
	}
	const auto bytes = QJsonDocument(persisted).toJson(QJsonDocument::Indented);
	if (file.write(bytes) != bytes.size() || !file.commit()) {
		LOG(("Extera: Could not save config %1: %2").arg(path(), file.errorString()));
		return false;
	}
	if (_writePrivate) {
		const auto dir = QFileInfo(p).dir();
		for (const auto index : { 1, 2, 3 }) {
			const auto backup = dir.filePath(
				u"extera_config.backup.%1.json"_q.arg(index));
			auto source = QFile(backup);
			if (!source.open(QIODevice::ReadOnly)) {
				continue;
			}
			auto document = QJsonDocument::fromJson(source.readAll());
			source.close();
			if (!document.isObject()) {
				continue;
			}
			auto object = document.object();
			auto changed = false;
			const auto original = object;
			for (auto i = original.begin(); i != original.end(); ++i) {
				if (IsPrivateAiKey(i.key())) {
					auto protectedKeys = _privateKeys;
					PreservePrivateKey(protectedKeys, i.key(), i.value());
					if (protectedKeys != _privateKeys) {
						LOG(("Extera: Legacy AI key not protected in %1.").arg(backup));
						continue;
					}
					object.remove(i.key());
					changed = true;
				}
			}
			if (!changed) {
				continue;
			}
			const auto clean = QJsonDocument(object).toJson(QJsonDocument::Indented);
			auto output = QSaveFile(backup);
			if (!output.open(QIODevice::WriteOnly)
				|| output.write(clean) != clean.size()
				|| !output.commit()) {
				LOG(("Extera: Could not clean legacy AI key from %1.").arg(backup));
			}
		}
	}
	return true;
}

bool IsBoolKey(const QString &key) {
	return DefaultsIndex().value(key).isBool();
}

bool HasKey(const QString &key) {
	return DefaultsIndex().contains(key);
}

void Set(const QString &key, const QJsonValue &value) {
	Config::Instance().set(key, value);
}

bool Bool(const QString &key, bool fallback) {
	if (!DefaultsIndex().contains(key)) {
		return fallback;
	}
	return Config::Instance().boolValue(key);
}

bool MaterialChats() {
	return Bool(u"material_design"_q) && Bool(u"ox_md3_chats"_q, true);
}

int Int(const QString &key) {
	return Config::Instance().intValue(key);
}

QString String(const QString &key) {
	return Config::Instance().stringValue(key);
}

int RecentStickersLimit(int serverLimit) {
	return Bool(u"unlimited_recent_stickers"_q)
		? std::max(serverLimit, 200)
		: serverLimit;
}

bool SuppressChatHoverPreview(const QWidget *widget) {
	if (!widget || !widget->window()->isActiveWindow()) {
		return true;
	}
	const auto top = widget->window();
	for (auto focused = QApplication::focusWidget(); focused;
			focused = focused->parentWidget()) {
		if (focused->window() != top) {
			return true;
		}
		if (qobject_cast<QLineEdit*>(focused)
			|| qobject_cast<QTextEdit*>(focused)
			|| qobject_cast<QPlainTextEdit*>(focused)
			|| focused->inputMethodQuery(Qt::ImEnabled).toBool()) {
			return true;
		}
		if (focused == top) {
			break;
		}
	}
	return false;
}

} // namespace Extera
