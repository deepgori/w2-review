"""Settings shared by the model slot and the checks (from config.toml)."""
import tomllib
from pathlib import Path

CONFIG = tomllib.loads((Path(__file__).parent / "config.toml").read_text())
