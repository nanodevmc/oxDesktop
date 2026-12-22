package installer

import "testing"

func TestLocalesContainInstallerMessages(t *testing.T) {
	locales := Languages()
	if len(locales) != 5 {
		t.Fatalf("got %d locales", len(locales))
	}
	for _, locale := range locales {
		for _, key := range []string{"name", "folder", "install", "verify", "repair", "revision_installed_newer", "revision_installer_newer"} {
			if locale[key] == "" {
				t.Errorf("%s missing %s", locale["code"], key)
			}
		}
	}
	if GetLocale("unknown")["code"] != "en" {
		t.Fatal("missing fallback")
	}
}
