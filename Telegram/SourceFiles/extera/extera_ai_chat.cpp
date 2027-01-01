#include "extera/extera_ai_chat.h"

#include "oxdesk/oxdesk_config.h"
<<<<<<< HEAD
=======
#include "oxdesk/oxdesk_settings.h"
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
#include "oxdesk/oxdesk_ws_proxy.h"
#include "lang/lang_keys.h"
#include "main/main_session.h"
#include "ui/layers/generic_box.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/fields/input_field.h"
#include "ui/widgets/labels.h"
#include "ui/widgets/scroll_area.h"
#include "ui/wrap/padding_wrap.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_session_controller.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"

#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtGui/QColor>
#include <QtGui/QGuiApplication>
#include <QtGui/QClipboard>
#include <QtGui/QTextCursor>
#include <QtWidgets/QTextBrowser>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>
#include <map>
#include <memory>
#include <utility>

namespace Extera {
namespace {

[[nodiscard]] const auto &Models() {
	static const auto result = std::array{
		u"gemini-2.5-flash"_q,
		u"gemini-2.5-pro"_q,
		u"gemini-2.5-flash-lite"_q,
	};
	return result;
}

struct Message {
	bool user = false;
	QString text;
};

struct State {
	std::vector<Message> history;
	rpl::event_stream<> updates;
	QString partial;
	QString error;
	bool waiting = false;
	uint64 generation = 0;
};

[[nodiscard]] QString ModelName() {
	auto configured = String(u"ai_chat_custom_model"_q).trimmed();
	if (!configured.isEmpty()) {
		return configured;
	}
	const auto provider = Int(u"ai_chat_provider"_q);
	switch (provider) {
	case 1: return u"gpt-4o-mini"_q;
	case 2: return u"deepseek-chat"_q;
	case 3: return u"llama-3.3-70b-versatile"_q;
	case 4: return u"google/gemini-2.0-flash-exp:free"_q;
	case 5: {
		const auto custom = String(u"ai_chat_custom_model"_q).trimmed();
		return custom.isEmpty() ? u"custom-model"_q : custom;
	}
	default: break;
	}
	const auto index = std::clamp(
		Int(u"ai_chat_model"_q),
		0,
		int(Models().size()) - 1);
	return Models()[index];
}

[[nodiscard]] QString GeminiModelId(QString model) {
	model = model.trimmed();
	if (model.startsWith(u"models/"_q)) {
		model = model.mid(7);
	}
	return QString::fromLatin1(QUrl::toPercentEncoding(model));
}

[[nodiscard]] QString RolePrompt() {
	switch (Int(u"ai_chat_role"_q)) {
	case 1: 
		return u"You are a translator. Translate the user's text into Russian if it is in another language, otherwise into English. Reply with the translation only."_q;
	case 2: 
		return u"You are an editor. Fix spelling, grammar and style of the user's text and reply with the corrected text only."_q;
	case 3: 
		return u"You summarize the user's text in a few short sentences."_q;
	default:
		return u"You are a helpful assistant."_q;
	}
}

[[nodiscard]] int HistoryLimit() {
	switch (Int(u"ai_chat_history"_q)) {
	case 0: return 1;
	case 1: return 10;
	case 2: return 30;
	default: return 1000;
	}
}

[[nodiscard]] QNetworkAccessManager *EnsureManager() {
	static const auto manager = new QNetworkAccessManager(qApp);
	Extera::WsProxy::ApplyHttpProxy(manager);
	return manager;
}

[[nodiscard]] QString OpenAiEndpoint(int provider) {
	auto configured = String(u"ai_chat_custom_url"_q).trimmed();
	if (!configured.isEmpty()) {
		return configured;
	}
	switch (provider) {
	case 1: return u"https://api.openai.com/v1/chat/completions"_q;
	case 2: return u"https://api.deepseek.com/chat/completions"_q;
	case 3: return u"https://api.groq.com/openai/v1/chat/completions"_q;
	case 4: return u"https://openrouter.ai/api/v1/chat/completions"_q;
	case 5: {
		const auto custom = String(u"ai_chat_custom_url"_q).trimmed();
		return custom.isEmpty()
			? u"https://api.openai.com/v1/chat/completions"_q
			: custom;
	}
	default: return u"https://api.openai.com/v1/chat/completions"_q;
	}
}

[[nodiscard]] std::shared_ptr<State> Chat(not_null<Main::Session*> session) {
	using Chats = std::map<std::pair<int, QString>, std::shared_ptr<State>>;
	static auto sessions = std::map<Main::Session*, Chats>();
	const auto [i, added] = sessions.try_emplace(session.get());
	if (added) {
		session->lifetime().add([=] { sessions.erase(session.get()); });
	}
	const auto provider = Int(u"ai_chat_provider"_q);
	const auto endpoint = provider ? OpenAiEndpoint(provider) : QString();
	auto &state = i->second[{ provider, endpoint }];
	if (!state) {
		state = std::make_shared<State>();
	}
	return state;
}

[[nodiscard]] QString OpenAiModel(int provider, bool hasImage) {
	if (hasImage && provider == 3) {
		return u"meta-llama/llama-4-scout-17b-16e-instruct"_q;
	}
	return ModelName();
}

[[nodiscard]] QNetworkRequest MakeJsonPostRequest(
		const QString &url,
		const QByteArray &headerName,
		const QByteArray &headerValue) {
	auto request = QNetworkRequest(QUrl(url));
<<<<<<< HEAD
	request.setTransferTimeout(30000);
=======
	request.setTransferTimeout(120000);
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
	request.setHeader(QNetworkRequest::ContentTypeHeader, u"application/json"_q);
	request.setRawHeader(headerName, headerValue);
	Extera::WsProxy::PrepareFrontedRequest(request);
	return request;
}

<<<<<<< HEAD
=======
[[nodiscard]] QString NetworkError(const QNetworkReply *reply) {
	return (reply->error() == QNetworkReply::TimeoutError)
		? tr::lng_oxd_ai_timeout(tr::now)
		: reply->errorString();
}

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
[[nodiscard]] QNetworkRequest MakeOpenAiRequest(
		const QString &endpoint,
		const QString &key) {
	return MakeJsonPostRequest(
		endpoint,
		"Authorization",
		"Bearer " + key.toUtf8());
}

[[nodiscard]] QString GeminiModelName(bool hasImage) {
	// Every model in kModels accepts images. gemini-1.5-flash, which was
	// hardcoded here, has been retired and answered every image request
	// with an error.
	return ModelName();
}

[[nodiscard]] QString ParseApiError(
		const QJsonObject &obj,
		const QNetworkReply *reply) {
	const auto err = obj.value(u"error"_q).toObject()
		.value(u"message"_q).toString().trimmed();
<<<<<<< HEAD
	return err.isEmpty() ? reply->errorString() : err;
=======
	return err.isEmpty() ? NetworkError(reply) : err;
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
}

[[nodiscard]] QString ParseOpenAiText(const QJsonObject &obj) {
	const auto choices = obj.value(u"choices"_q).toArray();
	if (choices.isEmpty()) {
		return QString();
	}
	return choices[0].toObject()
		.value(u"message"_q).toObject()
		.value(u"content"_q).toString().trimmed();
}

[[nodiscard]] QString ParseGeminiText(const QJsonObject &obj) {
	const auto candidates = obj.value(u"candidates"_q).toArray();
	if (candidates.isEmpty()) {
		return QString();
	}
	auto text = QString();
	const auto parts = candidates[0].toObject()
		.value(u"content"_q).toObject()
		.value(u"parts"_q).toArray();
	for (const auto &part : parts) {
		text += part.toObject().value(u"text"_q).toString();
	}
	return text.trimmed();
}

void ConnectStandardReply(
		QNetworkReply *reply,
		bool openAi,
		const Fn<void(QString answer, bool ok)>& done) {
	QObject::connect(reply, &QNetworkReply::finished, [=] {
		reply->deleteLater();
		const auto obj = QJsonDocument::fromJson(reply->readAll()).object();
		const auto text = openAi
			? ParseOpenAiText(obj)
			: ParseGeminiText(obj);
		if (!text.isEmpty()) {
			done(text, true);
			return;
		}
		done(ParseApiError(obj, reply), false);
	});
}

template <typename FnBuild>
void CollectRecentMessages(const State &chat, int limit, FnBuild &&append) {
	auto skip = std::max(int(chat.history.size()) - limit, 0);
	while (skip < int(chat.history.size()) && !chat.history[skip].user) {
		++skip;
	}
	auto index = 0;
	for (const auto &message : chat.history) {
		if (index++ < skip) {
			continue;
		}
		append(message);
	}
}

void Request(
		const State &chat,
		const Fn<void(QString answer, bool ok)>& done,
		const Fn<void(QString partial)>& progress) {
	const auto manager = EnsureManager();
	const auto provider = Int(u"ai_chat_provider"_q);
	const auto key = String(u"ai_chat_key"_q).trimmed();
	if (key.isEmpty()) {
		done(u"API key is not configured"_q, false);
		return;
	}

	const auto limit = HistoryLimit();
	if (provider >= 1) {
		auto messages = QJsonArray();
		messages.push_back(QJsonObject{
			{ u"role"_q, u"system"_q },
			{ u"content"_q, RolePrompt() },
		});
		CollectRecentMessages(chat, limit, [&](const Message &message) {
			messages.push_back(QJsonObject{
				{ u"role"_q, message.user ? u"user"_q : u"assistant"_q },
				{ u"content"_q, message.text },
			});
		});

		const auto request = MakeJsonPostRequest(
			OpenAiEndpoint(provider),
			"Authorization",
			"Bearer " + key.toUtf8());
		const auto body = QJsonDocument(QJsonObject{
			{ u"model"_q, OpenAiModel(provider, false) },
			{ u"messages"_q, messages },
			{ u"temperature"_q, Int(u"ai_chat_temperature"_q) / 10. },
		}).toJson(QJsonDocument::Compact);

		ConnectStandardReply(manager->post(request, body), true, done);
		return;
	}

	auto contents = QJsonArray();
	CollectRecentMessages(chat, limit, [&](const Message &message) {
		contents.push_back(QJsonObject{
			{ u"role"_q, message.user ? u"user"_q : u"model"_q },
			{ u"parts"_q, QJsonArray{ QJsonObject{
				{ u"text"_q, message.text },
			} } },
		});
	});
	const auto streaming = Bool(u"ai_chat_streaming"_q);
	const auto request = MakeJsonPostRequest(
		u"https://generativelanguage.googleapis.com/v1beta/models/"_q
			+ GeminiModelId(ModelName())
			+ (streaming
				? u":streamGenerateContent?alt=sse"_q
				: u":generateContent"_q),
		"x-goog-api-key",
		key.toUtf8());
	const auto body = QJsonDocument(QJsonObject{
		{ u"contents"_q, contents },
		{ u"systemInstruction"_q, QJsonObject{
			{ u"parts"_q, QJsonArray{ QJsonObject{
				{ u"text"_q, RolePrompt() },
			} } },
		} },
		{ u"generationConfig"_q, QJsonObject{
			{ u"temperature"_q, Int(u"ai_chat_temperature"_q) / 10. },
		} },
	}).toJson(QJsonDocument::Compact);
	const auto reply = manager->post(request, body);
	if (streaming) {
		const auto buffer = std::make_shared<QByteArray>();
		const auto text = std::make_shared<QString>();
		const auto error = std::make_shared<QString>();
		const auto parse = [=] {
			while (true) {
				const auto end = buffer->indexOf('\n');
				if (end < 0) {
					break;
				}
				const auto line = buffer->left(end).trimmed();
				buffer->remove(0, end + 1);
				if (!line.startsWith("data:")) {
					const auto msg = ParseApiError(
						QJsonDocument::fromJson(line).object(),
						reply);
					if (!line.isEmpty() && !msg.isEmpty() && msg != reply->errorString()) {
						*error = msg;
					}
					continue;
				}
				const auto object = QJsonDocument::fromJson(
					line.mid(5).trimmed()).object();
				const auto message = object.value(u"error"_q).toObject()
					.value(u"message"_q).toString();
				if (!message.isEmpty()) {
					*error = message;
				}
				const auto chunk = ParseGeminiText(object);
				if (!chunk.isEmpty()) {
					*text += chunk;
					progress(*text);
				}
			}
		};
		QObject::connect(reply, &QNetworkReply::readyRead, [=] {
			buffer->append(reply->readAll());
			parse();
		});
		QObject::connect(reply, &QNetworkReply::finished, [=] {
			reply->deleteLater();
			buffer->append(reply->readAll());
			buffer->append('\n');
			parse();
			if (reply->error() != QNetworkReply::NoError) {
<<<<<<< HEAD
				done(error->isEmpty() ? reply->errorString() : *error, false);
=======
				done(error->isEmpty() ? NetworkError(reply) : *error, false);
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
			} else if (!text->isEmpty()) {
				done(text->trimmed(), true);
			} else if (!error->isEmpty()) {
				done(*error, false);
			} else {
				done(
					ParseApiError(
						QJsonDocument::fromJson(*buffer).object(),
						reply),
					false);
			}
		});
		return;
	}
	ConnectStandardReply(reply, false, done);
}

<<<<<<< HEAD
void FillMessages(not_null<Ui::VerticalLayout*> list, const State &chat) {
	list->clear();
	const auto &history = chat.history;
	if (history.empty()) {
		list->add(
			object_ptr<Ui::FlatLabel>(
				list,
				tr::lng_extera_ai_empty(),
				st::exteraAbout),
			st::boxRowPadding);
=======
void FillMessages(not_null<QTextBrowser*> view, const State &chat) {
	const auto background = st::boxBg->c.name(QColor::HexRgb);
	const auto bubble = st::windowBgOver->c.name(QColor::HexRgb);
	const auto text = st::windowFg->c.name(QColor::HexRgb);
	const auto muted = st::windowSubTextFg->c.name(QColor::HexRgb);
	const auto accent = st::windowActiveTextFg->c.name(QColor::HexRgb);
	auto html = u"<html><body style=\"margin:0; padding:8px; background:%1; color:%2; font-family:sans-serif; font-size:10pt;\">"_q
		.arg(background, text);
	const auto append = [&](const QString &author, const QString &message, bool user) {
		auto escaped = message.toHtmlEscaped();
		escaped.replace(u"\n"_q, u"<br/>"_q);
		html += u"<div style=\"margin:4px 0 12px; padding:10px 12px; background:%1; border-left:3px solid %2; border-radius:10px;\">"_q
			.arg(bubble, user ? accent : muted)
			+ u"<div style=\"margin-bottom:5px; color:%1; font-size:9pt; font-weight:600;\">%2</div>"_q
				.arg(user ? accent : muted, author.toHtmlEscaped())
			+ u"<div style=\"line-height:1.35;\">"_q + escaped + u"</div></div>"_q;
	};
	if (chat.history.empty() && !chat.waiting) {
		html += u"<div style=\"padding:14px 12px; color:%1;\">%2</div>"_q
			.arg(muted, tr::lng_extera_ai_empty(tr::now).toHtmlEscaped());
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
	}
	for (const auto &message : chat.history) {
		append(
			message.user ? tr::lng_extera_ai_you(tr::now) : ModelName(),
			message.text,
			message.user);
	}
	if (chat.waiting) {
<<<<<<< HEAD
		if (chat.partial.isEmpty()) {
			list->add(
				object_ptr<Ui::FlatLabel>(
					list,
					tr::lng_extera_ai_thinking(),
					st::exteraSubtitle),
				st::exteraAiMessagePadding);
		} else {
			list->add(
				object_ptr<Ui::FlatLabel>(
					list,
					rpl::single(ModelName()),
					st::exteraSubtitle),
				st::exteraAiAuthorPadding);
			list->add(
				object_ptr<Ui::FlatLabel>(
					list,
					rpl::single(chat.partial),
					st::boxLabel),
				st::exteraAiMessagePadding);
		}
=======
		append(
			ModelName(),
			chat.partial.isEmpty()
				? tr::lng_extera_ai_thinking(tr::now)
				: chat.partial,
			false);
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
	}
	if (!chat.error.isEmpty()) {
		append(u"!"_q, chat.error, false);
	}
	html += u"</body></html>"_q;
	view->setHtml(html);
	auto cursor = view->textCursor();
	cursor.movePosition(QTextCursor::End);
	view->setTextCursor(cursor);
}

} // namespace

namespace {

void TestAiConnectionValues(
		not_null<Window::SessionController*> controller,
		bool openKeyBoxIfMissing,
		const QString &key,
		const QString &endpointValue,
		const QString &modelValue) {
	const auto provider = Int(u"ai_chat_provider"_q);
	if (key.isEmpty()) {
		if (openKeyBoxIfMissing) {
			ShowKeyBox(controller);
			return;
		}
		controller->showToast(tr::lng_oxd_ai_test_error(tr::now));
		return;
	}
	controller->showToast(tr::lng_oxd_ai_test_button(tr::now));
	// The window can be closed before the reply arrives.
	const auto weakController = base::make_weak(controller);
	const auto toast = [=](const QString &text) {
		if (const auto strong = weakController.get()) {
			strong->showToast(text);
		}
	};

	auto *manager = EnsureManager();
	const auto testPrompt = u"\u044D\u0439, \u043F\u0440\u0438\u0432\u0435\u0442.\u044D\u0442\u043E \u0442\u0435\u0441\u0442\u043E\u0432\u043E\u0435 \u0441\u043E\u043E\u0431\u0449\u0435\u043D\u0438\u0435, \u043F\u043E\u0436\u0430\u043B\u0443\u0439\u0441\u0442\u0430 \u043D\u0430\u043F\u0438\u0448\u0438 \u0441\u043B\u043E\u0432\u043E OK \u043D\u0430 \u0430\u043D\u0433\u043B\u0438\u0439\u0441\u043A\u043E\u043C \u044F\u0437\u044B\u043A\u0435 \u0438 \u043D\u0438\u0447\u0435\u0433\u043E \u0431\u043E\u043B\u0435\u0435, \u0435\u0441\u043B\u0438 \u0445\u043E\u0442\u044C \u043E\u0434\u0438\u043D \u043F\u0440\u043E\u0431\u0435\u043B \u0431\u0443\u0434\u0435\u0442 \u043B\u0438\u0448\u043D\u0438\u043C \u043B\u0438\u0431\u043E \u0431\u0443\u043A\u0432\u0430 - \u0441\u0438\u0441\u0442\u0435\u043C\u0430 \u043F\u043E\u0441\u0447\u0438\u0442\u0430\u0435\u0442 \u0447\u0442\u043E \u0442\u044B \u043D\u0435 \u0440\u0430\u0431\u043E\u0442\u0430\u0435\u0448\u044C"_q;

	if (provider >= 1) {
		const auto endpoint = endpointValue.isEmpty() ? OpenAiEndpoint(provider) : endpointValue;
		const auto model = modelValue.isEmpty() ? ModelName() : modelValue;
		const auto request = MakeOpenAiRequest(endpoint, key);
		const auto body = QJsonDocument(QJsonObject{
			{ u"model"_q, model },
			{ u"messages"_q, QJsonArray{
				QJsonObject{ { u"role"_q, u"user"_q }, { u"content"_q, testPrompt } }
			} },
			{ u"temperature"_q, 0.1 },
		}).toJson(QJsonDocument::Compact);

		const auto reply = manager->post(request, body);
		QObject::connect(reply, &QNetworkReply::finished, [=] {
			reply->deleteLater();
			const auto doc = QJsonDocument::fromJson(reply->readAll());
			const auto choices = doc.object().value(u"choices"_q).toArray();
			auto text = QString();
			if (!choices.isEmpty()) {
				text = choices[0].toObject().value(u"message"_q).toObject().value(u"content"_q).toString().trimmed();
			}
			if (!text.isEmpty() && reply->error() == QNetworkReply::NoError) {
				toast(tr::lng_oxd_ai_test_success(tr::now));
			} else {
				const auto err = doc.object().value(u"error"_q).toObject().value(u"message"_q).toString();
<<<<<<< HEAD
				toast(tr::lng_oxd_ai_test_error(tr::now) + u"\n"_q + (text.isEmpty() ? (err.isEmpty() ? reply->errorString() : err) : text));
=======
				toast(tr::lng_oxd_ai_test_error(tr::now) + u"\n"_q + (text.isEmpty() ? (err.isEmpty() ? NetworkError(reply) : err) : text));
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
			}
		});
		return;
	}

	// Provider 0: Gemini
	auto request = QNetworkRequest(QUrl(
		u"https://generativelanguage.googleapis.com/v1beta/models/"_q
		+ GeminiModelId(modelValue.isEmpty() ? ModelName() : modelValue)
		+ u":generateContent"_q));
	request.setHeader(QNetworkRequest::ContentTypeHeader, u"application/json"_q);
	request.setRawHeader("x-goog-api-key", key.toUtf8());
	Extera::WsProxy::PrepareFrontedRequest(request);
	const auto body = QJsonDocument(QJsonObject{
		{ u"contents"_q, QJsonArray{
			QJsonObject{ { u"role"_q, u"user"_q }, { u"parts"_q, QJsonArray{
				QJsonObject{ { u"text"_q, testPrompt } }
			} } }
		} },
	}).toJson(QJsonDocument::Compact);

	const auto reply = manager->post(request, body);
	QObject::connect(reply, &QNetworkReply::finished, [=] {
		reply->deleteLater();
		const auto doc = QJsonDocument::fromJson(reply->readAll());
		const auto candidates = doc.object().value(u"candidates"_q).toArray();
		auto text = QString();
		if (!candidates.isEmpty()) {
			const auto parts = candidates[0].toObject().value(u"content"_q).toObject().value(u"parts"_q).toArray();
			for (const auto &p : parts) {
				text += p.toObject().value(u"text"_q).toString();
			}
		}
		text = text.trimmed();
		if (!text.isEmpty() && reply->error() == QNetworkReply::NoError) {
			toast(tr::lng_oxd_ai_test_success(tr::now));
		} else {
			const auto err = doc.object().value(u"error"_q).toObject().value(u"message"_q).toString();
<<<<<<< HEAD
			toast(tr::lng_oxd_ai_test_error(tr::now) + u"\n"_q + (text.isEmpty() ? (err.isEmpty() ? reply->errorString() : err) : text));
=======
			toast(tr::lng_oxd_ai_test_error(tr::now) + u"\n"_q + (text.isEmpty() ? (err.isEmpty() ? NetworkError(reply) : err) : text));
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
		}
	});
}

} // namespace

void TestAiConnection(
		not_null<Window::SessionController*> controller,
		bool openKeyBoxIfMissing) {
	TestAiConnectionValues(
		controller,
		openKeyBoxIfMissing,
		String(u"ai_chat_key"_q).trimmed(),
		OpenAiEndpoint(Int(u"ai_chat_provider"_q)),
		ModelName());
}

void SetAiProvider(int provider) {
	auto &config = Config::Instance();
	provider = std::clamp(provider, 0, 5);
	const auto previous = std::clamp(Int(u"ai_chat_provider"_q), 0, 5);
	if (previous == provider) {
		return;
	}
	const auto fields = {
		u"key"_q,
		u"custom_url"_q,
		u"custom_model"_q,
	};
	for (const auto &field : fields) {
		const auto activeKey = u"ai_chat_"_q + field;
		config.setString(
			u"ai_chat_provider_%1_"_q.arg(previous) + field,
			String(activeKey));
		config.setString(activeKey,
			String(u"ai_chat_provider_%1_"_q.arg(provider) + field));
	}
	config.setInt(u"ai_chat_provider"_q, provider);
	if (provider > 0 && provider < 5
		&& String(u"ai_chat_custom_url"_q).isEmpty()) {
		config.setString(u"ai_chat_custom_url"_q, OpenAiEndpoint(provider));
	}
	if (provider > 0 && provider < 5
		&& String(u"ai_chat_custom_model"_q).isEmpty()) {
		config.setString(u"ai_chat_custom_model"_q, ModelName());
	}
}

void ShowModelBox(not_null<Window::SessionController*> controller) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(tr::lng_extera_ai_model());
		box->setWidth(st::boxWideWidth);
		const auto field = box->addRow(object_ptr<Ui::InputField>(
			box, st::defaultInputField, tr::lng_oxd_ai_custom_model(), ModelName()));
		box->setFocusCallback([=] { field->setFocusFast(); });
		if (Int(u"ai_chat_provider"_q) == 0) {
			box->addButton(tr::lng_oxd_ai_list_models(), [=] {
				const auto key = String(u"ai_chat_key"_q).trimmed();
				if (key.isEmpty()) {
					controller->showToast(tr::lng_extera_ai_key_missing(tr::now));
					return;
				}
				auto request = QNetworkRequest(QUrl(
					u"https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"_q));
				request.setRawHeader("x-goog-api-key", key.toUtf8());
<<<<<<< HEAD
				request.setTransferTimeout(30000);
=======
				request.setTransferTimeout(120000);
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
				Extera::WsProxy::PrepareFrontedRequest(request);
				const auto weak = base::make_weak(controller);
				const auto reply = EnsureManager()->get(request);
				QObject::connect(reply, &QNetworkReply::finished, [=] {
					reply->deleteLater();
					const auto strong = weak.get();
					if (!strong) return;
					const auto doc = QJsonDocument::fromJson(reply->readAll()).object();
					auto names = QStringList();
					for (const auto &entry : doc.value(u"models"_q).toArray()) {
						const auto model = entry.toObject();
						if (model.value(u"supportedGenerationMethods"_q).toArray()
							.contains(QJsonValue(u"generateContent"_q))) {
							auto name = model.value(u"name"_q).toString();
							if (name.startsWith(u"models/"_q)) name = name.mid(7);
							if (!name.isEmpty()) names.push_back(name);
						}
					}
					if (names.isEmpty()) {
						strong->showToast(tr::lng_oxd_ai_test_error(tr::now)
							+ u"\n"_q + ParseApiError(doc, reply));
						return;
					}
					strong->show(Box([=](not_null<Ui::GenericBox*> list) {
						list->setTitle(tr::lng_oxd_ai_list_models());
						list->setWidth(st::boxWideWidth);
						list->addRow(object_ptr<Ui::FlatLabel>(
							list, rpl::single(names.join(u"\n"_q)), st::boxLabel));
						list->addButton(tr::lng_close(), [=] { list->closeBox(); });
					}));
				});
			});
		}
		box->addButton(tr::lng_settings_save(), [=] {
			Config::Instance().setString(
				u"ai_chat_custom_model"_q, field->getLastText().trimmed());
			box->closeBox();
		});
		box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
	}));
}

void ShowKeyBox(not_null<Window::SessionController*> controller) {
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setWidth(st::boxWideWidth);
		const auto provider = Int(u"ai_chat_provider"_q);
		const auto keyUrl = [&]() -> QString {
			switch (provider) {
			case 1: return u"https://platform.openai.com/api-keys"_q;
			case 2: return u"https://platform.deepseek.com/api_keys"_q;
			case 3: return u"https://console.groq.com/keys"_q;
			case 4: return u"https://openrouter.ai/settings/keys"_q;
			default: return QString();
			}
		}();
		auto help = [&]() -> rpl::producer<QString> {
			if (provider == 0) {
				return tr::lng_extera_ai_key_about();
			} else if (provider == 5) {
				return tr::lng_oxd_ai_key_custom_help();
			}
			return tr::lng_oxd_ai_key_provider_help(lt_url, rpl::single(keyUrl));
		}();
		box->setTitle(tr::lng_extera_ai_key());
		box->addRow(object_ptr<Ui::FlatLabel>(
			box,
			std::move(help),
			st::boxLabel));
		const auto field = box->addRow(object_ptr<Ui::InputField>(
			box,
			st::defaultInputField,
			tr::lng_extera_ai_key(),
			String(u"ai_chat_key"_q)));
		const auto customUrlField = box->addRow(object_ptr<Ui::InputField>(
			box,
			st::defaultInputField,
			tr::lng_oxd_ai_custom_url(),
			provider == 0 ? QString() : OpenAiEndpoint(provider)));
		customUrlField->setVisible(provider != 0);
		const auto customModelField = box->addRow(object_ptr<Ui::InputField>(
			box,
			st::defaultInputField,
			tr::lng_oxd_ai_custom_model(),
			ModelName()));
		customModelField->setVisible(true);

		const auto saveFields = [=] {
			Config::Instance().setString(
				u"ai_chat_key"_q,
				field->getLastText().trimmed());
			Config::Instance().setString(
				u"ai_chat_custom_url"_q,
				customUrlField->getLastText().trimmed());
			Config::Instance().setString(
				u"ai_chat_custom_model"_q,
				customModelField->getLastText().trimmed());
		};
		box->setFocusCallback([=] { field->setFocusFast(); });
		box->addButton(tr::lng_settings_save(), [=] {
			saveFields();
			box->closeBox();
		});
		box->addButton(tr::lng_oxd_ai_test_button(), [=] {
			TestAiConnectionValues(
				controller,
				false,
				field->getLastText().trimmed(),
				customUrlField->getLastText().trimmed(),
				customModelField->getLastText().trimmed());
		});
		box->addButton(tr::lng_cancel(), [=] { box->closeBox(); });
	}));
}

void ShowAiChat(not_null<Window::SessionController*> controller) {
<<<<<<< HEAD
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		box->setTitle(tr::lng_extera_ai_chat());
		box->setWidth(st::boxWideWidth);
		const auto key = box->addRow(
			object_ptr<Ui::SettingsButton>(
				box,
				tr::lng_extera_ai_key(),
				st::settingsButtonLightNoIcon),
			style::margins());
		key->setClickedCallback([=] { ShowKeyBox(controller); });
		const auto list = box->addRow(
			object_ptr<Ui::VerticalLayout>(box),
			style::margins());
		const auto session = &controller->session();
		const auto field = box->addRow(object_ptr<Ui::InputField>(
			box,
			st::defaultInputField,
			Ui::InputField::Mode::MultiLine,
			tr::lng_extera_ai_placeholder()));
		box->setFocusCallback([=] { field->setFocusFast(); });
		rpl::combine(
			Config::Instance().intChanges(u"ai_chat_provider"_q),
			Config::Instance().stringChanges(u"ai_chat_custom_url"_q)
		) | rpl::map([=](int, const QString &) {
			return Chat(session)->updates.events_starting_with({});
		}) | rpl::flatten_latest() | rpl::on_next([=] {
			FillMessages(list, *Chat(session));
			list->resizeToWidth(list->width());
		}, list->lifetime());
		const auto send = [=] {
			const auto chat = Chat(session);
			const auto text = field->getLastText().trimmed();
			if (text.isEmpty() || chat->waiting) {
=======
	controller->showSettings(Settings::ExteraAiChatWindowId());
}

void FillAiChat(
		not_null<Ui::VerticalLayout*> container,
		not_null<Window::SessionController*> controller) {
	container->add(
		object_ptr<Ui::FlatLabel>(
			container,
			tr::lng_extera_ai_about(),
			st::exteraAbout),
		st::exteraAboutPadding);
	const auto key = container->add(
		object_ptr<Ui::SettingsButton>(
			container,
			tr::lng_extera_ai_key(),
			st::settingsButtonNoIcon),
		st::exteraPluginCardMargin);
	key->setClickedCallback([=] { ShowKeyBox(controller); });
	Ui::AddSkip(container);
	const auto transcriptRow = container->add(
		object_ptr<Ui::FixedHeightWidget>(container, 340),
		st::exteraPluginCardMargin);
	const auto transcript = new QTextBrowser(transcriptRow);
	transcriptRow->sizeValue() | rpl::on_next([=](QSize size) {
		transcript->setGeometry(QRect(QPoint(), size));
	}, transcriptRow->lifetime());
	transcript->setReadOnly(true);
	transcript->setOpenLinks(false);
	transcript->setOpenExternalLinks(false);
	transcript->setMinimumHeight(300);
	transcript->setMaximumHeight(380);
	transcript->show();
	transcript->setStyleSheet(u"QTextBrowser { background-color: %1; border: 1px solid %2; border-radius: 12px; padding: 6px; }"_q
		.arg(
			st::boxBg->c.name(QColor::HexRgb),
			st::boxDividerBg->c.name(QColor::HexRgb)));
	const auto session = &controller->session();
	const auto field = container->add(object_ptr<Ui::InputField>(
		container,
		st::defaultInputField,
		Ui::InputField::Mode::MultiLine,
		tr::lng_extera_ai_placeholder()),
		st::exteraPluginCardMargin);
	field->setMinHeight(64);
	field->setMaxHeight(128);
	rpl::combine(
		Config::Instance().intChanges(u"ai_chat_provider"_q),
		Config::Instance().stringChanges(u"ai_chat_custom_url"_q)
	) | rpl::map([=](int, const QString &) {
		return Chat(session)->updates.events_starting_with({});
	}) | rpl::flatten_latest() | rpl::on_next([=] {
		FillMessages(transcript, *Chat(session));
	}, transcriptRow->lifetime());
	const auto send = [=] {
		const auto chat = Chat(session);
		const auto text = field->getLastText().trimmed();
		if (text.isEmpty() || chat->waiting) {
			return;
		}
		if (String(u"ai_chat_key"_q).trimmed().isEmpty()) {
			ShowKeyBox(controller);
			return;
		}
		field->clear();
		chat->history.push_back({ .user = true, .text = text });
		chat->waiting = true;
		chat->updates.fire({});
		chat->partial = QString();
		chat->error = QString();
		const auto generation = ++chat->generation;
		Request(*chat, [=](const QString& answer, bool ok) {
			if (generation != chat->generation) {
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
				return;
			}
			chat->waiting = false;
			chat->partial = QString();
			if (ok) {
				chat->history.push_back({ .text = answer });
			} else {
				if (!chat->history.empty()) {
					chat->history.pop_back();
				}
				chat->error = answer;
			}
			chat->updates.fire({});
		}, [=](QString partial) {
			if (generation != chat->generation) {
				return;
			}
<<<<<<< HEAD
			field->clear();
			chat->history.push_back({ .user = true, .text = text });
			chat->waiting = true;
			chat->updates.fire({});
			const auto weakController = base::make_weak(controller);
			chat->partial = QString();
			const auto generation = ++chat->generation;
			Request(*chat, [=](const QString& answer, bool ok) {
				if (generation != chat->generation) {
					return;
				}
				chat->waiting = false;
				chat->partial = QString();
				if (ok) {
					chat->history.push_back({ .text = answer });
				} else {
					if (!chat->history.empty()) {
						chat->history.pop_back();
					}
					if (const auto strong = weakController.get()) {
						strong->showToast(answer);
					}
				}
				chat->updates.fire({});
			}, [=](QString partial) {
				if (generation != chat->generation) {
					return;
				}
				chat->partial = std::move(partial);
				chat->updates.fire({});
			});
		};
		field->submits() | rpl::on_next(send, field->lifetime());
		box->addButton(tr::lng_extera_ai_send(), send);
		box->addLeftButton(tr::lng_extera_ai_clear(), [=] {
			const auto chat = Chat(session);
			++chat->generation;
			chat->waiting = false;
			chat->partial = QString();
			chat->history.clear();
=======
			chat->partial = std::move(partial);
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
			chat->updates.fire({});
		});
	};
	field->submits() | rpl::on_next(send, field->lifetime());
	const auto actions = container->add(
		object_ptr<Ui::FixedHeightWidget>(
			container,
			st::defaultActiveButton.height),
		st::exteraPluginCardMargin);
	const auto sendButton = Ui::CreateChild<Ui::RoundButton>(
		actions,
		tr::lng_extera_ai_send(),
		st::defaultActiveButton);
	const auto clearButton = Ui::CreateChild<Ui::RoundButton>(
		actions,
		tr::lng_extera_ai_clear(),
		st::defaultBoxButton);
	sendButton->setTextTransform(Ui::RoundButtonTextTransform::NoTransform);
	clearButton->setTextTransform(Ui::RoundButtonTextTransform::NoTransform);
	sendButton->setFullRadius(true);
	clearButton->setFullRadius(true);
	actions->widthValue() | rpl::on_next([=](int width) {
		const auto gap = 10;
		const auto buttonWidth = (width - gap) / 2;
		sendButton->setGeometry(0, 0, buttonWidth, actions->height());
		clearButton->setGeometry(
			buttonWidth + gap, 0, buttonWidth, actions->height());
		sendButton->setFullWidth(buttonWidth);
		clearButton->setFullWidth(buttonWidth);
	}, actions->lifetime());
	sendButton->show();
	clearButton->show();
	sendButton->setClickedCallback(send);
	clearButton->setClickedCallback([=] {
		const auto chat = Chat(session);
		++chat->generation;
		chat->waiting = false;
		chat->partial = QString();
		chat->error = QString();
		chat->history.clear();
		chat->updates.fire({});
	});
}

void SendPrompt(
		const QString &prompt,
		const QByteArray &pngBytes,
		Fn<void(QString text, QString error)> done) {
	const auto key = String(u"ai_chat_key"_q).trimmed();
	if (key.isEmpty()) {
		done(QString(), u"API key is not configured"_q);
		return;
	}
	const auto manager = EnsureManager();
	const auto provider = Int(u"ai_chat_provider"_q);
	const auto hasImage = !pngBytes.isEmpty();
	const auto adapt = [done = std::move(done)](const QString& answer, bool ok) {
		if (ok) {
			done(answer, QString());
		} else {
			done(QString(), answer);
		}
	};

	if (provider >= 1) {
		auto content = QJsonArray{
			QJsonObject{
				{ u"type"_q, u"text"_q },
				{ u"text"_q, prompt },
			},
		};
		if (hasImage) {
			content.push_back(QJsonObject{
				{ u"type"_q, u"image_url"_q },
				{ u"image_url"_q, QJsonObject{
					{ u"url"_q, u"data:image/png;base64,"_q
						+ QString::fromLatin1(pngBytes.toBase64()) },
				} },
			});
		}
		const auto request = MakeJsonPostRequest(
			OpenAiEndpoint(provider),
			"Authorization",
			"Bearer " + key.toUtf8());
		const auto body = QJsonDocument(QJsonObject{
			{ u"model"_q, OpenAiModel(provider, hasImage) },
			{ u"messages"_q, QJsonArray{
				QJsonObject{
					{ u"role"_q, u"user"_q },
					{ u"content"_q, content },
				},
			} },
			{ u"temperature"_q, 0.1 },
		}).toJson(QJsonDocument::Compact);
		ConnectStandardReply(manager->post(request, body), true, adapt);
		return;
	}

	auto parts = QJsonArray{ QJsonObject{ { u"text"_q, prompt } } };
	if (hasImage) {
		parts.push_back(QJsonObject{
			{ u"inline_data"_q, QJsonObject{
				{ u"mime_type"_q, u"image/png"_q },
				{ u"data"_q, QString::fromLatin1(pngBytes.toBase64()) },
			} },
		});
	}
	const auto request = MakeJsonPostRequest(
		u"https://generativelanguage.googleapis.com/v1beta/models/"_q
			+ GeminiModelId(GeminiModelName(hasImage))
			+ u":generateContent"_q,
		"x-goog-api-key",
		key.toUtf8());
	const auto body = QJsonDocument(QJsonObject{
		{ u"contents"_q, QJsonArray{
			QJsonObject{
				{ u"role"_q, u"user"_q },
				{ u"parts"_q, parts },
			},
		} },
		{ u"generationConfig"_q, QJsonObject{
			{ u"temperature"_q, 0.1 },
		} },
	}).toJson(QJsonDocument::Compact);
	ConnectStandardReply(manager->post(request, body), false, adapt);
}

void SendPrompt(
		const QString &prompt,
		const QByteArray &pngBytes,
		Fn<void(QString text, QString error)> done) {
	const auto key = String(u"ai_chat_key"_q).trimmed();
	if (key.isEmpty()) {
		done(QString(), u"API key is not configured"_q);
		return;
	}
	const auto manager = EnsureManager();
	const auto provider = Int(u"ai_chat_provider"_q);
	const auto hasImage = !pngBytes.isEmpty();
	const auto adapt = [done = std::move(done)](const QString& answer, bool ok) {
		if (ok) {
			done(answer, QString());
		} else {
			done(QString(), answer);
		}
	};

	if (provider >= 1) {
		auto content = QJsonArray{
			QJsonObject{
				{ u"type"_q, u"text"_q },
				{ u"text"_q, prompt },
			},
		};
		if (hasImage) {
			content.push_back(QJsonObject{
				{ u"type"_q, u"image_url"_q },
				{ u"image_url"_q, QJsonObject{
					{ u"url"_q, u"data:image/png;base64,"_q
						+ QString::fromLatin1(pngBytes.toBase64()) },
				} },
			});
		}
		const auto request = MakeJsonPostRequest(
			OpenAiEndpoint(provider),
			"Authorization",
			"Bearer " + key.toUtf8());
		const auto body = QJsonDocument(QJsonObject{
			{ u"model"_q, OpenAiModel(provider, hasImage) },
			{ u"messages"_q, QJsonArray{
				QJsonObject{
					{ u"role"_q, u"user"_q },
					{ u"content"_q, content },
				},
			} },
			{ u"temperature"_q, 0.1 },
		}).toJson(QJsonDocument::Compact);
		ConnectStandardReply(manager->post(request, body), true, adapt);
		return;
	}

	auto parts = QJsonArray{ QJsonObject{ { u"text"_q, prompt } } };
	if (hasImage) {
		parts.push_back(QJsonObject{
			{ u"inline_data"_q, QJsonObject{
				{ u"mime_type"_q, u"image/png"_q },
				{ u"data"_q, QString::fromLatin1(pngBytes.toBase64()) },
			} },
		});
	}
	const auto request = MakeJsonPostRequest(
		u"https://generativelanguage.googleapis.com/v1beta/models/"_q
			+ GeminiModelId(GeminiModelName(hasImage))
			+ u":generateContent"_q,
		"x-goog-api-key",
		key.toUtf8());
	const auto body = QJsonDocument(QJsonObject{
		{ u"contents"_q, QJsonArray{
			QJsonObject{
				{ u"role"_q, u"user"_q },
				{ u"parts"_q, parts },
			},
		} },
		{ u"generationConfig"_q, QJsonObject{
			{ u"temperature"_q, 0.1 },
		} },
	}).toJson(QJsonDocument::Compact);
	ConnectStandardReply(manager->post(request, body), false, adapt);
}

} // namespace Extera
