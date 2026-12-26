package installer

type canvasRect struct {
	x, y, w, h int
}

// Coordinates use a 96 DPI grid and are scaled when the dialog is created.
var welcomeControls = map[int]canvasRect{
	idFolder:   {44, 164, 460, 20},
	idBrowse:   {520, 160, 80, 28},
	idLanguage: {552, 24, 56, 32},
	idOCR:      {32, 296, 576, 28},
	idPlugins:  {32, 328, 576, 28},
	idProxy:    {32, 360, 576, 28},
	idVerify:   {32, 424, 88, 40},
	idRepair:   {128, 424, 104, 40},
	idCancel:   {344, 424, 96, 40},
	idInstall:  {448, 424, 160, 40},
	idTelegram: {104, 80, 136, 24},
	idGitHub:   {248, 80, 88, 24},
}

var (
	headerBackground    = canvasRect{0, 0, canvasWidth, 120}
	welcomeTitle        = canvasRect{104, 24, 400, 32}
	welcomeSubtitle     = canvasRect{104, 56, 504, 24}
	folderLabel         = canvasRect{32, 128, 576, 24}
	folderBorder        = canvasRect{32, 156, 576, 36}
	folderStatusLabel   = canvasRect{32, 200, 576, 24}
	currentVersionLabel = canvasRect{32, 232, 280, 24}
	newVersionLabel     = canvasRect{328, 232, 280, 24}
	componentsLabel     = canvasRect{32, 264, 576, 24}
	welcomeFooter       = canvasRect{0, 408, canvasWidth, 80}
	footerDivider       = canvasRect{32, 408, 576, 1}
	progressTitle       = canvasRect{0, 216, canvasWidth, 32}
	progressSubtitle    = canvasRect{0, 252, canvasWidth, 24}
	progressTrack       = canvasRect{120, 304, 400, 8}
	finishedTitle       = canvasRect{104, 24, 504, 32}
	finishedSubtitle    = canvasRect{104, 60, 504, 24}
	finishedFolder      = canvasRect{32, 152, 576, 64}
	finishedFolderLabel = canvasRect{48, 160, 544, 24}
	finishedFolderPath  = canvasRect{48, 184, 544, 24}
	finishedDivider     = canvasRect{32, 272, 576, 1}
)
