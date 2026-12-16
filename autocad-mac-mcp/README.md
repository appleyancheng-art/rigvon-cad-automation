<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="autocad-mac-mcp: Claude reads and writes the drawing open in AutoCAD for Mac. Diagram: Claude types a load command into the AutoCAD command line, AutoLISP runs in the drawing, and the result comes back through a file.">
</p>

The AutoCAD MCP servers I could find all assume Windows. They reach AutoCAD through COM, a .NET plugin or Win32 window messages, and none of those exist on a Mac. This server takes the one route the Mac build leaves open: it types into AutoCAD's own command line and reads the answer back from a file. A call takes about a second, there is no plugin to install, and the whole AutoLISP API is available.

```
# example session (numbers are illustrative)
you    > what layers are in this drawing, and how many pipes are on PIPES-MAIN?
claude > autocad_drawing_info()                                 -> 42 layers, 2731 entities, units = metres
claude > autocad_entities(layer="PIPES-MAIN", types="LWPOLYLINE") -> 184 polylines, 3218 m in total
```

## Quick start

You need macOS, AutoCAD for Mac 2024 or newer (the full version; AutoCAD LT has no AutoLISP), [uv](https://docs.astral.sh/uv/), and Accessibility permission for the terminal or app that will run the server (System Settings, Privacy & Security, Accessibility).

Use the bundled server in this checkout. See the [installation guide](../docs/USER_GUIDE.md) and [example configuration](../mcp_config.example.json). The following setup and self-test commands control AutoCAD. Get the user's confirmation, make sure the other assistant is idle and use an isolated drawing. Only run setup if the private `~/.acmcp` directory still needs to be trusted.

```bash
cd autocad-mac-mcp
uv run --python ">=3.11" --script server.py --setup      # once: lets AutoCAD load scripts from ~/.acmcp without asking
uv run --python ">=3.11" --script server.py --selftest   # with a drawing open in AutoCAD; prints "selftest OK in 1.0s"
claude mcp add --scope user autocad -- uv run --python ">=3.11" --script "$PWD/server.py"
```

Open a drawing in AutoCAD, then ask Claude things like:

> List the layers and count the entities on each.
> Move everything on layer TEMP to layer DEMO and colour it red.
> Export the IRRIGATION* layers to a KML I can open in Google Earth.

Claude Desktop and Cursor take the same command in their MCP config:

```json
{ "mcpServers": { "autocad": { "command": "uv", "args": ["run", "--python", ">=3.11", "--script", "<REPO_DIR>/autocad-mac-mcp/server.py"] } } }
```

## What Claude can do

| | Tool | What it does |
|---|---|---|
| Target | `autocad_target` | point everything at one `.dwg`: launches AutoCAD if it is closed, opens the file if it is not open, answers missing-font dialogs, switches to it, remembers it. Call it first |
| Read | `autocad_drawing_info` | name, path, units, extents, layer list, entity count |
| | `autocad_entities` | entities by layer or type wildcard as TSV: handles, coordinates to 3 decimals, polyline vertices with bulges, radii, arc angles. `to_file=` exports without a limit |
| | `autocad_drawings`, `autocad_switch_drawing` | list the open drawings, activate one by name |
| | `autocad_screenshot` | PNG of the AutoCAD window |
| Write | `autocad_draw` | polylines, lines, circles, text and block inserts. Creates layers as needed; one undo step per call |
| | `autocad_modify` | by handle: erase, move, change layer, set colour |
| | `autocad_lisp` | run any AutoLISP and get the last value back. Everything else is built on this |
| | `autocad_command` | any native command sequence, for example `ZOOM E` or `_.LAYER _M NEW` |
| Files and geo | `autocad_file` | open, save, save as, close, export DXF, export PDF. Dialogs are handled |
| | `autocad_kml_export`, `autocad_kml_import` | layers to KML and back, with an offset from drawing units to a projected CRS and an EPSG code (anything pyproj knows) |
| UI | `autocad_dialog` | read the modal alert AutoCAD is showing (text and buttons) and press one by name |
| | `autocad_gui` | key, type or click, then return a screenshot |

## How it works

<p align="center">
  <img src="./assets/readme/how-it-works.svg" width="100%" alt="Four stages: Claude calls a tool; the server writes run.lsp and types a load command into AutoCAD through System Events; AutoLISP runs inside the drawing and writes out.txt; the server reads it and returns the result in about one second.">
</p>

AutoCAD for Mac has no `accoreconsole`, no AppleScript dictionary and no COM. It does have a command line that accepts `(load "file.lsp")`, so each tool call does three things:

1. Writes a per-operation program directly under `~/.acmcp`. The wrapper checks its start marker and, for drawing writes, the expected file path. It records an operation-specific result and completion marker.
2. Brings AutoCAD to the front, checks that it really is frontmost, presses Esc twice and types the load command through macOS System Events.
3. Checks both receipts for the same operation ID. If all markers are absent after 3.5 seconds, a guarded operation can retry its original load once without Escape. Inspect the drawing before manually repeating any timed-out write.

If a dialog blocks the command line, the server sees it through the Accessibility API and reports it instead of hanging, so Claude can answer it with `autocad_dialog`.

## Limits

Read these before you depend on it.

- It works by typing. One call at a time (the server holds a lock; do not let your client run tool calls in parallel). AutoCAD comes to the front for the keystroke, then your previous app gets focus back (set `ACMCP_KEEP_FOCUS=1` to leave AutoCAD in front). Don't type in AutoCAD while Claude is working.
- AutoLISP only. `vla-*` and `vlax-*` (ActiveX) do not exist in the Mac build. `entget`, `entmake`, `entmod`, `ssget`, `tblnext` and `command` all work.
- No headless mode, but no clicking either: `autocad_target(path)` launches AutoCAD and opens the drawing itself (about 40 s cold, 5 s warm). Every later call re-checks that this drawing is the active one and refuses to type into the Start tab. Only a "Save changes?" dialog stops it — that one is yours to answer with `autocad_dialog`.
- Precision. `autocad_lisp` prints reals with 6 significant digits, which is the AutoLISP default. `autocad_entities` uses `rtos` and is exact to 3 decimals, so use it for coordinates.
- `export_pdf` assumes the `DWG To PDF.pc3` plotter and an ISO A3 sheet. Change it in `server.py` if your setup differs.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `AutoCAD is not running` / `no drawing is open (Start tab)` | Call `autocad_target("/path/to/file.dwg")`. |
| `blocked by a dialog ['Save', "Don't Save", 'Cancel']` | Your call: `autocad_dialog(press="Save")` or `"Don't Save"`. The server never decides this for you. |
| `AutoCAD did not respond in 30s` | No dialog and a drawing open? Then the terminal probably lacks Accessibility permission. |
| `AutoCAD is not frontmost ... refusing to type` | Something took focus during the call. Retry; the server re-activates AutoCAD on each attempt. |
| The first call shows a "Load this file?" prompt | Stop the batch. Check `TRUSTEDPATHS` for the private `~/.acmcp` directory. Follow the setup conditions above. |
| `ModuleNotFoundError: mcp.server.fastmcp` | You have `mcp` 2.x installed. The script pins `mcp<2`; run it with `uv run --python ">=3.11" --script`. |
| A different AutoCAD version | `ACMCP_BUNDLE_ID=com.autodesk.AutoCAD2026 uv run --python ">=3.11" --script server.py` |

## Why this exists

I needed Claude to read irrigation plans out of AutoCAD on a Mac, and every MCP I found assumed Windows. The server is a single file (`server.py`, about 450 lines) so it is easy to read and adapt. The same pattern works for any Mac app that has a command line or a scripting console but no API.

<p align="center">
  <a href="https://github.com/oil-oil/beautify-github-readme"><img src="./assets/readme/made-with-beautify.svg" width="300" alt="README made with beautify-github-readme"></a>
</p>

MIT, Mohammed Jbilou
