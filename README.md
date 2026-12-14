# Kernelyx

**A modern Linux system management application built with Python and PyQt6.**

Kernelyx brings essential system monitoring and management tools together in a single desktop application, with a clean interface and multilingual support.

## Features

### System Monitor
- Real-time CPU and per-core usage monitoring
- RAM and swap usage
- Disk I/O and storage information
- Network activity monitoring
- GPU usage, temperature, and memory monitoring (where supported)
- System uptime and load information

### Process Management
- View and search running processes
- Filter processes by name, user, or PID
- Terminate or force-kill processes
- Protected process handling

### Service Management
- View system services and their status
- Start, stop, and restart services
- Enable or disable services at startup

### Startup Applications
- View startup applications
- Add and remove startup entries
- Enable or disable startup applications

### System Maintenance
- Scan temporary files and caches
- Estimate recoverable disk space
- Clean selected categories

### Application Management
- Install applications through the built-in application installer
- Browse available application categories
- Remove installed packages
- Review removal plans before confirming

### System Updates
- Scan for available package updates
- Select packages to update
- Apply selected updates

### Customization
- Dark and light themes
- Four interface languages
- Configurable system monitor refresh interval
- Persistent application settings

## Screenshots

### Task Manager
![Kernelyx Task Manager](screenshots/Task%20Manager.png)

### System Care
![Kernelyx System Care](screenshots/System%20Care.png)

### App Installer
![Kernelyx App Installer](screenshots/App%20Installer.png)

### Uninstaller
![Kernelyx Uninstaller](screenshots/Uninstaller.png)

### Updater
![Kernelyx Updater](screenshots/Updater.png)

### Settings
![Kernelyx Settings](screenshots/Settings.png)


## Supported Languages

- Turkish
- English
- German
- Chinese (Simplified)

## Requirements

- Linux (Debian/Ubuntu-based distributions)
- Python 3
- PyQt6
- psutil
- APT package manager
- Administrator privileges for system-level operations

The installer checks for required system packages and creates a dedicated Python virtual environment.

## Installation

Clone the repository:

```bash
git clone https://github.com/Syakho/Kernelyx.git
cd Kernelyx
