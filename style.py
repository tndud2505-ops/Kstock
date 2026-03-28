def apply_common_qt_style(app):
    app.setStyleSheet("""
        QWidget {
            background: #f4f6f8;
            color: #111827;
            font-family: 'Segoe UI';
            font-size: 12px;
        }
        QMainWindow {
            background: #f4f6f8;
        }
        QSplitter::handle {
            background: #d1d5db;
            width: 6px;
            height: 6px;
        }
        QComboBox, QLineEdit {
            background: #ffffff;
            border: 1px solid #cbd5e1;
            border-radius: 6px;
            padding: 6px 8px;
            min-height: 20px;
        }
        QComboBox:hover, QLineEdit:hover {
            border-color: #7c93c3;
        }
        QTableWidget {
            background: #ffffff;
            alternate-background-color: #f8fafc;
            gridline-color: #e5e7eb;
            border: 1px solid #d1d5db;
            selection-background-color: #dbeafe;
            selection-color: #111827;
        }
        QHeaderView::section {
            background: #eef2f7;
            padding: 8px 6px;
            border: 0px;
            border-right: 1px solid #d1d5db;
            border-bottom: 1px solid #d1d5db;
            font-weight: 700;
        }
        QTextEdit {
            background: #ffffff;
            border: 1px solid #d1d5db;
            border-radius: 6px;
            padding: 6px;
        }
        QLabel#TitleLabel {
            font-size: 16px;
            font-weight: 800;
            color: #0f172a;
            padding-right: 6px;
        }
        QLabel#StatusBadge {
            background: #eef2f7;
            color: #334155;
            padding: 6px 10px;
            border: 1px solid #cbd5e1;
            border-radius: 10px;
            font-weight: 600;
        }
        QPushButton {
            background: #ffffff;
            padding: 8px 14px;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            font-weight: 600;
        }
        QPushButton:hover {
            border-color: #3b82f6;
            background: #f8fbff;
        }
        QPushButton:pressed {
            background: #eaf2ff;
        }
        QPushButton#PrimaryButton {
            background: #2563eb;
            color: #ffffff;
            border: 1px solid #1d4ed8;
        }
        QPushButton#PrimaryButton:hover {
            background: #1d4ed8;
        }
        QPushButton:disabled {
            color: #94a3b8;
            background: #f8fafc;
            border-color: #e5e7eb;
        }
    """)
