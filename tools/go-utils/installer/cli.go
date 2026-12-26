package installer

import (
	"archive/zip"
	"bufio"
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type Command struct {
	Root                                             string
	Components                                       Components
	Silent, Verify, Repair, Uninstall, Help, Restart bool
	WaitPID                                          int
}

func ParseCommand(args []string, defaultRoot string) (Command, error) {
	c := Command{Root: defaultRoot}
	selected := false
	for _, arg := range args {
		key, value, hasValue := strings.Cut(arg, "=")
		switch strings.ToLower(key) {
		case "--silent", "/silent", "/verysilent", "-s", "/s", "-y":
			c.Silent = true
		case "--verify", "/verify":
			c.Verify = true
		case "--repair", "/repair":
			c.Repair = true
		case "--uninstall", "/uninstall", "/u", "-u":
			c.Uninstall = true
		case "--help", "-h", "/?":
			c.Help = true
		case "--prefix", "/dir":
			if !hasValue || value == "" {
				return c, fmt.Errorf("missing installation directory")
			}
			c.Root = strings.Trim(value, `"`)
		case "--components", "/components":
			if !hasValue || selected {
				return c, fmt.Errorf("components must be specified once")
			}
			var err error
			c.Components, err = ParseComponents(value)
			if err != nil {
				return c, err
			}
			selected = true
		case "/waitpid", "--waitpid":
			pid, err := strconv.Atoi(value)
			if err != nil || pid <= 0 {
				return c, fmt.Errorf("invalid process id")
			}
			c.WaitPID = pid
		case "/restartapplications":
			c.Restart = true
		case "/norestart", "/sp-", "/suppressmsgboxes", "/closeapplications":
		default:
			return c, fmt.Errorf("unknown option: %s", arg)
		}
	}
	if c.Verify && c.Repair || c.Uninstall && (c.Verify || c.Repair || selected) {
		return c, fmt.Errorf("conflicting operations")
	}
	if !selected {
		c.Components = LoadComponents(c.Root)
	}
	return c, nil
}

func BundleVersion(archive *zip.Reader) string {
	data, err := ReadPayloadFile(archive, versionName)
	if err != nil {
		return ""
	}
	header, _, _ := strings.Cut(string(data), "\n")
	version, _ := VersionFromHeader(header)
	return version
}

func Execute(ctx context.Context, archive *zip.Reader, c Command, language string) error {
	if c.WaitPID != 0 {
		if err := WaitForProcess(c.WaitPID); err != nil {
			return err
		}
	}
	if c.Uninstall {
		return Uninstall(c.Root)
	}
	options := Options{Root: c.Root, Components: c.Components}
	if c.Verify {
		return Verify(archive, options)
	}
	if err := EnsureClientClosed(c.Root); err != nil {
		return err
	}
	if err := Install(ctx, archive, options); err != nil {
		return err
	}
	root, err := installRoot(c.Root, false)
	if err != nil {
		return err
	}
	if err := Integrate(root, BundleVersion(archive), language); err != nil {
		return fmt.Errorf("files installed, integration failed: %w", err)
	}
	if c.Restart {
		if err := Launch(root); err != nil {
			return fmt.Errorf("launch client: %w", err)
		}
	}
	return nil
}

func RunTerminal(archive *zip.Reader, c Command) int {
	if !c.Silent && !c.Verify && !c.Repair && !c.Uninstall {
		fmt.Printf("oxDesktop %s\nFolder: %s\nInstall? [y/N] ", BundleVersion(archive), c.Root)
		answer, _ := bufio.NewReader(os.Stdin).ReadString('\n')
		if !strings.EqualFold(strings.TrimSpace(answer), "y") {
			return 1
		}
	}
	if err := Execute(context.Background(), archive, c, SystemLocale()); err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	if !c.Silent {
		fmt.Println("Done")
	}
	return 0
}

func Usage() string {
	return "oxDesktop installer [--prefix=PATH] [--silent] [--components=ocr,plugins,proxy|none] [--verify|--repair|--uninstall]"
}

func ExecutableRoot() string {
	exe, err := os.Executable()
	if err != nil {
		return DefaultRoot()
	}
	return filepath.Dir(exe)
}
