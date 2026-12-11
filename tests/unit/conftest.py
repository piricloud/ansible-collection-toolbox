import pathlib
import sys

plugins = pathlib.Path(__file__).resolve().parents[2] / "plugins"
sys.path.insert(0, str(plugins / "filter"))
sys.path.insert(0, str(plugins / "modules"))
