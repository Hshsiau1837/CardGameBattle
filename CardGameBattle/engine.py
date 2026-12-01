import random
from typing import Any, Dict, List, Optional, Tuple

PHASES = [
    "DRAW PHASE",
    "STANDBY PHASE",
    "MAIN PHASE 1",
    "BATTLE PHASE",
    "MAIN PHASE 2",
    "END PHASE",
]

MAX_FIELD_MONSTERS = 5
MAX_FIELD_SPELLS_TRAPS = 5


def is_monster_card(card: Dict[str, Any]) -> bool:
    ctype = str(card.get("type", ""))
    return "Monster" in ctype or ("ATK" in card and "DEF" in card and "Spell" not in ctype and "Trap" not in ctype)


def is_spell_card(card: Dict[str, Any]) -> bool:
    return "Spell" in str(card.get("type", ""))


def is_trap_card(card: Dict[str, Any]) -> bool:
    return "Trap" in str(card.get("type", ""))


def get_explicit_level(card: Dict[str, Any]) -> Optional[int]:
    if not isinstance(card, dict):
        return None
    for key in ("level", "Level", "star", "rank"):
        if key in card and card.get(key) is not None and str(card.get(key)).strip() != "":
            try:
                val = int(card.get(key))
                if val >= 1:
                    return val
            except (ValueError, TypeError):
                pass
    return None


def has_explicit_level(card: Dict[str, Any]) -> bool:
    return is_monster_card(card) and get_explicit_level(card) is not None


def get_card_level(card: Dict[str, Any]) -> int:
    lvl = get_explicit_level(card)
    return lvl if lvl is not None else 4


def get_required_tributes(card: Dict[str, Any]) -> int:
    lvl = get_card_level(card)
    if lvl >= 7:
        return 2
    if lvl >= 5:
        return 1
    return 0


class FieldMonster:
    def __init__(self, card: Dict[str, Any], position: str = "ATK", face_down: bool = False):
        self.card = dict(card)
        self.uid = f"{card.get('id', 'CARD')}_{id(self)}"
        self.face_down = bool(face_down)
        self.position = "DEF" if self.face_down else (position if position in ("ATK", "DEF") else "ATK")
        self.atk_mod = 0
        self.def_mod = 0
        self.has_attacked = False
        self.changed_position = False
        self.just_summoned = True

    @property
    def name(self) -> str:
        return str(self.card.get("name", self.card.get("id", "Monster")))

    @property
    def atk(self) -> int:
        base = int(self.card.get("ATK", 0) or 0)
        return max(0, base + self.atk_mod)

    @property
    def defense(self) -> int:
        base = int(self.card.get("DEF", 0) or 0)
        return max(0, base + self.def_mod)

    def flip_up(self) -> None:
        self.face_down = False


class FieldSpellTrap:
    def __init__(self, card: Dict[str, Any], face_down: bool = True, set_turn: int = 1):
        self.card = dict(card)
        self.face_down = bool(face_down)
        self.set_turn = set_turn

    @property
    def name(self) -> str:
        return str(self.card.get("name", self.card.get("id", "Spell/Trap")))

    @property
    def is_trap(self) -> bool:
        return is_trap_card(self.card)

    @property
    def is_spell(self) -> bool:
        return is_spell_card(self.card)


class DuelistState:
    def __init__(self, username: str, deck: List[Dict[str, Any]], shuffle: bool = True):
        self.username = username
        self.deck: List[Dict[str, Any]] = [dict(c) for c in deck]
        if shuffle:
            self.shuffle_deck()
        self.hand: List[Dict[str, Any]] = []
        self.monsters: List[FieldMonster] = []
        self.spells_traps: List[FieldSpellTrap] = []
        self.graveyard: List[Dict[str, Any]] = []
        self.lp: int = 8000
        self.normal_summoned: bool = False

    def shuffle_deck(self) -> None:
        random.shuffle(self.deck)

    @property
    def field(self) -> List[FieldMonster]:
        return self.monsters

    def draw_card(self, count: int = 1) -> Tuple[int, bool]:
        drawn = 0
        for _ in range(count):
            if not self.deck:
                return drawn, False
            self.hand.append(self.deck.pop(0))
            drawn += 1
        return drawn, True

    def reset_turn_flags(self) -> None:
        self.normal_summoned = False
        for m in self.monsters:
            m.has_attacked = False
            m.changed_position = False
            m.just_summoned = False


class YugiohEngine:
    def __init__(
        self,
        p1_name: str,
        p1_deck: List[Dict[str, Any]],
        p2_name: str,
        p2_deck: List[Dict[str, Any]],
        shuffle: bool = True,
    ):
        self.player1 = DuelistState(p1_name, p1_deck, shuffle=shuffle)
        self.player2 = DuelistState(p2_name, p2_deck, shuffle=shuffle)
        self.current_turn_player = self.player1
        self.phase_idx = 2
        self.turn_count = 1
        self.game_over = False
        self.winner: Optional[str] = None
        self.log: List[Dict[str, Any]] = []

        self.player1.draw_card(5)
        self.player2.draw_card(5)

    @property
    def current_phase(self) -> str:
        return PHASES[self.phase_idx]

    def _opponent(self, player: DuelistState) -> DuelistState:
        return self.player2 if player is self.player1 else self.player1

    def _check_lp_win(self) -> None:
        if self.player1.lp <= 0:
            self.player1.lp = 0
            self.game_over = True
            self.winner = self.player2.username
        elif self.player2.lp <= 0:
            self.player2.lp = 0
            self.game_over = True
            self.winner = self.player1.username

    def _log_action(self, player: DuelistState, action_type: str, message: str) -> None:
        self.log.append({
            "turn": self.turn_count,
            "phase": self.current_phase,
            "player": player.username,
            "action_type": action_type,
            "message": message,
        })

    def next_phase(self) -> str:
        if self.game_over:
            return f"Tran dau ket thuc. Nguoi thang: {self.winner}"

        if self.phase_idx < len(PHASES) - 1:
            self.phase_idx += 1
            msg = f"Chuyen sang {self.current_phase} ({self.current_turn_player.username})"
            self._log_action(self.current_turn_player, "PHASE", msg)
            return msg

        opp = self._opponent(self.current_turn_player)
        self.current_turn_player = opp
        self.turn_count += 1
        self.phase_idx = 0
        opp.reset_turn_flags()

        _, ok = opp.draw_card(1)
        if not ok:
            self.game_over = True
            self.winner = self._opponent(opp).username
            msg = f"{opp.username} het bai khi rut! {self.winner} thang."
            self._log_action(opp, "DECK_OUT", msg)
            return msg

        self.phase_idx = 2
        msg = f"Luot {self.turn_count}: {opp.username} rut 1 la -> MAIN PHASE 1"
        self._log_action(opp, "NEW_TURN", msg)
        return msg

    def _apply_tributes(self, player: DuelistState, tribute_indices: Optional[List[int]], required: int) -> Tuple[bool, str, List[str]]:
        if required <= 0:
            return True, "", []

        idxs = sorted(set(tribute_indices or []))
        if len(idxs) < required:
            return False, f"Quai thu LV5+ bat buoc Tribute Summon: can {required} quai thu tren san.", []
        if len(idxs) > required:
            return False, f"Chi can hien te {required} quai thu.", []

        for i in idxs:
            if i < 0 or i >= len(player.monsters):
                return False, "Vi tri quai thu hien te khong hop le.", []

        tributed_names: List[str] = []
        for i in reversed(idxs):
            mon = player.monsters.pop(i)
            tributed_names.append(mon.name)
            player.graveyard.append(mon.card)
        tributed_names.reverse()
        return True, "", tributed_names

    def summon_monster(
        self,
        card_id: str,
        position: str = "ATK",
        tribute_indices: Optional[List[int]] = None,
        face_down: bool = False,
    ) -> Tuple[bool, str]:
        if self.game_over:
            return False, "Tran dau da ket thuc."
        if self.current_phase not in ("MAIN PHASE 1", "MAIN PHASE 2"):
            return False, "Chi duoc trieu hoi trong MAIN PHASE."

        curr = self.current_turn_player
        if curr.normal_summoned:
            return False, "Moi luot chi duoc Normal Summon/Set 1 quai thu."

        idx = next((i for i, c in enumerate(curr.hand) if str(c.get("id")) == str(card_id)), None)
        if idx is None:
            return False, "Khong tim thay la bai tren tay."

        card = curr.hand[idx]
        if not is_monster_card(card):
            return False, "Day khong phai la Monster."

        lvl = get_card_level(card)
        req_trib = get_required_tributes(card)
        if lvl >= 5 and req_trib <= 0:
            return False, f"Quai thu LV{lvl} phai Tribute Summon."

        projected_count = len(curr.monsters) - req_trib + 1
        if projected_count > MAX_FIELD_MONSTERS:
            return False, "San quai thu da day (toi da 5)."

        ok_trib, err_trib, tributed_names = self._apply_tributes(curr, tribute_indices, req_trib)
        if not ok_trib:
            return False, err_trib

        curr.hand.pop(idx)
        curr.normal_summoned = True
        pos = "DEF" if (face_down or position == "DEF") else "ATK"
        mon = FieldMonster(card, position=pos, face_down=face_down)
        curr.monsters.append(mon)

        trib_text = f" (Tribute: {', '.join(tributed_names)})" if tributed_names else ""
        if face_down:
            msg = f"{curr.username} Set up mat 1 quai thu (LV{lvl}) tu the DEF{trib_text}."
            action = "SET_MONSTER"
        else:
            msg = f"{curr.username} trieu hoi {mon.name} [LV{lvl}] ({mon.atk}/{mon.defense}) [{mon.position}]{trib_text}."
            action = "TRIBUTE_SUMMON" if tributed_names else "SUMMON"

        self._log_action(curr, action, msg)
        return True, msg

    def set_monster(self, card_id: str, tribute_indices: Optional[List[int]] = None) -> Tuple[bool, str]:
        return self.summon_monster(card_id, position="DEF", tribute_indices=tribute_indices, face_down=True)

    def set_spell_trap(self, card_id: str) -> Tuple[bool, str]:
        if self.game_over:
            return False, "Tran dau da ket thuc."
        if self.current_phase not in ("MAIN PHASE 1", "MAIN PHASE 2"):
            return False, "Chi duoc Set Spell/Trap trong MAIN PHASE."

        curr = self.current_turn_player
        if len(curr.spells_traps) >= MAX_FIELD_SPELLS_TRAPS:
            return False, "Vung Spell/Trap da day (toi da 5)."

        idx = next((i for i, c in enumerate(curr.hand) if str(c.get("id")) == str(card_id)), None)
        if idx is None:
            return False, "Khong tim thay la bai tren tay."

        card = curr.hand[idx]
        if is_monster_card(card):
            return False, "Khong the Set Monster vao vung Spell/Trap."

        curr.hand.pop(idx)
        curr.spells_traps.append(FieldSpellTrap(card, face_down=True, set_turn=self.turn_count))
        msg = f"{curr.username} Set up mat 1 la Spell/Trap xuong san."
        self._log_action(curr, "SET_ST", msg)
        return True, msg

    def _resolve_spell_trap_effect(self, caster: DuelistState, card: Dict[str, Any]) -> str:
        opp = self._opponent(caster)
        effect_lower = str(card.get("effect") or card.get("desc") or "").lower()

        if "draw" in effect_lower and "2" in effect_lower:
            drawn, ok = caster.draw_card(2)
            return f"rut {drawn} la" if ok else "het bai"
        if "draw" in effect_lower:
            drawn, ok = caster.draw_card(1)
            return f"rut {drawn} la" if ok else "het bai"
        if "destroy" in effect_lower and opp.monsters:
            strongest_idx = max(range(len(opp.monsters)), key=lambda i: opp.monsters[i].atk)
            destroyed = opp.monsters.pop(strongest_idx)
            opp.graveyard.append(destroyed.card)
            return f"huy {destroyed.name} cua {opp.username}"
        if "recover" in effect_lower or "gain" in effect_lower or ("lp" in effect_lower and "inflict" not in effect_lower and "damage" not in effect_lower):
            caster.lp += 1000
            return "hoi 1000 LP"
        if "inflict" in effect_lower or "damage" in effect_lower:
            opp.lp = max(0, opp.lp - 800)
            return f"gay 800 sat thuong LP cho {opp.username}"
        if caster.monsters:
            for m in caster.monsters:
                m.atk_mod += 500
                m.def_mod += 500
            return "tang 500 ATK/DEF cho quai thu tren san"

        opp.lp = max(0, opp.lp - 500)
        return f"gay 500 sat thuong LP cho {opp.username}"

    def activate_spell(self, card_id: str) -> Tuple[bool, str]:
        if self.game_over:
            return False, "Tran dau da ket thuc."
        if self.current_phase not in ("MAIN PHASE 1", "MAIN PHASE 2"):
            return False, "Chi duoc kich hoat Spell trong MAIN PHASE."

        curr = self.current_turn_player
        idx = next((i for i, c in enumerate(curr.hand) if str(c.get("id")) == str(card_id)), None)
        if idx is None:
            return False, "Khong tim thay la bai tren tay."

        card = curr.hand[idx]
        if is_monster_card(card):
            return False, "La bai nay la Monster."
        if is_trap_card(card):
            return False, "Trap phai duoc Set xuong san truoc khi kich hoat."

        curr.hand.pop(idx)
        note = self._resolve_spell_trap_effect(curr, card)
        curr.graveyard.append(card)
        self._check_lp_win()

        name_str = str(card.get("name", card_id))
        msg = f"{curr.username} kich hoat Spell {name_str} ({note})."
        self._log_action(curr, "ACTIVATE_SPELL", msg)
        return True, msg

    def activate_set_spell_trap(self, zone_index: int) -> Tuple[bool, str]:
        if self.game_over:
            return False, "Tran dau da ket thuc."

        curr = self.current_turn_player
        if zone_index < 0 or zone_index >= len(curr.spells_traps):
            return False, "Vi tri Spell/Trap khong hop le."

        st = curr.spells_traps[zone_index]
        if st.is_trap and st.set_turn >= self.turn_count:
            return False, "Trap khong the kich hoat ngay trong luot vua Set."
        if st.is_spell and self.current_phase not in ("MAIN PHASE 1", "MAIN PHASE 2"):
            return False, "Chi duoc kich hoat Spell trong MAIN PHASE."

        curr.spells_traps.pop(zone_index)
        note = self._resolve_spell_trap_effect(curr, st.card)
        curr.graveyard.append(st.card)
        self._check_lp_win()

        kind = "Trap" if st.is_trap else "Spell"
        msg = f"{curr.username} lat kich hoat {kind} {st.name} ({note})."
        self._log_action(curr, "ACTIVATE_SET_ST", msg)
        return True, msg

    def toggle_position(self, monster_index: int) -> Tuple[bool, str]:
        if self.game_over:
            return False, "Tran dau da ket thuc."
        if self.current_phase not in ("MAIN PHASE 1", "MAIN PHASE 2"):
            return False, "Chi doi tu the trong MAIN PHASE."

        curr = self.current_turn_player
        if monster_index < 0 or monster_index >= len(curr.monsters):
            return False, "Vi tri quai thu khong hop le."

        mon = curr.monsters[monster_index]
        if mon.has_attacked or mon.changed_position or mon.just_summoned:
            return False, "Khong the doi tu the quai thu nay luc nay."

        if mon.face_down:
            mon.flip_up()
            mon.position = "ATK"
            mon.changed_position = True
            msg = f"{curr.username} lat ngua {mon.name} sang tu the ATK."
        else:
            mon.position = "DEF" if mon.position == "ATK" else "ATK"
            mon.changed_position = True
            msg = f"{curr.username} chuyen {mon.name} sang tu the {mon.position}."

        self._log_action(curr, "CHANGE_POS", msg)
        return True, msg

    def attack(self, attacker_index: int, target_index: Optional[int] = None) -> Tuple[bool, str]:
        if self.game_over:
            return False, "Tran dau da ket thuc."
        if self.current_phase != "BATTLE PHASE":
            return False, "Chi duoc tan cong trong BATTLE PHASE."

        curr = self.current_turn_player
        opp = self._opponent(curr)

        if attacker_index < 0 or attacker_index >= len(curr.monsters):
            return False, "Quai thu tan cong khong hop le."

        atk_mon = curr.monsters[attacker_index]
        if atk_mon.face_down:
            atk_mon.flip_up()
            atk_mon.position = "ATK"
        if atk_mon.position != "ATK":
            return False, "Quai thu o tu the DEF khong the tan cong."
        if atk_mon.has_attacked:
            return False, "Quai thu nay da tan cong trong luot nay."

        atk_mon.has_attacked = True

        ready_trap_idx = next(
            (i for i, st in enumerate(opp.spells_traps) if st.is_trap and st.set_turn < self.turn_count),
            None,
        )
        if ready_trap_idx is not None:
            trap_obj = opp.spells_traps.pop(ready_trap_idx)
            opp.graveyard.append(trap_obj.card)
            curr.graveyard.append(curr.monsters.pop(attacker_index).card)
            msg = f"{opp.username} kich hoat Trap {trap_obj.name}! Pha huy {atk_mon.name} khi tan cong!"
            self._log_action(opp, "TRAP_TRIGGER", msg)
            return True, msg

        if not opp.monsters:
            opp.lp = max(0, opp.lp - atk_mon.atk)
            self._check_lp_win()
            msg = f"{atk_mon.name} tan cong truc tiep {opp.username}, gay {atk_mon.atk} sat thuong!"
            self._log_action(curr, "DIRECT_ATTACK", msg)
            return True, msg

        if target_index is None or target_index < 0 or target_index >= len(opp.monsters):
            target_index = 0
        def_mon = opp.monsters[target_index]
        if def_mon.face_down:
            def_mon.flip_up()

        if def_mon.position == "ATK":
            if atk_mon.atk > def_mon.atk:
                diff = atk_mon.atk - def_mon.atk
                opp.lp = max(0, opp.lp - diff)
                opp.graveyard.append(opp.monsters.pop(target_index).card)
                msg = f"{atk_mon.name} ({atk_mon.atk}) ha guc {def_mon.name} ({def_mon.atk}), gay {diff} LP!"
            elif atk_mon.atk < def_mon.atk:
                diff = def_mon.atk - atk_mon.atk
                curr.lp = max(0, curr.lp - diff)
                curr.graveyard.append(curr.monsters.pop(attacker_index).card)
                msg = f"{def_mon.name} ({def_mon.atk}) ha guc {atk_mon.name} ({atk_mon.atk}), {curr.username} mat {diff} LP!"
            else:
                opp.graveyard.append(opp.monsters.pop(target_index).card)
                if attacker_index < len(curr.monsters) and curr.monsters[attacker_index] is atk_mon:
                    curr.graveyard.append(curr.monsters.pop(attacker_index).card)
                msg = f"{atk_mon.name} va {def_mon.name} cung bi huy (ATK {atk_mon.atk})!"
        else:
            if atk_mon.atk > def_mon.defense:
                opp.graveyard.append(opp.monsters.pop(target_index).card)
                msg = f"{atk_mon.name} (ATK {atk_mon.atk}) pha thu {def_mon.name} (DEF {def_mon.defense})!"
            elif atk_mon.atk < def_mon.defense:
                diff = def_mon.defense - atk_mon.atk
                curr.lp = max(0, curr.lp - diff)
                msg = f"{def_mon.name} (DEF {def_mon.defense}) chan {atk_mon.name} (ATK {atk_mon.atk}), {curr.username} mat {diff} LP!"
            else:
                msg = f"{atk_mon.name} va {def_mon.name} hoa nhau trong tu the thu ({atk_mon.atk})."

        self._check_lp_win()
        self._log_action(curr, "ATTACK", msg)
        return True, msg