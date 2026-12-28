# Changelog

All notable changes to Setuav Studio are documented in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.1] - 2026-12-28

### Added

- Setuav Studio and its documentation are in Turkish too. Studio starts in the language
  of your computer; **Settings → General → Language** changes it.
- Plugins can be translated. See
  [Translate it](docs/developer/writing-a-plugin.md#translate-it).

### Changed

- The propulsion summary shows **Feasible Points** and **Points in Total** apart.

### Fixed

- Saving no longer writes over a change another program made to the project file: Studio
  asks first.
- A formula that reads a deleted table row shows an error. It read the row that came in
  its place.
- The **Problems** window follows the project while it is open.
- The section sizes in the **Envelope** tab are no longer cut.

## [0.4.0] - 2026-12-25

### Before you update

- Studio 0.3 does not update itself: install 0.4 over it.
- A project is a `.suav` file only. To open an old project folder, zip its
  `project.json` and rename the zip to `.suav`.
- Saved projects are upgraded when they open. Studio 0.3 warns when it opens a
  project saved with 0.4, and may lose data if it saves it.
- Analyses give other numbers than in 0.3, and older results are marked as out of
  date: run them again.
- A value has one name in formulas, that of its field: `main_wing.span`, not
  `main_wing.wingspan`. The formulas of saved projects are rewritten.
- `mtow` in a formula is a constant you add. Use `total_mass` for the current mass.
- The panels return to their default arrangement once.
- Plugins made for 0.3 do not load. Their authors find what changed in
  [Plugin Changes in 0.4](docs/developer/plugin-changes-0.4.md).

### Added

- Python scripts open, change, analyze and save projects, compare variants of a
  design, and make tables and charts. See
  [Scripts](docs/user-guide/scripts.md).
- **Scripts** in the Project Explorer has the project's scripts, with the tables and
  charts they saved. The script editor completes the names of your design, and
  **Open in VS Code** does the same there.
- **Tools → Manage Scripts…** keeps scripts for all your projects, and
  `setuav-studio script` runs one from a terminal.
- Studio tells when a new version of it or of a plugin is out. **Update and Restart**
  installs it, for the Windows installer and the Linux AppImage.
- The Plugin Manager installs, updates and removes plugins, from a package index or
  a file. Opening a project offers to install the plugins it needs.
- A formula or constraint whose units do not agree is listed in **Problems**.
- Formulas read every number of a component's editor, and the Formula Assistant
  lists them all.
- **Symmetry** in the **Transform** tab mirrors a lifting surface, boom, pod or
  propulsor across the vehicle's XZ, XY or YZ plane.
- **Pod Nose** and **Pod Tail** anchors attach a component to the ends of a pod.
- Studio saves a recovery file every 2 minutes, and offers your unsaved changes after
  a crash.
- A result that no longer matches the design is marked in the Project Explorer.
- The Project Explorer marks the components that have problems, and a click in
  **Problems** selects them.
- Flight Performance shows the **Elevator** angle at each airspeed.
- The settings have units for endurance and range, and the number of digits results
  show.
- A double click on a `.suav` file opens it in Studio.

### Changed

- Wings, tails, fuselages and pods are weighed and analyzed as the 3D Viewer draws
  them.
- Flight Performance balances the aircraft at each airspeed, and reads the drag from
  the computed polar.
- The neutral point and static margin include the wing's downwash on the tail and the
  moment of the fuselages.
- Tables and CSV files have every digit computed.
- Edits are up to eight times faster, and the 3D Viewer no longer stutters under the
  mouse.
- Everything attached to a mirrored component is mirrored with it.
- Tip caps and root extensions are selected and colored on their own in the 3D Viewer.
- A value outside its limits is refused with the reason, instead of changed to the
  limit.
- A component's right-click menu has everything to add in one **Add** submenu.
- The 20 `tasopt-*` airfoils are gone from the list: their files were read wrongly.
- On Windows, `setuav-studio.exe` is the command line. The Start menu starts
  `Setuav Studio.exe`.

### Fixed

- A V-tail at 45° had about 40 % too much lift from its pitch, and the yaw of an
  upright fin did not count.
- **Control Deflection** could move every aileron instead of the chosen one.
- With the vortex lattice, a control surface that starts or ends inside a wing was up
  to one and a half times as strong.
- Flight Performance takes the stall where the lift first drops.
- The center of gravity and inertia of mirrored fins and V-tails, of swept or twisted
  surfaces, and of fuselages, booms and pods are right.
- A wing or tail attached to a boom or pod away from the centreline has the right span
  and area.
- A control surface sized by its **Area** has that area.
- The root extension of a single vertical fin is built.
- Setting the length, width or height of a fuselage gives that size, with its fillets
  scaled.
- The mid321 airfoils have their thickness, and NACA 16 and 6 series airfoils can be
  chosen.
- Formulas follow their row when table rows are added, moved or removed.
- A formula that cannot be evaluated says why in one plain line.
- One component that cannot be read no longer stops the project from opening.
- **New Project** and **Save As** no longer write over a project when the name is
  typed without `.suav`.
- A value still being typed is kept when the project is saved, closed or analyzed.
- A narrow Properties panel shows the beginning of a number instead of its end.
- The Project Explorer keeps its filter after an edit.
- Scrolling sideways no longer zooms the 3D Viewer, and the view cube no longer covers
  the viewer's bar.
- CSV files saved on Windows have no blank rows.
- The Windows installer removes the files of the version before.
- Unexpected errors are shown in the status bar and written to the log.

## [0.3.1] - 2026-12-18

### Added

- Motors and propellers are drawn in the 3D Viewer. A motor is a closed can
  or an open bell with its own dimensions and an optional X mount; a
  propeller is lofted from its diameter, pitch and blade count. Motors and
  propellers have their own color pages.
- Batteries get geometry. Propulsors get a thrust direction, a puller or
  pusher configuration, and a rotation.
- Fuselages get a nose attachment anchor.
- Tube booms get an inner diameter. New booms have a 1 mm wall; booms saved
  without one stay solid.
- Formulas can use plugin extension aliases, and plugins can register a
  project-wide deriver.

### Changed

- A propulsor attached to a fuselage end turns forward or aft and keeps its
  mounting face on the end.
- Motors on a boom station sit on the boom: a puller on top, a pusher
  beneath, kept clear of the boom ends. Bridge anchors are hidden.
- Aerodynamic analysis resamples smooth fuselages, includes winglets, and
  translates root fairings more faithfully. The reference results are
  updated.

## [0.3.0] - 2026-12-13

### Added

- **Boom** and **Pod** airframe components with attachment anchors exposed to
  formulas, bilateral mirroring support, and inclusion in aerodynamic drag
  analysis.
- **Root Fairing** subpart component for wing–fuselage transitions and a
  **Raked** tip cap shape for lifting surfaces.
- **Point** (with tangent dome end condition) and **Super Ellipse** section
  profiles, plus rolling-ball end fillets for fuselage and pod end sections.
- Bilateral propulsor symmetry for twin motors attached to mirrored parent
  surfaces.
- Three control surface hinge modes (constant ratio, constant chord, and
  root-referenced fixed sweep).
- **ViewCube** navigation overlay in the 3D Viewer with home, fit-view, and
  90° roll controls, screen-space anti-aliased wireframe lines (8× MSAA), and
  crease-aware smooth loft shading.
- IBM Carbon shell icons, redesigned 2.5D model/analysis toolbar icons, and
  standardized Project Explorer context menus with grouped **Add** actions.
- Website and documentation links in the **About** dialog.

### Changed

- The main window draws its own Carbon title bar instead of the system frame:
  the application icon, the menus, the centred window title and the minimize,
  maximize and close buttons in one 40 px row. Drag the bar to move the
  window, double-click it to maximize or restore, and drag an edge to resize.
- Key/value property tables no longer show a **Property / Value** column
  header; the section title names the table. Panel title bars are Carbon panel
  headers.
- Studio is drawn in IBM Carbon: a Qt style painting Carbon's controls,
  tables and trees without style sheets, and the bundled IBM Plex fonts. Pick
  one of Carbon's four themes -- White, Gray 10, Gray 90 or Gray 100 (the
  default) -- under **View > Theme** or **Settings > Appearance**; the change
  applies at once. The Native, Blender, GitHub, Monokai and Nord themes, the
  Inter font and the `qt-themes` dependency are removed.
- Panels follow Carbon's layers: the window shell (title bar, toolbar, status
  bar, the gaps between panels) is the theme's background, every panel one
  layer above it, and the fields on a panel one more. Section titles sit on
  the panel without a band, and menus show no access-key underlines.
- Panels are divided by a 1 px line on the panel surface instead of a dark
  gap. Tabbed panels (3D Viewer and Result) show 32 px tabs on top in place
  of their title bars; a panel standing alone keeps its title bar.
- Section, page and chart titles name one thing, without "&": for example
  winglet **Orientation** and **Scaling**, Settings **Validation** and
  **Units**, the expression dialog's **Insert**, the explorer's **Formulas**,
  and the **Battery Load**, **Thrust Balance** and **Throttle** charts. Bold
  text uses Carbon's semibold weight, the weight bundled with Studio.
- Filled buttons write their label and icon in `text-on-color` in every
  theme, so they stay readable in the light themes.
- Tool bars and the status bar share the panels' layer; the 3D Viewer's
  background sits a step darker than the panels around it.
- Dialogs are Carbon modals: a `layer-01` surface with Studio's own title bar
  (title and close button; drag to move, drag an edge to resize) instead of the
  system frame, and their OK, Cancel and Close buttons carry no icons.
- Editor sections share one title, written as a Carbon data table title above
  the section's tables; section titles and the component property tabs show no
  icons.
- Lifting surface airfoils are typed in as a NACA 4- or 5-digit code (`2412`
  or `NACA 2412`), or loaded from a .dat coordinates file with **Load .dat…**.
- The lifting surface **Sections** table lists only each section's **Span**
  and **Chord**. The selected section is edited below it: its own planform
  table, where two of Span, Tip Chord, Area, Taper Ratio and Aspect Ratio are
  drivers (formulas included), its Sweep, Dihedral and Twist, and its tip
  airfoil, plus the root airfoil on section 1.
- The fuselage and pod **Sections** tables show **#**, **Profile**, **X**,
  **Width** and **Height** columns, with the length unit in the headers,
  instead of a combined size such as "94.7 × 98.6 mm". A point profile shows
  "—" and profile names are capitalized ("Super Ellipse").
- Fuselage and pod **Polygon** profiles are regular polygons of 3 to 12
  **Sides** with a vertex or a flat edge up (**Orientation**), sized by linked
  **Diameter**, **Edge Length**, **Width** and **Height**, and a **Corner
  Radius**. The vertex table is gone; Studio builds the corner points the
  engine receives. Polygons saved as corner points open as a regular polygon
  with as many corners (3 to 12) and the same outer size, and the project is
  marked modified.
- The **Winglet** component is now a **Tip Cap**, whose **Shape** in General
  is Round, Sharp, Raked or Winglet. Add it from a lifting surface's
  right-click menu (**Add Tip Cap**); a surface without one ends flat. Projects
  with a winglet or a wing tip cap setting open with a Tip Cap in its place and
  are marked modified. Plugins can register such rewrites of older project
  data with `StudioAPI.register_project_upgrader`.
- The lifting surface **Planform** table has no header: each value's driver
  check box sits before its name, drivers are edited in number cells and the
  calculated values are read-only cells in the same column, so numbers and
  units line up. Driver names are no longer bold, and **Mean Aerodyn Chord
  (MAC)** reads **MAC**. Read-only number cells everywhere are drawn as
  Carbon read-only fields.
- Master-detail **Lifting Surface** editor with **All Surface** summary,
  per-section 3-driver planform editing, and shared sweep/twist reference
  settings.
- Analysis results open all plots of a sweep in a single 2×3 grid tab and stack
  all tables in a single tab.
- Constraint **Status** shows a concise state (`Passed`, `Violated`, `Error`,
  `Disabled`) with a dedicated explanation box showing evaluated values and
  margin or excess.
- All confirmation and warning dialogs use Carbon-framed `MessageDialog`
  windows, sliders are painted in Carbon style, and text across Studio uses
  unified Carbon `TextRole` tokens.
- The status bar shows a progress bar only while a background task is running.

### Fixed

- Resampled root fairings and allocated VLM/LLT spanwise panels proportionally
  to prevent alpha sweep instability; accounted for baseline elevator deflection
  in linear trim and honored typed airfoil specs in Airfoil Analysis.
- Fixed mirrored control surface envelopes, mirrored lifting surfaces in
  aerodynamics, mirrored CG markers, central mirrored Steiner inertia for twin
  components, unique control surface IDs, winglet trailing-edge closure, and
  stale attachment anchor cleanup.
- Preserved IBM Plex fonts in tables, headers, and menus after switching
  themes, guarded engineering unit formatting against NaN/infinity, rolled back
  multi-step expression cycles cleanly, and resolved live components by ID on
  undo/redo.

### Removed

- The fuselage and pod 2D section inspector (**Inspect & Edit 2D Section...**).
  Section profiles are edited in the editor's **Section Properties** table.
- The lifting surface **Airfoil Selector & Manager** dialog, with its preset
  library, NACA generator and **Apply to All Stations**, and the airfoil
  presets' categories, which only that dialog used.
- The lifting surface **Section Profiles** section; the selected section's
  block holds its airfoils.
- The lifting surface editor's **End Caps** and **Control Surfaces** sections.
  The tip is shaped on the Tip Cap component and control surfaces are edited
  and added from the Project Explorer.

## [0.2.1] - 2026-11-29

### Added

- Whole-fuselage scaling for length, width, height, and corner radii.
- Add Control Surface action directly in the lifting surface context menu.

### Changed

- Subtle light-gray cell selection styling in the native theme using Qt's native
  table palette.
- Analysis Tables and Plots groups in Project Explorer start collapsed by default.

### Fixed

- Preserve the bundled Inter font across theme switches and Settings updates,
  and preserve dock layout after leaving maximize or full-screen mode.
- Prevent winglet loft overhang past the root plane with a smooth
  curvature-limited bend.
- Make analysis cancellation responsive across solvers and the Task UI.
- Close open Result panes automatically when the corresponding analysis or plot
  is deleted.
- Preserve Project Explorer tree expansion state across refreshes and deletions.

## [0.2.0] - 2026-11-23

### Breaking changes

- Project files record a format version (`format_version`, currently `1.0`)
  and the Studio version that saved them. Files without a format version, such
  as those saved by 0.1.0, no longer open. To open one, add
  `"format_version": "1.0"` to its `project.json` (inside the `.suav` archive).
- The workspaces are gone: Studio has one window with a toolbar, the Project
  Explorer, Properties, the 3D Viewer and the Result area.
- AeroSandbox is a regular dependency; the `aerodynamics` extra is removed.
  Install with `uv sync --locked`.
- Components are drawn in their own color, gray by default. The fixed color
  palette (yellow wings, red control surfaces) is gone.

### Added

- Analyses as part of the project: Alpha Sweep, Beta Sweep, Control
  Deflection and Operating Point (aerodynamics), Throttle Sweep, Airspeed Sweep
  and Operating Point (propulsion), and Flight Performance, each with tables,
  plots and a results summary.
- Flight Performance: the level-flight envelope with power, climb, endurance
  and range.
- An analysis can be added and run only when the design has what it needs,
  such as a control surface for Control Deflection, which deflects one chosen
  control surface.
- Electric propulsion components: propulsors with motors and propellers from a
  catalog, and batteries built from chemistry profiles.
- Lifting surfaces edited as a root and sections, with planform drivers and
  formulas.
- A color for every component, set in the Transform tab or from the Project
  Explorer menu.
- Formulas in the Mass tab and in airfoil shaping, tip cap and polygon vertex
  fields; plugin features such as structural skins in formulas and in the
  Formula Assistant.
- A new isometric icon set and one toolbar per workflow stage.
- Documentation for every modeling page and analysis, and a guide to writing
  plugins.

### Changed

- Aerodynamic coefficients, the drag breakdown, the static margin and Flight
  Performance use one reference: the main wing's planform area, span and mean
  aerodynamic chord.
- Sweep stability is evaluated at zero angle of attack (Alpha Sweep) and zero
  sideslip (Beta Sweep).
- Control surface area, area ratio and the aerodynamic hinge follow the hinge
  line drawn in the 3D Viewer.
- NACA airfoils use the same point order as imported airfoils and keep their
  open trailing edge.
- Battery series and parallel counts are limited by the model (32S, 64P), and
  out-of-range values are reported instead of crashing the editor.

### Fixed

- Deflected ailerons and mixed ruddervator commands no longer split a wing
  into two halves of half the aspect ratio in AeroBuildup.
- The Mass tab no longer counts control surfaces twice, keeps formulas, and
  stores only the edited value.
- Propulsor and battery masses follow formula changes.
- Constraints and formulas on measured geometry evaluate in the constraint
  status, the Problems list, and when a project opens or is saved.
- The Formula Assistant only inserts names the formula engine evaluates.

### Removed

- Settings that nothing used: the default loft method, the viewport palette,
  and the PyThrust data folder setting (use `PYTHRUST_DATA_DIR`).

## [0.1.0] - 2026-09-16

First public release.

[Unreleased]: https://github.com/Setuav/Studio/compare/v0.4.1...HEAD
[0.4.1]: https://github.com/Setuav/Studio/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/Setuav/Studio/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/Setuav/Studio/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/Setuav/Studio/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/Setuav/Studio/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Setuav/Studio/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Setuav/Studio/releases/tag/v0.1.0
