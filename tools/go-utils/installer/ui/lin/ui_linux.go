package ui_linux

import (
	"archive/zip"
	"bufio"
	"fmt"
	"os"
	"os/exec"
	"strings"

	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/components"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/core"
	"github.com/nanodevmc/oxDesktop/tools/go-utils/installer/i18n"
)

func RunUI(archive *zip.Reader, c core.Command) int {
	zenity, err := exec.LookPath("zenity")
	if err != nil || os.Getenv("DISPLAY") == "" && os.Getenv("WAYLAND_DISPLAY") == "" {
		return core.RunTerminal(archive, c)
	}
	l := i18n.GetLocale(i18n.SystemLocale())
	run := func(args ...string) error { return exec.Command(zenity, args...).Run() }
	if core.WouldDowngrade(c.Root, archive) && run("--question", "--title="+l["downgrade_title"], "--text="+l["downgrade_msg"]) != nil {
		return 1
	}
	if run("--question", "--title=oxDesktop", "--text="+l["new_version"]+core.BundleVersion(archive)+"\n"+c.Root,
		"--ok-label="+l["install"], "--cancel-label="+l["cancel"]) != nil {
		return 1
	}
	labels := i18n.ComponentLabels(l["code"])
	args := []string{"--list", "--checklist", "--title=" + labels[0], "--column=", "--column=ID", "--column=" + labels[4],
		"--hide-column=2", "--print-column=2", "--separator=,"}
	for i, name := range []string{"ocr", "plugins", "proxy"} {
		flag := "FALSE"
		if []bool{c.Components.OCR, c.Components.Plugins, c.Components.Proxy}[i] {
			flag = "TRUE"
		}
		args = append(args, flag, name, labels[i+1])
	}
	selected, err := exec.Command(zenity, args...).Output()
	if err != nil {
		return 1
	}
	list := strings.TrimSpace(string(selected))
	if list == "" {
		list = "none"
	}
	c.Components, err = components.ParseComponents(list)
	if err != nil {
		return 1
	}
	c.Silent = true
	result := core.RunTerminal(archive, c)
	if result != 0 {
		run("--error", "--title="+l["error_title"], "--text="+l["error_install"])
	} else {
		run("--info", "--title="+l["title_finished"], "--text="+l["installed_sub"])
	}
	return result
}

func ConfirmUninstall() bool {
	fmt.Print("Remove oxDesktop? [y/N] ")
	answer, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	return strings.EqualFold(strings.TrimSpace(answer), "y")
}
