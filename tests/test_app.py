from __future__ import annotations

from gymkhana_overlay.app import MainWindow


def test_main_window_can_be_created(qtbot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    assert window.windowTitle() == "Gymkhana Overlay"
    assert window.centralWidget() is not None
