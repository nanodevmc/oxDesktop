package installer

import (
	"archive/zip"
	"bufio"
	"fmt"
	"os"
	"strings"
)

func RunUI(archive *zip.Reader, c Command) int { return RunTerminal(archive, c) }

func ConfirmUninstall() bool {
	fmt.Print("Remove oxDesktop? [y/N] ")
	answer, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	return strings.EqualFold(strings.TrimSpace(answer), "y")
}
