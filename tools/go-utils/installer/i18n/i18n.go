package i18n

import (
	"embed"
	"encoding/json"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/platform"
)

//go:embed assets/locales/*.json
var localeFiles embed.FS

type Locale map[string]string

func Languages() []Locale {
	var result []Locale
	for _, code := range []string{"ru", "en", "es", "uk", "be"} {
		data, err := localeFiles.ReadFile("assets/locales/" + code + ".json")
		if err != nil {
			continue
		}
		var locale Locale
		if json.Unmarshal(data, &locale) == nil {
			result = append(result, locale)
		}
	}
	return result
}

func GetLocale(code string) Locale {
	var fallback Locale
	for _, locale := range Languages() {
		if locale["code"] == "en" {
			fallback = locale
		}
		if strings.EqualFold(locale["code"], code) {
			return locale
		}
	}
	return fallback
}

func SystemLocale() string {
	code := platform.SystemLocaleCode()
	return GetLocale(code)["code"]
}

var componentLabels = map[string][5]string{
	"en": {"Components", "Offline OCR", "Plugins", "Automatic proxy connection", "Language"},
	"ru": {"Компоненты", "Офлайн-распознавание", "Плагины", "Автоподключение через прокси", "Язык"},
	"es": {"Componentes", "OCR sin conexión", "Complementos", "Conexión automática por proxy", "Idioma"},
	"uk": {"Компоненти", "Офлайн-розпізнавання", "Плагіни", "Автопідключення через проксі", "Мова"},
	"be": {"Кампаненты", "Афлайн-распазнаванне", "Плагіны", "Аўтападключэнне праз проксі", "Мова"},
}

func ComponentLabels(code string) [5]string {
	if labels, ok := componentLabels[code]; ok {
		return labels
	}
	return componentLabels["en"]
}
