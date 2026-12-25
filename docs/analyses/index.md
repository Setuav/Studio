# Analyses

An analysis is a set of parameters saved in the project, together with the
result of its latest run. Every analysis works the same way, whichever plugin
provides it.

```mermaid
flowchart LR
    add["Add from the toolbar"] --> set["Set parameters<br/>in Properties"]
    set --> run["Run Analysis"]
    run --> res["Tables and plots<br/>under the analysis"]
    res -->|change the model or parameters| set
```

## Available analyses

| Group | Analysis | Computes |
|---|---|---|
| [Aerodynamics](aerodynamics.md) | Alpha Sweep | Lift, drag and pitching moment over an angle-of-attack range, and the static margin. |
| | Beta Sweep | Side force, rolling and yawing moments over a sideslip range. |
| | Control Deflection | Forces and moments over a control surface's deflection range. |
| | Aerodynamic Operating Point | Forces, moments, coefficients, and the static margin at one flight condition. |
| [Propulsion](propulsion.md) | Throttle Sweep | Thrust, current, power and efficiencies over the throttle range. |
| | Airspeed Sweep | The same quantities over an airspeed range at one throttle. |
| | Propulsion Operating Point | The powertrain at one throttle and airspeed. |
| [Flight Performance](flight-performance.md) | Flight Performance | The level-flight envelope: power, climb, endurance and range. |

Two tools work outside the project's analyses: **Tools → Aerodynamics →
Airfoil Analysis** analyzes a single airfoil, and **Tools → Electrical
Propulsion → Component Database** browses the motor and propeller catalog.

## Add and run an analysis

[![A Flight Performance analysis, with the steps numbered](images/analysis.webp)](images/analysis.webp)

1. Click an analysis button in the **Analysis** group of the toolbar. The
   analysis appears under **Analyses** in the Project Explorer, numbered when
   the name is taken, and becomes the current analysis. A button is disabled
   while the design lacks what the analysis needs: a lifting surface for the
   aerodynamic and flight performance analyses, also a control surface for
   Control Deflection, and a propulsor and a battery for the propulsion
   analyses.
2. Set its parameters in the Properties panel. Like other numeric fields they
   accept formulas; see [Parametric Model](../user-guide/parametric-model.md).
3. Click **Run Analysis** in the toolbar, or right-click the analysis and
   choose **Run Analysis**. The toolbar button runs the current analysis.
4. Open its **Tables** and **Plots**, which a finished run adds under the
   analysis.

The status bar reports the start, the end, and any error, and shows an inline
progress bar with a cancel button while an analysis runs. The Task Manager
(**Ctrl+T**) lists all running and completed analyses and can cancel them.

!!! note
    An analysis evaluates the model as it is when it starts. After you change
    the aircraft, run the analysis again to update its results.

## Results

Results are saved with the project.

- **Tables** list every computed point with its unit. Clicking **Tables** (or
  right-clicking and choosing **Open All Tables**) opens every table of the
  analysis stacked vertically in one tab; clicking a single table opens it in
  its own tab. **Export CSV** saves a table.
- **Plots** draw columns of a table. Clicking **Plots** (or right-clicking and
  choosing **Open All Plots**) opens all plots of the analysis together in one
  tab as a 2×3 grid; clicking a single plot opens it in its own tab.
  Right-click **Plots** for **Add Plot…**, which builds a plot from any columns
  of a table.
- The **Results Summary**, shown in the Properties panel when you select the
  analysis, lists the key values of the run, such as the maximum lift
  coefficient or the maximum range.

[![The plots of a Flight Performance analysis](images/plots.webp)](images/plots.webp)

[![The envelope table of a Flight Performance analysis](images/tables.webp)](images/tables.webp)

!!! warning "Notes in the summary"
    A summary may end with one or more **Note** rows. They name a limit of the
    run that affects its accuracy, for example a mirrored surface the
    aerodynamic model had to split. Read them before you use the numbers.

Values with a physical quantity follow the display units chosen in **Edit →
Settings → Units**. **Precision** there sets how many significant digits results
show: 4, 5, 6 or all of them. It changes only what is shown: a result is kept,
and exported to CSV, with every digit.
