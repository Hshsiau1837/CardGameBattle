import json
import os
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple


class DeckRules:
    def __init__(self, min_cards: int = 10, max_cards: int = 40, max_copies: int = 3):
        self.min_cards = min_cards
        self.max_cards = max_cards
        self.max_copies = max_copies

    def can_add_card(self, current_deck: List[Dict[str, Any]], card: Dict[str, Any]) -> Tuple[bool, str]:
        if len(current_deck) >= self.max_cards:
            return False, f"Deck da dat gioi han toi da {self.max_cards} la!"
        card_id = str(card.get("id"))
        copies = sum(1 for c in current_deck if str(c.get("id")) == card_id)
        if copies >= self.max_copies:
            return False, f"Chi duoc toi da {self.max_copies} ban sao cho the '{card.get('name')}'!"
        return True, "OK"

    def is_valid_to_battle(self, current_deck: List[Dict[str, Any]]) -> Tuple[bool, str]:
        if len(current_deck) < self.min_cards:
            return False, f"Can toi thieu {self.min_cards} la de vao tran (hien co {len(current_deck)})!"
        if len(current_deck) > self.max_cards:
            return False, f"Vuot qua {self.max_cards} la cho phep!"
        return True, "Deck hop le!"


class TutorialManager:
    STEPS = [
        (
            "Buoc 1 - Xay Deck (Deck Building)",
            "Keo tha hoac click the tu kho sang Deck ben phai. Chu y gioi han kich thuoc Deck va toi da 3 ban sao/the."
        ),
        (
            "Buoc 2 - Trieu hoi & Tribute (Yu-Gi-Oh!)",
            "Moi luot Normal Summon/Set 1 quai thu. Quai thu LV5-6 can 1 Tribute, LV7+ can 2 Tribute tren san."
        ),
        (
            "Buoc 3 - Battle Phase & LP 8000",
            "Chuyen sang BATTLE PHASE de tan cong quai thu doi thu hoac Direct Attack khi san doi thu trong."
        ),
        (
            "Buoc 4 - Replay & Leaderboard",
            "Moi hanh dong trong tran deu duoc luu lai de xem Replay. Ket qua tu dong cap nhat len Leaderboard."
        ),
    ]

    def __init__(self):
        self.active = False
        self.index = 0

    def open(self):
        self.active = True
        self.index = 0

    def close(self):
        self.active = False

    def next_step(self):
        if self.index < len(self.STEPS) - 1:
            self.index += 1
        else:
            self.close()

    def prev_step(self):
        if self.index > 0:
            self.index -= 1

    def current(self) -> Tuple[str, str]:
        return self.STEPS[self.index]


class HeuristicAI:
    def __init__(self, name: str = "AI Duelist"):
        self.name = name

    def score_monster_card(self, card: Dict[str, Any], available_tributes: int, ai_lp: int, opp_lp: int) -> float:
        lvl = int(card.get("level", card.get("Level", 4)) or 4)
        req_trib = 2 if lvl >= 7 else (1 if lvl >= 5 else 0)
        if req_trib > available_tributes:
            return -1.0

        atk = int(card.get("ATK", 0) or 0)
        def_val = int(card.get("DEF", 0) or 0)
        tribute_penalty = req_trib * 350.0
        def_bonus = def_val * 0.4 if ai_lp < 3000 else def_val * 0.15
        finisher = 2000.0 if atk >= opp_lp and atk > 0 else 0.0
        return atk * 0.8 + def_bonus + finisher - tribute_penalty

    def choose_summon_card(
        self,
        ai_hand: List[Dict[str, Any]],
        ai_field_count: int,
        ai_lp: int,
        opp_lp: int,
    ) -> Optional[Dict[str, Any]]:
        best_card = None
        best_score = -1.0
        for card in ai_hand:
            s = self.score_monster_card(card, ai_field_count, ai_lp, opp_lp)
            if s > best_score:
                best_score = s
                best_card = card
        return best_card


class ReplayRecorder:
    def __init__(self, replay_path: str = "last_replay.json"):
        self.replay_path = replay_path
        self.actions: List[Dict[str, Any]] = []
        self.meta: Dict[str, Any] = {}

    def start_match(self, player_deck_names: List[str], ai_deck_names: List[str]):
        self.actions = []
        self.meta = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "player_deck": player_deck_names,
            "ai_deck": ai_deck_names,
            "result": "IN_PROGRESS",
        }

    def record(self, turn: int, actor: str, action_type: str, detail: str, player_lp: int, ai_lp: int):
        self.actions.append({
            "step": len(self.actions) + 1,
            "turn": turn,
            "actor": actor,
            "action_type": action_type,
            "detail": detail,
            "player_lp": player_lp,
            "ai_lp": ai_lp,
        })

    def finish_and_save(self, result: str):
        self.meta["result"] = result
        payload = {"meta": self.meta, "actions": self.actions}
        with open(self.replay_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    def load_replay(self) -> Dict[str, Any]:
        if not os.path.exists(self.replay_path):
            return {"meta": {}, "actions": []}
        with open(self.replay_path, "r", encoding="utf-8") as f:
            return json.load(f)


class LeaderboardManager:
    def __init__(self, file_path: str = "leaderboard.json"):
        self.file_path = file_path
        self.entries: List[Dict[str, Any]] = self._load()

    def _load(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self.file_path):
            return [
                {"player": "Bot_Heuristic", "wins": 2, "losses": 0, "points": 200},
                {"player": "Player_1", "wins": 1, "losses": 1, "points": 110},
            ]
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []

    def save(self):
        with open(self.file_path, "w", encoding="utf-8") as f:
            json.dump(self.entries, f, ensure_ascii=False, indent=2)

    def record_result(self, player_name: str, won: bool, remaining_lp: int):
        entry = next((e for e in self.entries if e.get("player") == player_name), None)
        if not entry:
            entry = {"player": player_name, "wins": 0, "losses": 0, "points": 0}
            self.entries.append(entry)

        if won:
            entry["wins"] += 1
            entry["points"] += 100 + max(0, int(remaining_lp) // 200)
        else:
            entry["losses"] += 1
            entry["points"] += 20

        self.entries.sort(key=lambda x: (-x.get("points", 0), -x.get("wins", 0)))
        self.save()

    def top(self, limit: int = 6) -> List[Dict[str, Any]]:
        return self.entries[:limit]


def summarize_deck(deck: List[Dict[str, Any]]) -> Dict[str, Any]:
    count = len(deck)
    avg_cost = round(sum(int(c.get("cost", 0) or 0) for c in deck) / count, 2) if count else 0.0
    cats = Counter(str(c.get("category", "Other")) for c in deck)
    return {"count": count, "avg_cost": avg_cost, "categories": dict(cats)}