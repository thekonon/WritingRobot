import sys

from src import load_config
from src.gui import run

if __name__ == "__main__":
    sys.exit(run(load_config()))
