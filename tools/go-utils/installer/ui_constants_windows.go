package installer

// IDs are shared by the native dialog template, event handler and renderer.
const (
	idFolder = 104 + iota
	idBrowse
	idUnused
	idLanguage
	_
	idOCR
	idPlugins
	idProxy
	idVerify
	idRepair
	idInstall
)

const (
	idCancel   = 2
	idTelegram = 118
	idGitHub   = 119
)

const (
	canvasWidth    = 560
	welcomeHeight  = 320
	finishedHeight = 344
	baseDPI        = 96
	controlRadius  = 6
)

// Win32 messages handled by the dialog procedure.
const (
	wmInitDialog      = 0x0110
	wmCommand         = 0x0111
	wmDrawItem        = 0x002b
	wmPaint           = 0x000f
	wmShowWindow      = 0x0018
	wmTimer           = 0x0113
	wmEraseBackground = 0x0014
	wmClose           = 0x0010
	wmDestroy         = 0x0002
	wmCompleted       = 0x8001
	wmRedraw          = 0x8002
	wmRevisionReady   = 0x8003
	drawLeft          = 0x24
	drawCenter        = 0x25
	drawEllipsis      = 0x8024
)
