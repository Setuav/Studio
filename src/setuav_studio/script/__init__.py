"""Projects as values, for scripts: opened, copied, changed, analysed and saved.

    from setuav_studio import Angle, Formula, Length, Project, run_all
    from setuav_studio.analyses import LevelFlight
    from setuav_studio.components import LiftingSurface

    talon = Project.open("talon.suav")
    talon.half_span = Length.mm(700)
    talon.main_wing.span = Formula(2 * talon.half_span)
    talon.fin = LiftingSurface(span=Length.mm(300), attach_to=talon.fuselage)
    talon.cruise = LevelFlight(alpha_step=Angle.deg(2))

    variants = []
    for half_span in (600, 675, 750):
        variant = talon.copy()
        variant.half_span = Length.mm(half_span)
        variants.append(variant)
    results = run_all([variant.cruise for variant in variants])

What a script does goes through the operations, as what the user interface, the
command line and MCP do.
"""

from .project import Project
from .results import Result
from .runs import run_all

__all__ = ["Project", "Result", "run_all"]
