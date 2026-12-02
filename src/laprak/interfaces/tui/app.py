"""Textual operator console with stale-watermark banner and Decision Inbox resolution."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Footer, Header, Static, TabbedContent, TabPane

from laprak.contracts import ResultStatus
from laprak.domain.errors import DomainError

if TYPE_CHECKING:
    from laprak.interfaces.sdk.client import AdaptiveReportOverview, LaprakClient


class LaprakOperatorApp(App[None]):
    """Keyboard-first mission console displaying task DAG, Decision Inbox, and stale watermarks."""

    TITLE = "LAPRAK Operator Console"
    SUB_TITLE = "Single-Authority Pipeline & Decision Inbox"

    CSS = """
    Screen {
        background: #12161B;
        color: #E6EDF3;
    }
    #summary-bar {
        background: #1B222A;
        border: solid #30363D;
        padding: 0 1;
        height: auto;
        margin: 1 1 0 1;
        color: #E6EDF3;
    }
    #stale-banner {
        background: #2D2208;
        border: solid #D29922;
        color: #F0C674;
        padding: 0 1;
        margin: 1 1 0 1;
        height: auto;
        display: none;
    }
    #stale-banner.visible {
        display: block;
    }
    #status-banner {
        background: #1B222A;
        border: solid #58A6FF;
        color: #E6EDF3;
        padding: 0 1;
        margin: 0 1;
        height: auto;
    }
    #status-banner.error {
        background: #2D1215;
        border: solid #F85149;
        color: #FFDCD7;
    }
    TabbedContent {
        margin: 1;
        height: 1fr;
    }
    DataTable {
        height: 1fr;
        border: solid #30363D;
    }
    DataTable:focus, Button:focus, Tab:focus {
        border: solid #58A6FF;
    }
    .empty-hint {
        padding: 1;
        color: #9FB1C6;
    }
    #inbox-actions {
        height: auto;
        padding: 1 0;
    }
    Button {
        margin-right: 1;
        background: #21262D;
        color: #E6EDF3;
        border: solid #30363D;
    }
    Button.primary {
        background: #1F6FEB;
        color: #FFFFFF;
        border: solid #58A6FF;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh_view", "Refresh"),
        Binding("1", "show_tab('tab-tasks')", "Tasks"),
        Binding("2", "show_tab('tab-decisions')", "Inbox"),
        Binding("3", "show_tab('tab-gaps')", "Gaps"),
        Binding("a", "resolve_first_decision", "Approve Top"),
        Binding("x", "clear_banner", "Clear Alert"),
    ]

    def __init__(
        self,
        *,
        client: LaprakClient,
        report_id: str,
        initial_seen_watermark: int | None = None,
    ) -> None:
        super().__init__()
        self._client = client
        self._report_id = report_id
        self._loaded_watermark: int = initial_seen_watermark or 0
        self._loaded_decisions: list[dict[str, Any]] = []
        self._loaded_overview: AdaptiveReportOverview | None = None

    @property
    def last_status_message(self) -> str:
        return self._status_text

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Loading report overview...", id="summary-bar")
        yield Static(
            "[STALE WATERMARK] Canonical state advanced behind this view; press [r] to refresh.",
            id="stale-banner",
        )
        with TabbedContent(initial="tab-tasks", id="main-tabs"):
            with TabPane("1 Tasks & Gates", id="tab-tasks"):
                yield DataTable(id="tasks-table", cursor_type="row")
                yield Static("", id="tasks-empty", classes="empty-hint")
            with TabPane("2 Decision Inbox", id="tab-decisions"), Vertical():
                yield DataTable(id="decisions-table", cursor_type="row")
                yield Static("", id="decisions-empty", classes="empty-hint")
                with Horizontal(id="inbox-actions"):
                    yield Button(
                        "Approve First Pending [a]",
                        id="btn-approve-first",
                        classes="primary",
                    )
                    yield Button("Refresh View [r]", id="btn-refresh")
            with TabPane("3 Gaps & Blockers", id="tab-gaps"):
                yield DataTable(id="gaps-table", cursor_type="row")
                yield Static("", id="gaps-empty", classes="empty-hint")
        yield Static("[READY] Press r to refresh, 1/2/3 to switch panes.", id="status-banner")
        yield Footer()

    def on_mount(self) -> None:
        self._status_text = ""
        tasks_tbl = self.query_one("#tasks-table", DataTable)
        tasks_tbl.add_columns("Task ID", "State", "Kind", "Risk")
        dec_tbl = self.query_one("#decisions-table", DataTable)
        dec_tbl.add_columns("Decision ID", "Status", "Prompt", "Options")
        gaps_tbl = self.query_one("#gaps-table", DataTable)
        gaps_tbl.add_columns("Gap ID", "Severity", "Status", "Reason")
        self.load_snapshot()

    def _set_status(self, message: str, *, is_error: bool = False) -> None:
        self._status_text = message
        banner = self.query_one("#status-banner", Static)
        banner.update(message)
        if is_error:
            banner.add_class("error")
        else:
            banner.remove_class("error")

    def check_stale_watermark(self) -> bool:
        """Compare loaded snapshot watermark against live store watermark cleanly."""
        live_overview = self._client.get_report_overview(self._report_id)
        is_stale = (
            live_overview.projection_watermark > self._loaded_watermark
            or live_overview.report_state == "stale"
        )
        stale_widget = self.query_one("#stale-banner", Static)
        if is_stale:
            stale_widget.update(
                f"[STALE WATERMARK] Loaded watermark={self._loaded_watermark}, "
                f"live watermark={live_overview.projection_watermark} "
                f"(report={live_overview.report_state}). Press [r] to refresh."
            )
            stale_widget.add_class("visible")
        else:
            stale_widget.remove_class("visible")
        return is_stale

    def load_snapshot(self) -> None:
        """Load fresh report overview, task rows, pending decisions, and gaps."""
        try:
            overview = self._client.get_report_overview(self._report_id)
        except (DomainError, OSError, RuntimeError, ValueError) as exc:
            self._set_status(
                f"[ERROR] Could not load report {self._report_id!r}: {exc}",
                is_error=True,
            )
            return

        self._loaded_overview = overview
        self._loaded_watermark = overview.projection_watermark
        self._loaded_decisions = [dict(d) for d in overview.pending_decisions]

        pct = int(overview.coverage_ratio * 100)
        summary = self.query_one("#summary-bar", Static)
        summary.update(
            f"Report: {overview.report_id} | State: [{overview.report_state.upper()}] | "
            f"Watermark: {overview.projection_watermark} | "
            f"Verified: {overview.verified_tasks}/{overview.total_tasks} ({pct}%) | "
            f"Open Gaps: {len(overview.open_gaps)} | "
            f"Pending Decisions: {len(overview.pending_decisions)}"
        )

        stale_widget = self.query_one("#stale-banner", Static)
        if overview.report_state == "stale":
            stale_widget.add_class("visible")
        else:
            stale_widget.remove_class("visible")

        tasks_tbl = self.query_one("#tasks-table", DataTable)
        tasks_tbl.clear()
        for t in overview.tasks:
            tasks_tbl.add_row(
                str(t.get("task_id", "")),
                f"[{str(t.get('state', '')).upper()}]",
                str(t.get("kind", "")),
                str(t.get("risk", "")),
            )
        self.query_one("#tasks-empty", Static).update(
            ""
            if overview.tasks
            else "No tasks planned yet. Run 'laprak task add' to plan the report DAG."
        )

        dec_tbl = self.query_one("#decisions-table", DataTable)
        dec_tbl.clear()
        for d in self._loaded_decisions:
            opts_raw = d.get("options_json") or d.get("options")
            dec_tbl.add_row(
                str(d.get("decision_id", "")),
                f"[{str(d.get('status', '')).upper()}]",
                str(d.get("prompt", "")),
                ", ".join(str(x) for x in _as_str_list(opts_raw)),
            )
        self.query_one("#decisions-empty", Static).update(
            "" if self._loaded_decisions else "No pending decisions in Decision Inbox."
        )

        gaps_tbl = self.query_one("#gaps-table", DataTable)
        gaps_tbl.clear()
        for g in overview.open_gaps:
            gaps_tbl.add_row(
                str(g.get("gap_id", "")),
                f"[{str(g.get('severity', '')).upper()}]",
                f"[{str(g.get('status', '')).upper()}]",
                str(g.get("reason", "")),
            )
        self.query_one("#gaps-empty", Static).update(
            "" if overview.open_gaps else "No open gaps or hard blockers recorded."
        )
        self._set_status(
            f"[OK] Loaded report {overview.report_id!r} at wm={overview.projection_watermark}."
        )

    def action_refresh_view(self) -> None:
        self.load_snapshot()

    def action_show_tab(self, tab_id: str) -> None:
        self.query_one("#main-tabs", TabbedContent).active = tab_id

    def action_clear_banner(self) -> None:
        self._set_status("[READY] Alert cleared.")

    def action_resolve_first_decision(self) -> None:
        """Resolve top pending decision using loaded base_revisions (fails on stale revision)."""
        if not self._loaded_decisions:
            self._set_status("[INFO] No pending decisions to approve.")
            return
        dec = self._loaded_decisions[0]
        did = str(dec["decision_id"])
        opts = _as_str_list(dec.get("options_json") or dec.get("options"))
        if not opts:
            self._set_status(f"[ERROR] Decision {did!r} has no selectable options.", is_error=True)
            return
        raw_revs = dec.get("base_revisions_json") or dec.get("base_revisions")
        base_revs: dict[str, int] = {}
        if isinstance(raw_revs, dict):
            raw_map: dict[object, object] = raw_revs
            base_revs = {str(k): int(str(v)) for k, v in raw_map.items()}
        elif isinstance(raw_revs, str):
            import json

            parsed = json.loads(raw_revs)
            if isinstance(parsed, dict):
                parsed_dict: dict[object, object] = parsed
                base_revs = {str(k): int(str(v)) for k, v in parsed_dict.items()}

        res = self._client.resolve_decision(
            decision_id=did,
            selected_option=opts[0],
            expected_base_revisions=base_revs,
        )
        if res.status == ResultStatus.ACCEPTED:
            self.load_snapshot()
            self._set_status(f"[VERIFIED] Decision {did!r} resolved with option {opts[0]!r}.")
            return
        reason = res.diagnostics[0].reason if res.diagnostics else str(res.blockers)
        code = res.diagnostics[0].code if res.diagnostics else res.status.value.upper()
        self.check_stale_watermark()
        self._set_status(
            f"[{code}] Could not resolve {did!r}: {reason} (press r to refresh)",
            is_error=True,
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-approve-first":
            self.action_resolve_first_decision()
        elif event.button.id == "btn-refresh":
            self.action_refresh_view()


def _as_str_list(val: object) -> list[str]:
    if isinstance(val, (list, tuple)):
        seq: list[object] | tuple[object, ...] = val
        return [str(x) for x in seq]
    if isinstance(val, str):
        import json

        try:
            parsed = json.loads(val)
            if isinstance(parsed, list):
                seq2: list[object] = parsed
                return [str(x) for x in seq2]
        except ValueError:
            pass
    return []
