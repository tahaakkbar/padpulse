# PadPulse

**No accounts. No bloatware. No background telemetry.**
A tiny, zero-dependency universal controller tester, stick-drift & circularity lab, polling-rate analyzer, and remapper that works with **Xbox, PlayStation (DualSense/DualShock), Nintendo Switch Pro, and generic controllers**.

**[Live Demo — Try PadPulse in Your Browser (GitHub Pages)](https://tahaakkbar.github.io/padpulse/)**

![PadPulse Demo](docs/demo.gif)

## Features
- **Live Visual Controller Map** — Auto-detects Xbox, PlayStation, Switch, or Generic button labels and animates sticks, triggers, D-pad, and buttons in real time.
- **Stick Drift & Circularity Lab** — Measures resting drift severity (`None` / `Minor` / `Moderate` / `Severe`), draws a 72-sector rim sweep polygon, and calculates average circularity error %.
- **Polling Rate & Switch Chatter Analyzer** — Live Hz readout, average/min/max latency, jitter chart, and automatic double-click/bounce detection (<15 ms).
- **Deadzone & Sensitivity Curve Editor** — Radial or axial deadzones with `Linear`, `Aggressive`, `Precision`, `S-Curve`, and `Custom Exponent` response curves plotted live.
- **Universal Remapper + Community Profiles** — Ships with 6 ready-made JSON profiles (`profiles/`), export/import support, and a native **Windows XInput → Keyboard bridge** (`padpulse remap`).
- **Built-in Demo Simulator** — No controller plugged in? Toggle **Demo Simulator** in the header to test drift, circularity sweeps, and button chatter live.

## Quick Start

Zero external Python packages required (stdlib only, Python 3.10+):

```bash
# Launch the local interactive dashboard
python -m padpulse serve

# List or validate community mapping profiles
python -m padpulse profiles list
python -m padpulse profiles validate

# Check connected Windows XInput controllers
python -m padpulse devices

# Run native Windows XInput -> keyboard remapper (safe dry-run first!)
python -m padpulse remap profiles/accessibility-one-handed.json --dry-run
```

> **Tip for GitHub Pages:** The `padpulse/web/` folder is 100% static HTML/CSS/JS — you can host it directly on GitHub Pages so anyone can test their controller in one click.

## Included Community Profiles
| Profile | Best For |
| --- | --- |
| `default-standard` | Everyday balanced gaming with light drift protection |
| `fps-low-deadzone` | Shooters — tight deadzones, precision right-stick aim, instant triggers |
| `racing-smooth` | Sim racing — axial S-curve steering and full-travel linear pedals |
| `rocket-league` | Snappy flick curve and bumper air-roll swap |
| `switch-to-xbox` | Swaps A/B & X/Y so Switch controllers match Xbox muscle memory |
| `accessibility-one-handed` | Keyboard-bridge profile for single-hand / custom layouts |

## Running Tests
```bash
python -m unittest discover -s tests -v
```

## License
MIT — see [LICENSE](LICENSE).
