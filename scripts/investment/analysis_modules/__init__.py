"""
analysis_modules/__init__.py — 투자 분석 모듈 패키지
===================================================
모듈식 조립 아키텍처: 각 분석 부품이 독립 파일로 존재하며,
외부에서 import하거나 CLI로 단독 실행 가능하다.
"""
from __future__ import annotations
from typing import Dict, Any

from scripts.investment.analysis_modules.ict_analyzer import IctAnalyzer, analyze_ict
from scripts.investment.analysis_modules.fvg_analyzer import FvgAnalyzer, analyze_fvg
from scripts.investment.analysis_modules.elliott_analyzer import ElliottAnalyzer, analyze_elliott
from scripts.investment.analysis_modules.ema_analyzer import EmaAnalyzer, analyze_ema
from scripts.investment.analysis_modules.rsi_analyzer import RsiAnalyzer, analyze_rsi
from scripts.investment.analysis_modules.bollinger_analyzer import BollingerAnalyzer, analyze_bollinger
from scripts.investment.analysis_modules.macd_analyzer import MacdAnalyzer, analyze_macd
from scripts.investment.analysis_modules.atr_analyzer import AtrAnalyzer, analyze_atr
from scripts.investment.analysis_modules.volume_analyzer import VolumeAnalyzer, analyze_volume
from scripts.investment.analysis_modules.fibonacci_analyzer import FibonacciAnalyzer, analyze_fibonacci
from scripts.investment.analysis_modules.kelter_analyzer import KelterAnalyzer, analyze_kelter
from scripts.investment.analysis_modules.vwaps_analyzer import VwapsAnalyzer, analyze_vwaps
from scripts.investment.analysis_modules.sma_analyzer import SmaAnalyzer, analyze_sma
from scripts.investment.analysis_modules.structure_analyzer import StructureAnalyzer, analyze_structure
from scripts.investment.analysis_modules.scenario_analyzer import ScenarioAnalyzer, analyze_scenario
from scripts.investment.analysis_modules.smc_signal_analyzer import SmcSignalAnalyzer, analyze_smc_signal
from scripts.investment.analysis_modules.pivot_analyzer import analyze_pivot
from scripts.investment.analysis_modules.sar_analyzer import analyze_sar
from scripts.investment.analysis_modules.williams_analyzer import analyze_williams
from scripts.investment.analysis_modules.stoch_analyzer import analyze_stoch

__all__ = [
    "IctAnalyzer", "analyze_ict",
    "FvgAnalyzer", "analyze_fvg",
    "ElliottAnalyzer", "analyze_elliott",
    "EmaAnalyzer", "analyze_ema",
    "RsiAnalyzer", "analyze_rsi",
    "BollingerAnalyzer", "analyze_bollinger",
    "MacdAnalyzer", "analyze_macd",
    "AtrAnalyzer", "analyze_atr",
    "VolumeAnalyzer", "analyze_volume",
    "FibonacciAnalyzer", "analyze_fibonacci",
    "KelterAnalyzer", "analyze_kelter",
    "VwapsAnalyzer", "analyze_vwaps",
    "SmaAnalyzer", "analyze_sma",
    "StructureAnalyzer", "analyze_structure",
    "ScenarioAnalyzer", "analyze_scenario",
    "SmcSignalAnalyzer", "analyze_smc_signal",
    "analyze_pivot",
    "analyze_sar",
    "analyze_williams",
    "analyze_stoch",
]