package installer

type canvasRect struct {
	x, y, w, h int
}

// Coordinates are scaled from a 96 DPI grid.
var welcomeControls = map[int]canvasRect{
	idFolder:  {36, 132, 384, 20},
	idBrowse:  {440, 124, 96, 36},
	idVerify:  {24, 256, 32, 32},
	idInstall: {376, 248, 160, 48},
	idOCR:     {24, 204, 512, 32},
}

var (
	welcomeTitle        = canvasRect{80, 20, 456, 32}
	welcomeSubtitle     = canvasRect{80, 52, 456, 24}
	folderLabel         = canvasRect{24, 96, 512, 24}
	folderBorder        = canvasRect{24, 124, 408, 36}
	folderStatusLabel   = canvasRect{24, 168, 512, 24}
	footerDivider       = canvasRect{24, 224, 512, 1}
	progressTitle       = canvasRect{0, 112, canvasWidth, 32}
	progressSubtitle    = canvasRect{0, 148, canvasWidth, 24}
	progressTrack       = canvasRect{104, 196, 352, 8}
	finishedTitle       = canvasRect{80, 20, 456, 32}
	finishedSubtitle    = canvasRect{80, 52, 456, 24}
	finishedFolder      = canvasRect{24, 104, 512, 64}
	finishedFolderLabel = canvasRect{40, 108, 480, 24}
	finishedFolderPath  = canvasRect{40, 132, 480, 28}
	finishedVersions    = canvasRect{376, 300, 160, 24}
)
