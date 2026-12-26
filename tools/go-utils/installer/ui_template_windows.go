package installer

import (
	"bytes"
	"encoding/binary"
	"unicode/utf16"
)

const (
	dialogStyle          = 0x82CA00C0
	editClass            = 0x81
	buttonClass          = 0x80
	editStyle            = 0x50010080
	ownerDrawButtonStyle = 0x5001000b
	dialogUnitSize       = 10
)

type dialogItem struct {
	id, x, y, w, h, class int
	style                 uint32
}

func dialogTemplate() []byte {
	var b bytes.Buffer
	put := func(v any) { binary.Write(&b, binary.LittleEndian, v) }
	str := func(s string) {
		for _, c := range append(utf16.Encode([]rune(s)), 0) {
			put(c)
		}
	}
	items := []dialogItem{
		{idFolder, 0, 0, dialogUnitSize, dialogUnitSize, editClass, editStyle},
		{idBrowse, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idLanguage, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idOCR, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idVerify, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idInstall, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idTelegram, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
		{idGitHub, 0, 0, dialogUnitSize, dialogUnitSize, buttonClass, ownerDrawButtonStyle},
	}
	put(uint32(dialogStyle))
	put(uint32(0))
	put(uint16(len(items)))
	for _, v := range []int16{0, 0, 344, 236} {
		put(v)
	}
	put(uint16(0))
	put(uint16(0))
	str("oxDesktop")
	put(uint16(9))
	str("Segoe UI")
	for _, item := range items {
		for b.Len()%4 != 0 {
			b.WriteByte(0)
		}
		put(item.style)
		put(uint32(0))
		for _, v := range []int{item.x, item.y, item.w, item.h} {
			put(int16(v))
		}
		put(uint16(item.id))
		put(uint16(0xffff))
		put(uint16(item.class))
		str("")
		put(uint16(0))
	}
	return b.Bytes()
}
