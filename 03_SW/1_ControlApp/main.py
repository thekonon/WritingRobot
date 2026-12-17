import sys

from PySide6.QtWidgets import QApplication

from src import RobotGUI, load_config


def main() -> int:
    app = QApplication(sys.argv)
    window = RobotGUI(load_config())
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
