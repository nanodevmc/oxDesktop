package installer

type canvasRect struct {
	x, y, w, h int
}

var welcomeControls = map[int]canvasRect{
	idFolder:   {100, 193, 340, 23},
	idBrowse:   {460, 190, 76, 28},
	idLanguage: {524, 12, 64, 24},
	idOCR:      {40, 305, 520, 20},
	idPlugins:  {40, 325, 520, 20},
	idProxy:    {40, 345, 520, 20},
	idVerify:   {184, 382, 90, 40},
	idRepair:   {280, 382, 106, 40},
	idCancel:   {392, 382, 86, 40},
	idInstall:  {484, 382, 102, 40},
	idTelegram: {36, 382, 140, 20},
	idGitHub:   {36, 406, 110, 20},
}

// Logical coordinates are scaled from the 96 DPI design grid.
var (
	headerBackground    = canvasRect{0, -20, 600, 158}
	headerEnd           = canvasRect{0, 138, 600, 32}
	welcomeTitle        = canvasRect{130, 32, 380, 28}
	welcomeSubtitle     = canvasRect{130, 64, 410, 20}
	welcomeProject      = canvasRect{130, 92, 350, 20}
	folderBorder        = canvasRect{36, 184, 528, 40}
	folderLabel         = canvasRect{50, 193, 49, 23}
	currentVersionLabel = canvasRect{40, 234, 250, 20}
	newVersionLabel     = canvasRect{296, 234, 270, 20}
	folderStatusLabel   = canvasRect{40, 258, 520, 22}
	componentsLabel     = canvasRect{40, 284, 520, 19}
	progressTitle       = canvasRect{0, 205, 600, 30}
	progressSubtitle    = canvasRect{0, 238, 600, 24}
	progressTrack       = canvasRect{110, 282, 380, 8}
	finishedTitle       = canvasRect{130, 32, 410, 30}
	finishedSubtitle    = canvasRect{130, 66, 410, 24}
	finishedFolder      = canvasRect{36, 154, 528, 58}
	finishedFolderLabel = canvasRect{52, 160, 496, 19}
	finishedFolderPath  = canvasRect{52, 180, 496, 24}
	finishedDivider     = canvasRect{36, 272, 528, 1}
)
