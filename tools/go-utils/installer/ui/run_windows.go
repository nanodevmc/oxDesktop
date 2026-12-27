package ui

import (
	"archive/zip"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/core"
	impl "github.com/nanodevmc/oxDesktop/tools/go-utils/installer/ui/win/dialog"
)

func RunUI(archive *zip.Reader, c core.Command) int { return impl.RunUI(archive, c) }
func ConfirmUninstall() bool                        { return impl.ConfirmUninstall() }
