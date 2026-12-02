"""Textual operator console with stale-watermark banner, theme toggle, and Decision Inbox."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Footer, Header, Static, TabbedContent, TabPane

from itera_lab_report.contracts import ResultStatus
from itera_lab_report.domain.errors import DomainError

if TYPE_CHECKING:
    from textual import events

    from itera_lab_report.interfaces.sdk.client import AdaptiveReportOverview, IteraLabReportClient

_COMPACT_BREAKPOINT_COLS = 76


class IteraLabReportOperatorApp(App[None]):
    """Keyboard-first mission console displaying task DAG, Decision Inbox, and stale watermarks."""

    TITLE = "ITERA Lab Report Operator Console"
    SUB_TITLE = "Single-Authority Pipeline & Decision Inbox"

    CSS = """
    Screen {
        background: #0D1117;
        color: #F0F6FC;
    }
    #summary-bar {
        background: #161B22;
        border: solid #7D8590;
        padding: 0 1;
        height: auto;
        margin: 1 1 0 1;
        color: #F0F6FC;
    }
    #stale-banner {
        background: #2D2208;
        border: solid #D29922;
        color: #F2CC60;
        padding: 0 1;
        margin: 1 1 0 1;
        height: auto;
        display: none;
    }
    #stale-banner.visible {
        display: block;
    }
    #status-banner {
        background: #161B22;
        border: solid #58A6FF;
        color: #F0F6FC;
        padding: 0 1;
        margin: 0 1;
        height: auto;
    }
    #status-banner.error {
        background: #3B1219;
        border: solid #F85149;
        color: #FFDCD7;
    }
    TabbedContent {
        margin: 1;
        height: 1fr;
    }
    DataTable {
        height: 1fr;
        border: solid #7D8590;
    }
    DataTable:focus, Button:focus, Tab:focus {
        border: solid #58A6FF;
    }
    .empty-hint {
        padding: 1;
        color: #C9D1D9;
    }
    #inbox-actions {
        height: auto;
        padding: 1 0;
    }
    Button {
        margin-right: 1;
        background: #21262D;
        color: #F0F6FC;
        border: solid #7D8590;
    }
    Button.primary {
        background: #0B5394;
        color: #FFFFFF;
        border: solid #58A6FF;
    }

    Screen.compact #inbox-actions {
        layout: vertical;
    }
    Screen.compact #inbox-actions Button {
        width: 100%;
        margin-right: 0;
        margin-bottom: 1;
    }

    Screen.light {
        background: #F6F8FA;
        color: #1F2328;
    }
    Screen.light #summary-bar {
        background: #FFFFFF;
        border: solid #57606A;
        color: #1F2328;
    }
    Screen.light #stale-banner {
        background: #FFF8C5;
        border: solid #4D2D00;
        color: #4D2D00;
    }
    Screen.light #status-banner {
        background: #FFFFFF;
        border: solid #0969DA;
        color: #1F2328;
    }
    Screen.light #status-banner.error {
        background: #FFEBE9;
        border: solid #82071E;
        color: #82071E;
    }
    Screen.light DataTable {
        border: solid #57606A;
    }
    Screen.light DataTable:focus,
    Screen.light Button:focus,
    Screen.light Tab:focus {
        border: solid #0969DA;
    }
    Screen.light .empty-hint {
        color: #424A53;
    }
    Screen.light Button {
        background: #EAECEF;
        color: #1F2328;
        border: solid #57606A;
    }
    Screen.light Button.primary {
        background: #0550AE;
        color: #FFFFFF;
        border: solid #0969DA;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh_view", "Refresh"),
        Binding("1", "show_tab('tab-tasks')", "Tasks"),
        Binding("2", "show_tab('tab-decisions')", "Inbox"),
        Binding("3", "show_tab('tab-gaps')", "Gaps"),
        Binding("a", "resolve_selected_decision(0)", "Approve"),
        Binding("d", "resolve_selected_decision(1)", "Alt/Reject"),
        Binding("t", "toggle_theme", "Theme"),
        Binding("x", "clear_banner", "Clear Alert"),
    ]

    def __init__(
        self,
        *,
        client: IteraLabReportClient,
        report_id: str,
        initial_seen_watermark: int | None = None,
    ) -> None:
        super().__init__()
        self._client = client
        self._report_id = report_id
        self._loaded_watermark: int = initial_seen_watermark or 0
        self._loaded_decisions: list[dict[str, Any]] = []
        self._loaded_overview: AdaptiveReportOverview | None = None
        self._status_text = ""

    @property
    def last_status_message(self) -> str:
        """Return latest status banner text for operator diagnostics and tests."""
        return self._status_text

    @property
    def is_light_theme(self) -> bool:
        """Return True when the reversible light theme is active."""
        return self.screen.has_class("light")

    @property
    def is_compact_layout(self) -> bool:
        """Return True when action controls stack vertically below breakpoint width."""
        return self.screen.has_class("compact")

    def compose(self) -> ComposeResult:
        """Build summary bar, stale alert, tabbed tables, action controls, and status banner."""
        yield Header()
        yield Static("[LOADING] Reading report overview...", id="summary-bar", markup=False)
        yield Static(
            "[STALE WATERMARK] Canonical state advanced behind this view; press [r] to refresh.",
            id="stale-banner",
            markup=False,
        )
        with TabbedContent(initial="tab-tasks", id="main-tabs"):
            with TabPane("1 Tasks & Gates", id="tab-tasks"):
                yield DataTable(id="tasks-table", cursor_type="row")
                yield Static("", id="tasks-empty", classes="empty-hint", markup=False)
            with TabPane("2 Decision Inbox", id="tab-decisions"), Vertical():
                yield DataTable(id="decisions-table", cursor_type="row")
                yield Static("", id="decisions-empty", classes="empty-hint", markup=False)
                with Horizontal(id="inbox-actions"):
                    yield Button(
                        "Approve Row [a]",
                        id="btn-approve-first",
                        classes="primary",
                    )
                    yield Button("Alt Option [d]", id="btn-alt-selected")
                    yield Button("Refresh [r]", id="btn-refresh")
                    yield Button("Theme [t]", id="btn-theme")
            with TabPane("3 Gaps & Blockers", id="tab-gaps"):
                yield DataTable(id="gaps-table", cursor_type="row")
                yield Static("", id="gaps-empty", classes="empty-hint", markup=False)
        yield Static(
            "[READY] Keys: 1/2/3 tabs, r refresh, t theme, a/d resolve decision.",
            id="status-banner",
            markup=False,
        )
        yield Footer()

    def on_mount(self) -> None:
        """Initialize columns, apply responsive layout class, and load overview state."""
        self._sync_responsive_layout(self.size.width)
        tasks_tbl = self.query_one("#tasks-table", DataTable)
        tasks_tbl.add_columns("Task ID", "State", "Kind", "Risk")
        dec_tbl = self.query_one("#decisions-table", DataTable)
        dec_tbl.add_columns("Decision ID", "Status", "Prompt", "Options")
        gaps_tbl = self.query_one("#gaps-table", DataTable)
        gaps_tbl.add_columns("Gap ID", "Severity", "Status", "Reason")
        self.load_snapshot()

    def on_resize(self, event: events.Resize) -> None:
        """Toggle compact stacked controls when terminal width narrows below breakpoint."""
        self._sync_responsive_layout(event.size.width)

    def _sync_responsive_layout(self, width: int) -> None:
        if width < _COMPACT_BREAKPOINT_COLS:
            self.screen.add_class("compact")
        else:
            self.screen.remove_class("compact")

    def _set_status(self, message: str, *, is_error: bool = False) -> None:
        self._status_text = message
        banner = self.query_one("#status-banner", Static)
        banner.update(message)
        if is_error:
            banner.add_class("error")
        else:
            banner.remove_class("error")

    def _selected_decision_index(self) -> int:
        if not self._loaded_decisions:
            return 0
        dec_tbl = self.query_one("#decisions-table", DataTable)
        row_idx = int(dec_tbl.cursor_row) if dec_tbl.cursor_row >= 0 else 0
        return min(row_idx, len(self._loaded_decisions) - 1)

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
        """Show explicit loading indicator, fetch canonical state, and render tables or error."""
        summary = self.query_one("#summary-bar", Static)
        summary.update(f"[LOADING] Refreshing overview for {self._report_id}...")

        try:
            overview = self._client.get_report_overview(self._report_id)
        except (DomainError, OSError, RuntimeError, ValueError) as exc:
            self._loaded_overview = None
            self._loaded_decisions = []
            for table_id in ("#tasks-table", "#decisions-table", "#gaps-table"):
                self.query_one(table_id, DataTable).clear()
            err_hint = f"Unavailable while loading {self._report_id!r}; press [r] to retry."
            for hint_id in ("#tasks-empty", "#decisions-empty", "#gaps-empty"):
                self.query_one(hint_id, Static).update(err_hint)
            summary.update(
                f"[ERROR] Failed to load report {self._report_id!r}; press [r] to retry."
            )
            self._set_status(
                f"[ERROR] Could not load report {self._report_id!r}: {exc}",
                is_error=True,
            )
            return

        self._loaded_overview = overview
        self._loaded_watermark = overview.projection_watermark
        self._loaded_decisions = [dict(d) for d in overview.pending_decisions]

        pct = int(overview.coverage_ratio * 100)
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
            else "No tasks planned yet. Run 'itera-lab-report task add' to plan the report DAG."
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
        """Reload report projection overview from Authority."""
        self.load_snapshot()

    def action_show_tab(self, tab_id: str) -> None:
        """Switch active tab pane via numeric shortcut."""
        self.query_one("#main-tabs", TabbedContent).active = tab_id

    def action_toggle_theme(self) -> None:
        """Switch between high-contrast dark and light themes."""
        if self.screen.has_class("light"):
            self.screen.remove_class("light")
            self._set_status("[THEME] Active palette: dark.")
        else:
            self.screen.add_class("light")
            self._set_status("[THEME] Active palette: light.")

    def action_clear_banner(self) -> None:
        """Clear transient alert text in status banner."""
        self._set_status("[READY] Alert cleared.")

    def action_resolve_selected_decision(self, option_index: int = 0) -> None:
        """Resolve highlighted pending decision row with option at ``option_index``."""
        if not self._loaded_decisions:
            self._set_status("[INFO] No pending decisions to resolve.")
            return
        idx = self._selected_decision_index()
        dec = self._loaded_decisions[idx]
        did = str(dec["decision_id"])
        opts = _as_str_list(dec.get("options_json") or dec.get("options"))
        if not opts:
            self._set_status(f"[ERROR] Decision {did!r} has no selectable options.", is_error=True)
            return
        if option_index < 0 or option_index >= len(opts):
            self._set_status(
                f"[ERROR] Decision {did!r} has no secondary option index {option_index}.",
                is_error=True,
            )
            return
        chosen = opts[option_index]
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
        base_revs.setdefault(f"decision:{did}", 1)
        base_revs.setdefault(f"report:{self._report_id}", 1)

        res = self._client.resolve_decision(
            decision_id=did,
            selected_option=chosen,
            expected_base_revisions=base_revs,
        )
        if res.status == ResultStatus.ACCEPTED:
            self.load_snapshot()
            self._set_status(f"[VERIFIED] Decision {did!r} resolved with option {chosen!r}.")
            return
        reason = res.diagnostics[0].reason if res.diagnostics else str(res.blockers)
        code = res.diagnostics[0].code if res.diagnostics else res.status.value.upper()
        self.check_stale_watermark()
        self._set_status(
            f"[{code}] Could not resolve {did!r}: {reason} (press r to refresh)",
            is_error=True,
        )

    def action_resolve_first_decision(self) -> None:
        """Alias approving the currently selected row option 0."""
        self.action_resolve_selected_decision(0)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Announce available actions when operator confirms a Decision Inbox row with Enter."""
        if event.data_table.id != "decisions-table" or not self._loaded_decisions:
            return
        idx = min(max(0, int(event.cursor_row)), len(self._loaded_decisions) - 1)
        dec = self._loaded_decisions[idx]
        opts = _as_str_list(dec.get("options_json") or dec.get("options"))
        primary = opts[0] if opts else "Approve"
        secondary = f" / [d] {opts[1]}" if len(opts) > 1 else ""
        self._set_status(f"[SELECTED] {dec['decision_id']}: press [a] {primary}{secondary}.")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Dispatch inbox and toolbar button clicks to their keyboard equivalents."""
        if event.button.id == "btn-approve-first":
            self.action_resolve_selected_decision(0)
        elif event.button.id == "btn-alt-selected":
            self.action_resolve_selected_decision(1)
        elif event.button.id == "btn-refresh":
            self.action_refresh_view()
        elif event.button.id == "btn-theme":
            self.action_toggle_theme()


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
