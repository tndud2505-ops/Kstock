from __future__ import annotations

from typing import Callable, Any

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QHeaderView,
    QLabel,
)

from services.models import RSComputedData, RSGroupResult, RSItem


class RSPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.compute_clicked: Callable[[], None] | None = None
        self.row_selected: Callable[[str], None] | None = None

        root = QVBoxLayout(self)

        top = QHBoxLayout()
        self.compute_btn = QPushButton("Compute RS")
        self.compute_btn.setObjectName("PrimaryButton")
        self.compute_btn.clicked.connect(lambda: self.compute_clicked and self.compute_clicked())
        top.addWidget(self.compute_btn)
        top.addStretch(1)
        root.addLayout(top)

        self.status_label = QLabel("RS 결과 없음")
        root.addWidget(self.status_label)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(6)
        self.tree.setHeaderLabels(
            ["Code", "Name", "FinalScore", "Leader", "Similarity", "Group"]
        )
        self.tree.header().setSectionResizeMode(QHeaderView.Stretch)
        self.tree.setRootIsDecorated(True)
        self.tree.setItemsExpandable(True)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        root.addWidget(self.tree)

    def set_results(
        self,
        rs_data: RSComputedData | None,
    ) -> None:
        self.tree.clear()

        if rs_data is None or not rs_data.groups:
            self.status_label.setText("RS 결과 없음")
            return

        group_items = sorted(
            rs_data.groups,
            key=self._group_sort_score,
            reverse=True,
        )

        shown_groups = 0
        shown_items = 0

        for group in group_items:
            leader_code = group.leader_code or (group.items[0].code if group.items else "")
            leader_item_data = self._resolve_leader_item(group)
            leader_item = QTreeWidgetItem(
                [
                    leader_code,
                    leader_item_data.name,
                    self._fmt(leader_item_data.total_score),
                    "LEADER",
                    self._fmt(leader_item_data.similarity),
                    group.group_key,
                ]
            )
            leader_item.setData(0, Qt.UserRole, leader_code)
            for col in range(6):
                leader_item.setFlags(leader_item.flags() & ~Qt.ItemIsEditable)
            self.tree.addTopLevelItem(leader_item)

            children = sorted(
                [item for item in group.items if item.code != leader_code],
                key=lambda item: float(item.total_score or 0.0),
                reverse=True,
            )
            for item in children:
                child = QTreeWidgetItem(
                    [
                        item.code,
                        item.name,
                        self._fmt(item.total_score),
                        leader_code,
                        self._fmt(item.similarity),
                        group.group_key,
                    ]
                )
                child.setData(0, Qt.UserRole, item.code)
                for col in range(6):
                    child.setFlags(child.flags() & ~Qt.ItemIsEditable)
                leader_item.addChild(child)
                shown_items += 1

            leader_item.setExpanded(False)
            shown_groups += 1
            shown_items += 1

        self.status_label.setText(f"RS 그룹 {shown_groups}개 / 종목 {shown_items}개")

    def clear_results(self) -> None:
        self.tree.clear()
        self.status_label.setText("RS 결과 없음")

    def _fmt(self, value: Any) -> str:
        try:
            if value is None or value != value:
                return "---"
            return f"{float(value):.4f}"
        except Exception:
            return "---"

    def _group_sort_score(self, group: RSGroupResult) -> float:
        values = [float(item.total_score or 0.0) for item in group.items]
        return max(values) if values else 0.0

    def _resolve_leader_item(self, group: RSGroupResult) -> RSItem:
        for item in group.items:
            if item.is_leader:
                return item
        if group.leader_code:
            for item in group.items:
                if item.code == group.leader_code:
                    return item
        return group.items[0]

    def _on_double_click(self, item: QTreeWidgetItem, _col: int) -> None:
        code = str(item.data(0, Qt.UserRole) or item.text(0)).strip()
        if code and self.row_selected:
            self.row_selected(code)