//go:build windows

package dialog

import (
	"path/filepath"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/core"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/fs"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/revision"
)

type revisionResult struct {
	generation uint64
	revision   revision.Revision
	valid      bool
}

// Debounce folder edits and read the executable off the UI thread.
func (s *dialogState) scheduleRevision(hwnd uintptr, root string, installed bool) {
	if root == s.revisionRoot {
		return
	}
	s.revisionRoot = root
	s.revisionGeneration++
	s.sameRevision = false
	s.installedRevision = revision.Revision{}
	s.revisionPending = false
	uiCall("KillTimer", hwnd, 2)
	if installed && s.bundleValid {
		s.revisionPending = true
		uiCall("SetTimer", hwnd, 2, 300, 0)
	}
}

func (s *dialogState) checkRevision(hwnd uintptr) {
	uiCall("KillTimer", hwnd, 2)
	root, generation := s.revisionRoot, s.revisionGeneration
	go func() {
		path := filepath.Join(root, "oxDesktop.exe")
		revision, valid := revision.ReadExecutableRevision(path, false)
		s.revisionResults <- revisionResult{generation, revision, valid}
		uiCall("PostMessageW", hwnd, wmRevisionReady, 0, 0)
	}()
}

func (s *dialogState) applyRevision(hwnd uintptr) {
	result := <-s.revisionResults
	if result.generation != s.revisionGeneration {
		return
	}
	s.revisionPending = false
	if result.valid {
		s.installedRevision = result.revision
		s.sameRevision = result.revision.Hash == s.bundleRevision.Hash
	}
	s.refreshPrimary(hwnd)
}

func (s *dialogState) refreshPrimary(hwnd uintptr) {
	if s.revisionPending {
		s.primaryAction = ""
		setText(hwnd, idInstall, "...")
		uiCall("EnableWindow", uiCall("GetDlgItem", hwnd, idInstall), 0)
		return
	}
	s.primaryAction = "install"
	if s.sameRevision {
		s.primaryAction = "repair"
	} else if s.status == s.locale["folder_installed"] {
		target := core.BundleVersion(s.archive)
		order := core.CompareVersions(s.version, target)
		revisionOrder, known := revision.CompareRevisions(s.installedRevision, s.bundleRevision)
		if target != "" && (order < 0 || order == 0 && s.installedRevision.Hash != "" && s.bundleValid && known && revisionOrder < 0) {
			s.primaryAction = "update"
		}
	}
	setText(hwnd, idInstall, s.locale[s.primaryAction])
	uiCall("EnableWindow", uiCall("GetDlgItem", hwnd, idInstall), boolFlag(!s.revisionPending))
}

func boolFlag(value bool) uintptr {
	if value {
		return 1
	}
	return 0
}

func (s *dialogState) loadBundleRevision() {
	data, err := fs.ReadPayloadFile(s.archive, fs.RevisionName)
	if err == nil {
		s.bundleRevision, s.bundleValid = revision.ParseRevisionFile(data)
	}
}
