package installer

import "testing"

func TestInstallerBanners(t *testing.T) {
	ru := loadBanner("ru")
	en := loadBanner("en")
	if ru == nil || en == nil {
		t.Fatal("installer banners must be embedded and decodable")
	}
	if ru == en || loadBanner("es") != en {
		t.Fatal("Russian and fallback banners must be selected by locale")
	}
	for _, banner := range []*bannerBitmap{ru, en} {
		if banner.info.width <= 0 || banner.info.height >= 0 || len(banner.pixels) != int(-banner.info.width*banner.info.height*4) {
			t.Fatal("invalid banner bitmap dimensions")
		}
	}
}
