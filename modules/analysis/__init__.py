"""Checkmate Aura analysis core.

Deterministic, standalone: python-chess + a local Stockfish 17.1 binary. No network, no LLM, no API keys.

    from modules.analysis import analyze_pgn, AnalysisConfig
    result = analyze_pgn(open("game.pgn").read())

CLI:  python -m modules.analysis analyze game.pgn   (see README "Analysis").
"""

from modules.analysis.config import AnalysisConfig
from modules.analysis.analyze import analyze_pgn, analyze_game, to_csv, CSV_COLUMNS

__all__ = ["AnalysisConfig", "analyze_pgn", "analyze_game", "to_csv", "CSV_COLUMNS"]
