"""Analysis tables and plots, opened as tabs of the view area."""

from __future__ import annotations

from .chart_panel import AnalysisChartPanel
from .result_group_view import ResultDockWidget, ResultGroupView
from .result_views import ResultViews
from .table_panel import AnalysisTablePanel

__all__ = [
    "AnalysisChartPanel",
    "AnalysisTablePanel",
    "ResultDockWidget",
    "ResultGroupView",
    "ResultViews",
]
