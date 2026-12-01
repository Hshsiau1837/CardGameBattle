import json
import time
from typing import Any, Dict, List, Optional


class ReplayRecorder:
    def __init__(self, filepath: str = "replay_log.json"):
        self.filepath = filepath
        self.entries: List[Dict[str, Any]] = []

    def log(self, turn: int, phase: str, player: str, action_type: str, details: Any) -> None:
        self.entries.append({
            "time": time.strftime("%H:%M:%S"),
            "turn": turn,
            "phase": phase,
            "player": player,
            "action_type": action_type,
            "details": details,
        })

    def save(self, filepath: Optional[str] = None) -> None:
        target = filepath or self.filepath
        with open(target, "w", encoding="utf-8") as f:
            json.dump(self.entries, f, ensure_ascii=False, indent=2)

    def clear(self) -> None:
        self.entries.clear()


class HeuristicAI:
    def __init__(self, name: str = "AI Duelist"):
        self.name = name

    def score_card(self, card: Dict[str, Any], available_tributes: int, ai_lp: int, opp_lp: int) -> float:
        lvl = int(card.get("level", card.get("Level", 4)) or 4)
        req_trib = 2 if lvl >= 7 else (1 if lvl >= 5 else 0)
        if req_trib > available_tributes:
            return -1.0

        atk = int(card.get("ATK", 0) or 0)
        defense = int(card.get("DEF", 0) or 0)
        def_weight = 1.4 if ai_lp < 3000 else 0.6
        finisher = 1500.0 if atk >= opp_lp and atk > 0 else 0.0
        tribute_cost = req_trib * 300.0
        return atk * 0.7 + defense * 0.35 * def_weight + finisher - tribute_cost

    def choose_card_to_play(
        self,
        hand: List[Dict[str, Any]],
        available_tributes: int,
        ai_lp: int,
        opp_lp: int,
    ) -> Optional[Dict[str, Any]]:
        best_card = None
        best_score = -1.0
        for card in hand:
            s = self.score_card(card, available_tributes, ai_lp, opp_lp)
            if s > best_score:
                best_score = s
                best_card = card
        return best_card