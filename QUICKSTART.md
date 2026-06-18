# FluentBridge Quick Start

## Recommended launcher

For the current MVP, the recommended way to start the full app is:

- `Start-FluentBridge.ps1`
- `Start-FluentBridge.cmd`

These launchers:

- validate that `venv\Scripts\python.exe` exists
- install frontend dependencies if they are missing
- start Electron
- let Electron start the Python backend automatically

## Important

If you open FluentBridge with Electron or with `Start-FluentBridge.ps1`, do not run `python main.py` separately.

Run `python main.py` only when you want to debug the backend manually from the terminal.

## Current recommendation

For this stage of the project, keep:

- `ps1/cmd` for development and internal usage
- `.exe` packaging for later, once the audio flow and deployment details are stable

Packaging as `.exe` will require deciding how to distribute:

- Electron
- Python backend
- native audio dependencies
- GCP credentials or runtime configuration
