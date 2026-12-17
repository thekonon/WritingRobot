import argparse
import sys

from src import load_config
from src.gui import run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Writing Robot ControlApp")
    parser.add_argument("--config", help="settings file (default: 03_SW/0_Settings/settings.yaml)")
    sys.exit(run(load_config(parser.parse_args().config)))
