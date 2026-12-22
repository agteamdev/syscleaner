# SysCleaner v0.6.0

### Fixes
- Dashed lines around scrolled lists, logs and tabs are gone
- The About dialog scrolls on small screens instead of running off the display
- Ladybird browser cache is cleaned when Ladybird has a cache on the system

### What's new
- Report export: system, disk before/after and run history, from the History tab or `syscleaner --report`
- Desktop notification when a scheduled run finishes, with a Test notification button in the schedule dialog
- The history records free space before and after every run

### Changes
- Size estimates that cannot be determined show n/a instead of 0; the total reports how many selected tasks have no estimate
- A scheduled run whose user no longer exists is skipped with a message instead of failing with a traceback

## Installation
### APT repository (recommended)

Debian 12+, Ubuntu 22.04+, Linux Mint 21+. Updates arrive together with the rest of your system.

```bash
sudo install -d -m 0755 /etc/apt/keyrings
sudo curl -fsSL https://apt.alexgor.com/key.asc -o /etc/apt/keyrings/agteamdev.asc
sudo curl -fsSL https://apt.alexgor.com/agteamdev.sources -o /etc/apt/sources.list.d/agteamdev.sources
sudo apt update
sudo apt install syscleaner
```

The signed repository lives at [agteamdev/apt](https://github.com/agteamdev/apt). Later versions: `sudo apt update && sudo apt upgrade`.

### Other ways

Download a `.deb` or `.AppImage` from the [Releases page](https://github.com/agteamdev/syscleaner/releases/latest), or run from source:

```bash
# .deb (Linux Mint / Debian / Ubuntu)
sudo apt install ./syscleaner_*_all.deb

# AppImage (any distro with python3-gi and GTK3)
chmod +x SysCleaner-*.AppImage && ./SysCleaner-*.AppImage

# from source
git clone https://github.com/agteamdev/syscleaner.git && cd syscleaner
sudo apt install python3-gi gir1.2-gtk-3.0 python3-yaml policykit-1
python3 -m syscleaner
```

> Built for Debian-based systems. The DNF, Pacman and Zypper tasks are included but not yet tested on those distributions.
>
> The AppImage uses the system `python3-gi` / GTK3 (preinstalled on Mint, Ubuntu and Debian desktops).
> If you enable the schedule from an AppImage, don't move the file afterwards: the timer points to its path.

## Additional info
- Notifications need `notify-send` (package `libnotify-bin`).
