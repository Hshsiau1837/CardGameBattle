import asyncio
import json
import os
import random
import sys
import unicodedata
import urllib.request
import pygame

from ai_replay import HeuristicAI, ReplayRecorder
from engine import (
    YugiohEngine,
    get_card_level,
    get_required_tributes,
    has_explicit_level,
    is_monster_card,
    is_spell_card,
    is_trap_card,
)
from loader import CardLoader
from task4_manager import DeckRules, LeaderboardManager

try:
    import js
    IS_WEB = True
except ImportError:
    js = None
    IS_WEB = False

pygame.init()
WIDTH, HEIGHT = 1280, 720
SCREEN = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("AlgoCards: EDOPro Deck Builder & Battle")

COLOR_BG = (15, 15, 20)
COLOR_PANEL = (55, 12, 12)
COLOR_PANEL_HOVER = (85, 18, 18)
COLOR_BORDER = (200, 150, 50)
COLOR_TEXT = (245, 245, 245)
COLOR_ACCENT = (255, 215, 0)
COLOR_MONSTER = (200, 110, 40)
COLOR_SPELL = (30, 130, 70)
COLOR_TRAP = (160, 40, 130)

FONT = pygame.font.SysFont("Arial", 14)
FONT_BOLD = pygame.font.SysFont("Arial", 16, bold=True)
FONT_TITLE = pygame.font.SysFont("Arial", 20, bold=True)


def strip_accents(text: str) -> str:
    s = str(text).replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


class GameState:
    LOGIN = "LOGIN"
    MENU = "MENU"
    DECK_BUILDER = "DECK_BUILDER"
    BATTLE = "BATTLE"


current_state = GameState.LOGIN
ALL_CARDS = []
card_by_id = {}
filtered_cache_key = None
filtered_cache_list = []

user_main_deck = []
user_extra_deck = []
user_side_deck = []
unlocked_cards = []
selected_card = None

recorder = ReplayRecorder()
ai_bot = HeuristicAI("AI Duelist")
deck_rules = DeckRules(min_cards=2, max_cards=40, max_copies=3)
leaderboard = LeaderboardManager()
leaderboard_recorded = False

image_cache = {}
scaled_image_cache = {}
text_cache = {}
bg_surface = None

API_BASE_URL = "http://127.0.0.1:8001"
logged_username = ""
login_user_input = ""
login_pass_input = ""
active_input_field = "username"
login_status_msg = ""

search_query = ""
search_active = False
dragging_card = None
scroll_offset = 0

game_engine = None
battle_log = []
hand_card_rects = []
field_monster_rects = []
field_st_rects = []
selected_attacker_idx = None
selected_hand_card = None
selected_tribute_indices = []
selected_st_idx = None

ai_action_banner = ""
ai_step_timer_ms = 0
AI_STEP_INTERVAL_MS = 750
_req_counter = 0

btn_login_rect = None
btn_register_rect = None
right_list_rects = []
main_deck_rects = []
extra_deck_rects = []
side_deck_rects = []
btn_save_deck_rect = None
btn_next_phase_rect = None
btn_summon_atk_rect = None
btn_set_def_rect = None
btn_change_pos_rect = None
btn_activate_st_rect = None
btn_set_st_rect = None


def get_card_image(card):
    if not card or not card.get("id"):
        return None
    card_id = str(card["id"])
    if card_id in image_cache:
        return image_cache[card_id]
    img_path = os.path.join("card_images", f"{card_id}.jpg")
    if os.path.exists(img_path):
        try:
            img = pygame.image.load(img_path).convert()
            image_cache[card_id] = img
            return img
        except Exception:
            try:
                img = pygame.image.load(img_path)
                image_cache[card_id] = img
                return img
            except Exception:
                pass
    image_cache[card_id] = None
    return None


def get_scaled_card_image(card, width, height):
    if not card or not card.get("id"):
        return None
    card_id = str(card["id"])
    w, h = int(width), int(height)
    key = (card_id, w, h)
    if key in scaled_image_cache:
        return scaled_image_cache[key]
    base_img = get_card_image(card)
    if base_img is None:
        return None
    scaled = pygame.transform.smoothscale(base_img, (w, h))
    if len(scaled_image_cache) > 512:
        scaled_image_cache.clear()
    scaled_image_cache[key] = scaled
    return scaled


def get_cached_text(text, font, color):
    s = strip_accents(text)
    key = (s, id(font), color)
    surf = text_cache.get(key)
    if surf is None:
        surf = font.render(s, True, color)
        if len(text_cache) > 1024:
            text_cache.clear()
        text_cache[key] = surf
    return surf


def draw_text(text, font, color, pos, center=False):
    surf = get_cached_text(text, font, color)
    rect = surf.get_rect(center=pos) if center else surf.get_rect(topleft=pos)
    SCREEN.blit(surf, rect)
    return rect


def get_bg_surface():
    global bg_surface
    if bg_surface is None:
        surf = pygame.Surface((WIDTH, HEIGHT))
        surf.fill(COLOR_BG)
        for x in range(0, WIDTH, 60):
            pygame.draw.line(surf, (22, 22, 30), (x, 0), (x, HEIGHT), 1)
        for y in range(0, HEIGHT, 60):
            pygame.draw.line(surf, (22, 22, 30), (0, y), (WIDTH, y), 1)
        bg_surface = surf
    return bg_surface


def draw_honeycomb_bg():
    SCREEN.blit(get_bg_surface(), (0, 0))


def get_filtered_cards(query):
    global filtered_cache_key, filtered_cache_list
    q = strip_accents(query).strip().lower()
    if q == filtered_cache_key:
        return filtered_cache_list
    if not q:
        filtered_cache_key = ""
        filtered_cache_list = []
        return filtered_cache_list
    filtered_cache_key = q
    filtered_cache_list = [c for c in ALL_CARDS if q in strip_accents(c.get("name", "")).lower()]
    return filtered_cache_list


def _parse_id_list(raw_val):
    if isinstance(raw_val, list):
        return [str(x) for x in raw_val]
    if isinstance(raw_val, str) and raw_val.strip():
        try:
            parsed = json.loads(raw_val)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except Exception:
            pass
    return []


async def api_auth(endpoint, username, password):
    global logged_username, user_main_deck, unlocked_cards, login_status_msg, current_state
    try:
        data = await post_json(f"{API_BASE_URL}{endpoint}", {
            "username": username,
            "password": password
        })
        login_status_msg = strip_accents(data.get("message", ""))
        if data.get("status") == "success" and endpoint == "/api/login":
            logged_username = username
            unlocked_cards = _parse_id_list(data.get("unlocked_cards", []))
            saved_deck_ids = _parse_id_list(data.get("deck_data", []))
            user_main_deck = [dict(card_by_id[cid]) for cid in saved_deck_ids if cid in card_by_id][:40]
            current_state = GameState.MENU
    except Exception as e:
        login_status_msg = f"{type(e).__name__}: {strip_accents(str(e)[:50])}"


async def api_sync_progress():
    global logged_username, user_main_deck, unlocked_cards, login_status_msg
    if not logged_username:
        login_status_msg = "Chua dang nhap!"
        return
    try:
        deck_ids = [str(c["id"]) for c in user_main_deck]
        data = await post_json(f"{API_BASE_URL}/api/sync", {
            "username": logged_username,
            "deck_data": json.dumps(deck_ids),
            "unlocked_cards": json.dumps([str(x) for x in unlocked_cards])
        })
        login_status_msg = strip_accents(data.get("message", "Da luu deck thanh cong!"))
    except Exception:
        login_status_msg = "Loi dong bo!"


async def post_json(url, payload):
    global _req_counter
    _req_counter += 1
    req_id = f"req_{_req_counter}"
    payload_str = json.dumps(payload)

    if IS_WEB:
        js.window.eval(f"""
            window.{req_id} = {{ done: false, err: null, text: "" }};
            fetch({json.dumps(url)}, {{
                method: "POST",
                headers: {{ "Content-Type": "application/json" }},
                body: {json.dumps(payload_str)}
            }})
            .then(r => r.text())
            .then(t => {{ window.{req_id}.text = t; window.{req_id}.done = true; }})
            .catch(e => {{ window.{req_id}.err = String(e); window.{req_id}.done = true; }});
        """)
        while True:
            done_val = js.window.eval(f"window.{req_id}.done")
            if bool(done_val):
                break
            await asyncio.sleep(0.01)

        err_val = js.window.eval(f"window.{req_id}.err")
        res_text = str(js.window.eval(f"window.{req_id}.text"))
        js.window.eval(f"delete window.{req_id};")

        err_str = "" if err_val is None else str(err_val)
        if err_str and err_str.lower() != "null":
            raise RuntimeError(err_str)
        return json.loads(res_text)
    else:
        req = urllib.request.Request(
            url,
            data=payload_str.encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))


def init_battle():
    global game_engine, battle_log, leaderboard_recorded
    global selected_attacker_idx, selected_hand_card, selected_tribute_indices, selected_st_idx, selected_card
    global ai_action_banner, ai_step_timer_ms
    leaderboard_recorded = False
    selected_attacker_idx = None
    selected_hand_card = None
    selected_tribute_indices = []
    selected_st_idx = None
    ai_action_banner = ""
    ai_step_timer_ms = 0

    leveled_monsters = [c for c in ALL_CARDS if has_explicit_level(c)]
    non_monsters = [c for c in ALL_CARDS if not is_monster_card(c) and (is_spell_card(c) or is_trap_card(c))]

    fallback_leveled_monsters = [
        {"id": "15150365", "name": "Mystical Elf", "type": "Normal Monster", "level": 4, "ATK": 800, "DEF": 2000},
        {"id": "46986414", "name": "Dark Magician", "type": "Normal Monster", "level": 7, "ATK": 2500, "DEF": 2100},
        {"id": "89631139", "name": "Blue-Eyes White Dragon", "type": "Normal Monster", "level": 8, "ATK": 3000, "DEF": 2500},
    ]
    fallback_st = [
        {"id": "55144522", "name": "Pot of Greed", "type": "Spell Card", "effect": "Draw 2 cards."},
        {"id": "44095762", "name": "Mirror Force", "type": "Trap Card", "effect": "Destroy attacking monster."},
    ]

    ai_monster_pool = leveled_monsters if leveled_monsters else fallback_leveled_monsters
    ai_st_pool = non_monsters if non_monsters else fallback_st

    raw_p1 = user_main_deck if len(user_main_deck) >= 5 else (ai_monster_pool + ai_st_pool)
    raw_p2 = (ai_monster_pool[:10] + ai_st_pool[:4]) if len(ai_monster_pool) >= 4 else (fallback_leveled_monsters * 4 + fallback_st * 2)

    p1_deck = [dict(c) for c in raw_p1]
    p2_deck = [
        dict(c) for c in raw_p2
        if not is_monster_card(c) or has_explicit_level(c)
    ]
    random.shuffle(p1_deck)
    random.shuffle(p2_deck)

    p1_name = logged_username or "Duelist1"
    game_engine = YugiohEngine(p1_name, p1_deck, ai_bot.name, p2_deck, shuffle=True)
    if game_engine.player1.hand:
        selected_card = game_engine.player1.hand[0]

    recorder.clear()
    battle_log = [
        f"Da shuffle deck ({len(game_engine.player1.deck)} la con lai).",
        f"Duel Start! LP 8000 - Luot {game_engine.turn_count} ({game_engine.current_phase})",
    ]
    recorder.log(game_engine.turn_count, game_engine.current_phase, game_engine.current_turn_player.username, "DUEL_START", battle_log[-1])


def _finalize_game_if_needed():
    global leaderboard_recorded, ai_action_banner
    if game_engine and game_engine.game_over and not leaderboard_recorded:
        leaderboard_recorded = True
        won = game_engine.winner == game_engine.player1.username
        leaderboard.record_result(game_engine.player1.username, won, game_engine.player1.lp)
        recorder.save()
        end_msg = f"KET THUC! Nguoi thang: {game_engine.winner}"
        ai_action_banner = end_msg
        battle_log.append(end_msg)


def step_ai_turn(dt_ms: int):
    """Thuc hien tung buoc hanh dong cua AI co do tre de nguoi choi quan sat ro rang."""
    global ai_step_timer_ms, ai_action_banner, selected_attacker_idx, selected_tribute_indices, selected_st_idx
    if not game_engine or game_engine.game_over:
        _finalize_game_if_needed()
        return

    if game_engine.current_turn_player is not game_engine.player2:
        return

    ai_step_timer_ms += dt_ms
    if ai_step_timer_ms < AI_STEP_INTERVAL_MS:
        return
    ai_step_timer_ms = 0

    phase = game_engine.current_phase
    p2 = game_engine.player2

    if phase in ("MAIN PHASE 1", "MAIN PHASE 2"):
        # 1. AI uu tien Summon quai thu neu chua Summon trong luot
        if not p2.normal_summoned:
            mon_candidates = [c for c in p2.hand if is_monster_card(c)]
            chosen_mon = ai_bot.choose_card_to_play(mon_candidates, len(p2.monsters), p2.lp, game_engine.player1.lp)
            if chosen_mon:
                req = get_required_tributes(chosen_mon)
                if len(p2.monsters) >= req:
                    t_idxs = list(range(req))
                    ok, msg = game_engine.summon_monster(str(chosen_mon.get("id")), position="ATK", tribute_indices=t_idxs)
                    if ok:
                        ai_action_banner = f"[AI] {msg}"
                        battle_log.append(msg)
                        recorder.log(game_engine.turn_count, phase, p2.username, "AI_SUMMON", msg)
                        return

        # 2. AI kich hoat Spell tren tay (chi o MAIN PHASE 1)
        if phase == "MAIN PHASE 1":
            spell_card = next((c for c in p2.hand if is_spell_card(c)), None)
            if spell_card:
                ok, msg = game_engine.activate_spell(str(spell_card.get("id")))
                if ok:
                    ai_action_banner = f"[AI] {msg}"
                    battle_log.append(msg)
                    recorder.log(game_engine.turn_count, phase, p2.username, "AI_SPELL", msg)
                    _finalize_game_if_needed()
                    return

            # 3. AI Set Trap neu con o trong Spell/Trap Zone
            trap_card = next((c for c in p2.hand if is_trap_card(c)), None)
            if trap_card and len(p2.spells_traps) < 5:
                ok, msg = game_engine.set_spell_trap(str(trap_card.get("id")))
                if ok:
                    ai_action_banner = f"[AI] {msg}"
                    battle_log.append(msg)
                    recorder.log(game_engine.turn_count, phase, p2.username, "AI_SET_TRAP", msg)
                    return

        msg = game_engine.next_phase()
        ai_action_banner = f"[AI] {msg}"
        battle_log.append(msg)
        recorder.log(game_engine.turn_count, game_engine.current_phase, p2.username, "AI_PHASE", msg)
        return

    if phase == "BATTLE PHASE":
        for idx, m in enumerate(list(p2.monsters)):
            if m.position == "ATK" and not m.has_attacked:
                target_idx = None
                if game_engine.player1.monsters:
                    target_idx = min(
                        range(len(game_engine.player1.monsters)),
                        key=lambda i: game_engine.player1.monsters[i].atk if game_engine.player1.monsters[i].position == "ATK" else game_engine.player1.monsters[i].defense,
                    )
                ok, msg = game_engine.attack(idx, target_idx)
                if ok:
                    ai_action_banner = f"[AI TAN CONG] {msg}"
                    battle_log.append(msg)
                    recorder.log(game_engine.turn_count, phase, p2.username, "AI_ATTACK", msg)
                    _finalize_game_if_needed()
                    return

        msg = game_engine.next_phase()
        ai_action_banner = f"[AI] {msg}"
        battle_log.append(msg)
        return

    # Cac phase con lai -> chuyen phase tiep theo (ket thuc END PHASE se tra luot ve Player 1)
    msg = game_engine.next_phase()
    if game_engine.current_turn_player is game_engine.player1:
        ai_action_banner = f"DEN LUOT BAN! {msg}"
        selected_attacker_idx = None
        selected_tribute_indices = []
        selected_st_idx = None
    else:
        ai_action_banner = f"[AI] {msg}"
    battle_log.append(msg)
    _finalize_game_if_needed()


def render_card_inspector(card, title="CARD INSPECTOR"):
    left_panel = pygame.Rect(15, 15, 290, HEIGHT - 30)
    pygame.draw.rect(SCREEN, COLOR_PANEL, left_panel, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, left_panel, 1, border_radius=6)

    if not card:
        draw_text(title, FONT_BOLD, COLOR_ACCENT, (35, 28))
        draw_text("Chua chon la bai nao.", FONT, (190, 190, 190), (35, 60))
        return

    art_h = 250 if current_state == GameState.BATTLE else 310
    card_art = pygame.Rect(35, 28, 250, art_h)
    scaled_img = get_scaled_card_image(card, 250, art_h)
    if scaled_img:
        SCREEN.blit(scaled_img, (35, 28))
    else:
        pygame.draw.rect(SCREEN, (30, 30, 40), card_art, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_ACCENT, card_art, 2, border_radius=4)

    info_y = 28 + art_h + 10
    draw_text(str(card.get("name", ""))[:26], FONT_BOLD, COLOR_TEXT, (35, info_y))

    ctype = str(card.get("type", "Monster"))
    if is_monster_card(card):
        lvl = get_card_level(card)
        req_trib = get_required_tributes(card)
        meta_line = f"[{ctype} | LV:{lvl} | TRIB:{req_trib}]"
        stat_line = f"ATK/ {card.get('ATK', 0)}   DEF/ {card.get('DEF', 0)}"
    else:
        meta_line = f"[{ctype}]"
        stat_line = "Spell / Trap Effect Card"

    draw_text(meta_line[:34], FONT, COLOR_ACCENT, (35, info_y + 22))
    draw_text(stat_line, FONT_BOLD, COLOR_TEXT, (35, info_y + 42))

    desc_y = info_y + 68
    desc_h = (HEIGHT - 30) - desc_y - 12
    desc_box = pygame.Rect(35, desc_y, 250, max(120, desc_h))
    pygame.draw.rect(SCREEN, (30, 10, 10), desc_box, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, desc_box, 1, border_radius=4)

    raw_desc = card.get("effect") or card.get("desc") or "Khong co mo ta."
    desc_text = strip_accents(str(raw_desc)).replace("\r\n", " ").replace("\n", " ")
    words = desc_text.split(" ")
    line = ""
    line_y = desc_y + 8
    max_y = desc_y + desc_box.height - 20

    for word in words:
        if not word:
            continue
        test_line = f"{line}{word} ".strip()
        if FONT.size(test_line)[0] <= 234:
            line = test_line
        else:
            if line:
                draw_text(line, FONT, (230, 230, 230), (42, line_y))
                line_y += 17
                if line_y > max_y:
                    break
            line = word

    if line and line_y <= max_y:
        draw_text(line, FONT, (230, 230, 230), (42, line_y))


def render_login_screen():
    draw_honeycomb_bg()
    global btn_login_rect, btn_register_rect
    center_x, center_y = WIDTH // 2, HEIGHT // 2
    mouse_pos = pygame.mouse.get_pos()

    panel = pygame.Rect(center_x - 190, center_y - 200, 380, 400)
    pygame.draw.rect(SCREEN, COLOR_PANEL, panel, border_radius=8)
    pygame.draw.rect(SCREEN, COLOR_BORDER, panel, 2, border_radius=8)

    draw_text("DANG NHAP & DANG KY", FONT_TITLE, COLOR_ACCENT, (center_x, center_y - 165), center=True)

    draw_text("Tai khoan:", FONT_BOLD, COLOR_TEXT, (center_x - 150, center_y - 120))
    u_box = pygame.Rect(center_x - 150, center_y - 95, 300, 35)
    u_col = COLOR_ACCENT if active_input_field == "username" else COLOR_BORDER
    pygame.draw.rect(SCREEN, (30, 30, 40), u_box, border_radius=4)
    pygame.draw.rect(SCREEN, u_col, u_box, 1, border_radius=4)
    draw_text(login_user_input, FONT, COLOR_TEXT, (u_box.x + 10, u_box.y + 8))

    draw_text("Mat khau:", FONT_BOLD, COLOR_TEXT, (center_x - 150, center_y - 50))
    p_box = pygame.Rect(center_x - 150, center_y - 25, 300, 35)
    p_col = COLOR_ACCENT if active_input_field == "password" else COLOR_BORDER
    pygame.draw.rect(SCREEN, (30, 30, 40), p_box, border_radius=4)
    pygame.draw.rect(SCREEN, p_col, p_box, 1, border_radius=4)
    draw_text("*" * len(login_pass_input), FONT, COLOR_TEXT, (p_box.x + 10, p_box.y + 8))

    btn_login_rect = pygame.Rect(center_x - 150, center_y + 30, 300, 38)
    is_l_hover = btn_login_rect.collidepoint(mouse_pos)
    pygame.draw.rect(SCREEN, COLOR_PANEL_HOVER if is_l_hover else (30, 100, 50), btn_login_rect, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_login_rect, 1, border_radius=6)
    draw_text("DANG NHAP", FONT_BOLD, COLOR_TEXT, btn_login_rect.center, center=True)

    btn_register_rect = pygame.Rect(center_x - 150, center_y + 80, 300, 38)
    is_r_hover = btn_register_rect.collidepoint(mouse_pos)
    pygame.draw.rect(SCREEN, COLOR_PANEL_HOVER if is_r_hover else (50, 70, 130), btn_register_rect, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_register_rect, 1, border_radius=6)
    draw_text("DANG KY TAI KHOAN", FONT_BOLD, COLOR_TEXT, btn_register_rect.center, center=True)

    if login_status_msg:
        draw_text(login_status_msg, FONT, COLOR_ACCENT, (center_x, center_y + 143), center=True)


def render_menu():
    draw_honeycomb_bg()
    center_x, center_y = WIDTH // 2, HEIGHT // 2 - 20
    mouse_pos = pygame.mouse.get_pos()

    points = [(center_x, center_y - 120), (center_x - 140, center_y + 80), (center_x + 140, center_y + 80)]
    pygame.draw.polygon(SCREEN, (35, 10, 10), points)
    pygame.draw.polygon(SCREEN, COLOR_BORDER, points, 3)

    draw_text("ALGO CARDS: DECK SYSTEM", FONT_TITLE, COLOR_ACCENT, (center_x, center_y - 75), center=True)
    draw_text(f"Xin chao: {logged_username or 'Guest'}", FONT, (180, 255, 180), (center_x, center_y - 42), center=True)

    menu_items = [
        ("Xay dung Bo bai (Deck Builder)", GameState.DECK_BUILDER),
        ("Dau truong Online (VS AI)", GameState.BATTLE),
        ("Dang xuat", GameState.LOGIN)
    ]

    start_y = center_y - 20
    for idx, (text, _) in enumerate(menu_items):
        rect = pygame.Rect(center_x - 140, start_y + idx * 50, 280, 40)
        is_hover = rect.collidepoint(mouse_pos)
        color = COLOR_PANEL_HOVER if is_hover else COLOR_PANEL
        pygame.draw.rect(SCREEN, color, rect, border_radius=6)
        pygame.draw.rect(SCREEN, COLOR_BORDER, rect, 1, border_radius=6)
        draw_text(text, FONT_BOLD, COLOR_TEXT, rect.center, center=True)


def render_card_thumbnail(x, y, width, height, card, is_selected=False):
    rect = pygame.Rect(x, y, width, height)
    scaled_img = get_scaled_card_image(card, width, height)
    if scaled_img:
        SCREEN.blit(scaled_img, (x, y))
    else:
        ctype = str(card.get("type", "Monster"))
        frame_color = COLOR_MONSTER if "Monster" in ctype else (COLOR_TRAP if "Trap" in ctype else COLOR_SPELL)
        pygame.draw.rect(SCREEN, (40, 40, 50), rect, border_radius=3)
        pygame.draw.rect(SCREEN, frame_color, rect, 1, border_radius=3)
        draw_text(str(card.get("name", ""))[:8], FONT, COLOR_TEXT, (x + 2, y + 2))

    border_col = COLOR_ACCENT if is_selected else (100, 100, 100)
    pygame.draw.rect(SCREEN, border_col, rect, 2 if is_selected else 1, border_radius=3)


def render_deck_builder():
    draw_honeycomb_bg()
    global right_list_rects, main_deck_rects, extra_deck_rects, side_deck_rects, btn_save_deck_rect
    right_list_rects = []
    main_deck_rects = []
    extra_deck_rects = []
    side_deck_rects = []
    mouse_pos = pygame.mouse.get_pos()

    render_card_inspector(selected_card, title="DECK CARD TEXT")

    center_panel = pygame.Rect(320, 15, 620, HEIGHT - 30)
    pygame.draw.rect(SCREEN, (25, 25, 35), center_panel, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, center_panel, 1, border_radius=6)

    top_tools = pygame.Rect(335, 25, 590, 35)
    pygame.draw.rect(SCREEN, COLOR_PANEL, top_tools, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, top_tools, 1, border_radius=4)
    status_suffix = f" | {login_status_msg}" if login_status_msg else ""
    draw_text(f"Main: {len(user_main_deck)}/40 | [ESC] Menu{status_suffix}"[:62], FONT_BOLD, COLOR_TEXT, (345, 32))

    btn_save_deck_rect = pygame.Rect(790, 28, 120, 28)
    is_save_hover = btn_save_deck_rect.collidepoint(mouse_pos)
    pygame.draw.rect(SCREEN, (40, 120, 60) if is_save_hover else (20, 80, 40), btn_save_deck_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_ACCENT, btn_save_deck_rect, 1, border_radius=4)
    draw_text("LUU DECK", FONT_BOLD, COLOR_TEXT, btn_save_deck_rect.center, center=True)

    main_deck_box = pygame.Rect(335, 68, 590, 315)
    pygame.draw.rect(SCREEN, (18, 18, 25), main_deck_box, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, main_deck_box, 1, border_radius=6)
    draw_text("Main Deck (40 slots - Click de xoa):", FONT_BOLD, COLOR_ACCENT, (345, 74))

    for idx in range(40):
        col = idx % 10
        row = idx // 10
        c_x = 343 + col * 57
        c_y = 96 + row * 72
        slot_rect = pygame.Rect(c_x, c_y, 48, 68)
        pygame.draw.rect(SCREEN, (30, 32, 42), slot_rect, border_radius=3)
        pygame.draw.rect(SCREEN, (50, 55, 70), slot_rect, 1, border_radius=3)
        if idx < len(user_main_deck):
            card = user_main_deck[idx]
            main_deck_rects.append((slot_rect, idx))
            render_card_thumbnail(c_x, c_y, 48, 68, card)

    extra_box = pygame.Rect(335, 390, 590, 140)
    pygame.draw.rect(SCREEN, COLOR_PANEL, extra_box, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, extra_box, 1, border_radius=6)
    draw_text("Extra Deck (15 slots):", FONT_BOLD, COLOR_TEXT, (345, 396))
    for idx in range(15):
        col = idx % 8
        row = idx // 8
        c_x = 343 + col * 57
        c_y = 416 + row * 56
        slot_rect = pygame.Rect(c_x, c_y, 48, 52)
        pygame.draw.rect(SCREEN, (40, 20, 20), slot_rect, border_radius=3)
        if idx < len(user_extra_deck):
            card = user_extra_deck[idx]
            extra_deck_rects.append((slot_rect, idx))
            render_card_thumbnail(c_x, c_y, 48, 52, card)

    side_box = pygame.Rect(335, 538, 590, 140)
    pygame.draw.rect(SCREEN, COLOR_PANEL, side_box, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, side_box, 1, border_radius=6)
    draw_text("Side Deck (15 slots):", FONT_BOLD, COLOR_TEXT, (345, 544))
    for idx in range(15):
        col = idx % 8
        row = idx // 8
        c_x = 343 + col * 57
        c_y = 564 + row * 56
        slot_rect = pygame.Rect(c_x, c_y, 48, 52)
        pygame.draw.rect(SCREEN, (40, 20, 20), slot_rect, border_radius=3)
        if idx < len(user_side_deck):
            card = user_side_deck[idx]
            side_deck_rects.append((slot_rect, idx))
            render_card_thumbnail(c_x, c_y, 48, 52, card)

    right_panel = pygame.Rect(955, 15, 310, HEIGHT - 30)
    pygame.draw.rect(SCREEN, COLOR_PANEL, right_panel, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, right_panel, 1, border_radius=6)

    search_box_rect = pygame.Rect(970, 30, 280, 32)
    bg_search = (70, 20, 20) if search_active else (40, 40, 50)
    pygame.draw.rect(SCREEN, bg_search, search_box_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_ACCENT if search_active else COLOR_BORDER, search_box_rect, 1, border_radius=4)
    display_text = search_query if search_query else "Nhap ten card de tim..."
    txt_col = COLOR_TEXT if search_query else (150, 150, 150)
    draw_text(display_text, FONT, txt_col, (search_box_rect.x + 10, search_box_rect.y + 7))

    if search_query.strip() != "":
        filtered_cards = get_filtered_cards(search_query)
        results_header = pygame.Rect(970, 70, 280, 30)
        pygame.draw.rect(SCREEN, (30, 10, 10), results_header, border_radius=4)
        draw_text(f"Ket qua ({len(filtered_cards)}) - Keo tha vao Deck", FONT, COLOR_ACCENT, (980, 76))

        ry = 110 - scroll_offset
        for card in filtered_cards:
            if -60 < ry < HEIGHT:
                item_rect = pygame.Rect(970, ry, 280, 52)
                is_sel = bool(selected_card and selected_card.get("id") == card.get("id"))
                right_list_rects.append((item_rect, card))
                render_card_thumbnail(970, ry, 38, 52, card, is_selected=is_sel)
                draw_text(str(card.get("name", ""))[:24], FONT_BOLD, COLOR_TEXT, (1018, ry + 6))
                draw_text(f"LV: {get_card_level(card)} | ATK: {card.get('ATK', 0)} / DEF: {card.get('DEF', 0)}", FONT, (200, 200, 200), (1018, ry + 28))
            ry += 56

    if dragging_card:
        render_card_thumbnail(mouse_pos[0] - 20, mouse_pos[1] - 30, 40, 56, dragging_card, is_selected=True)


def render_battle_field():
    draw_honeycomb_bg()
    global game_engine, battle_log, btn_next_phase_rect, hand_card_rects, field_monster_rects, field_st_rects
    global btn_summon_atk_rect, btn_set_def_rect, btn_change_pos_rect, btn_activate_st_rect, btn_set_st_rect, selected_card
    hand_card_rects = []
    field_monster_rects = []
    field_st_rects = []
    mouse_pos = pygame.mouse.get_pos()

    if not game_engine:
        init_battle()

    inspected = selected_hand_card or selected_card
    if not inspected and game_engine.player1.hand:
        inspected = game_engine.player1.hand[0]
    render_card_inspector(inspected, title="BATTLE CARD TEXT")

    pygame.draw.rect(SCREEN, (160, 20, 20), pygame.Rect(330, 12, 295, 32), border_radius=4)
    pygame.draw.rect(SCREEN, (20, 120, 40), pygame.Rect(655, 12, 295, 32), border_radius=4)

    draw_text(f"{game_engine.player2.username} | LP:{game_engine.player2.lp} | D:{len(game_engine.player2.deck)}", FONT_BOLD, COLOR_TEXT, (338, 19))
    draw_text(f"{game_engine.player1.username} | LP:{game_engine.player1.lp} | D:{len(game_engine.player1.deck)}", FONT_BOLD, COLOR_TEXT, (663, 19))

    mat_rect = pygame.Rect(330, 52, 620, 625)
    pygame.draw.rect(SCREEN, (18, 18, 26), mat_rect, border_radius=8)
    pygame.draw.rect(SCREEN, COLOR_BORDER, mat_rect, 2, border_radius=8)

    is_ai_turn = (game_engine.current_turn_player is game_engine.player2) and not game_engine.game_over
    header_txt = (
        f"WINNER: {game_engine.winner}"
        if game_engine.game_over
        else f"LUOT {game_engine.turn_count}: {game_engine.current_phase} ({game_engine.current_turn_player.username})"
    )
    draw_text(header_txt, FONT_BOLD, COLOR_ACCENT, (640, 70), center=True)

    # Banner hien thi trang thai AI dang xu ly / hanh dong vua thuc hien
    banner_rect = pygame.Rect(348, 86, 584, 24)
    banner_bg = (95, 25, 25) if is_ai_turn else (28, 36, 48)
    pygame.draw.rect(SCREEN, banner_bg, banner_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_ACCENT if is_ai_turn else COLOR_BORDER, banner_rect, 1, border_radius=4)
    status_line = ai_action_banner if ai_action_banner else "Luot cua ban: Chon bai tren tay hoac tren san."
    draw_text(status_line[:76], FONT, COLOR_ACCENT if is_ai_turn else COLOR_TEXT, banner_rect.center, center=True)

    btn_next_phase_rect = pygame.Rect(640 - 85, 116, 170, 26)
    is_ph_hover = btn_next_phase_rect.collidepoint(mouse_pos) and not is_ai_turn
    pygame.draw.rect(SCREEN, COLOR_PANEL_HOVER if is_ph_hover else COLOR_PANEL, btn_next_phase_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_next_phase_rect, 1, border_radius=4)
    draw_text("AI DANG DANH..." if is_ai_turn else "CHUYEN PHASE", FONT_BOLD, COLOR_TEXT, btn_next_phase_rect.center, center=True)

    # --- P2 SPELL/TRAP ZONE (y = 150) ---
    for idx in range(5):
        sx = 370 + idx * 110
        sy = 150
        s_rect = pygame.Rect(sx, sy, 54, 42)
        pygame.draw.rect(SCREEN, (28, 22, 34), s_rect, border_radius=3)
        pygame.draw.rect(SCREEN, (70, 55, 85), s_rect, 1, border_radius=3)
        if idx < len(game_engine.player2.spells_traps):
            st = game_engine.player2.spells_traps[idx]
            field_st_rects.append((s_rect, "P2", idx))
            if st.face_down:
                pygame.draw.rect(SCREEN, (95, 30, 80), s_rect, border_radius=3)
                pygame.draw.rect(SCREEN, COLOR_BORDER, s_rect, 1, border_radius=3)
                draw_text("SET S/T", FONT, COLOR_TEXT, s_rect.center, center=True)
            else:
                render_card_thumbnail(sx, sy, 54, 42, st.card)

    # --- P2 MONSTER ZONE (y = 200) ---
    for idx in range(5):
        mx = 370 + idx * 110
        my = 200
        m_rect = pygame.Rect(mx, my, 60, 76)
        pygame.draw.rect(SCREEN, (26, 26, 36), m_rect, border_radius=4)
        pygame.draw.rect(SCREEN, (55, 60, 75), m_rect, 1, border_radius=4)
        if idx < len(game_engine.player2.monsters):
            m = game_engine.player2.monsters[idx]
            field_monster_rects.append((m_rect, "P2", idx))
            if m.face_down:
                pygame.draw.rect(SCREEN, (70, 35, 20), m_rect, border_radius=4)
                pygame.draw.rect(SCREEN, COLOR_BORDER, m_rect, 1, border_radius=4)
                draw_text("SET", FONT_BOLD, COLOR_ACCENT, m_rect.center, center=True)
                draw_text("??? [DEF]", FONT, COLOR_ACCENT, (mx - 2, my + 78))
            else:
                render_card_thumbnail(mx, my, 60, 76, m.card, is_selected=(selected_attacker_idx is not None and game_engine.current_phase == "BATTLE PHASE"))
                draw_text(f"{m.atk}/{m.defense} [{m.position}]", FONT, COLOR_ACCENT, (mx - 6, my + 78))

    # --- P1 MONSTER ZONE (y = 304) ---
    for idx in range(5):
        mx = 370 + idx * 110
        my = 304
        m_rect = pygame.Rect(mx, my, 60, 76)
        pygame.draw.rect(SCREEN, (26, 26, 36), m_rect, border_radius=4)
        pygame.draw.rect(SCREEN, (55, 60, 75), m_rect, 1, border_radius=4)
        if idx < len(game_engine.player1.monsters):
            m = game_engine.player1.monsters[idx]
            field_monster_rects.append((m_rect, "P1", idx))
            is_sel = (selected_attacker_idx == idx) or (idx in selected_tribute_indices)
            if m.face_down:
                pygame.draw.rect(SCREEN, (60, 45, 25), m_rect, border_radius=4)
                pygame.draw.rect(SCREEN, COLOR_ACCENT if is_sel else COLOR_BORDER, m_rect, 2 if is_sel else 1, border_radius=4)
                draw_text("SET", FONT_BOLD, COLOR_ACCENT, m_rect.center, center=True)
                draw_text(f"{m.atk}/{m.defense} [SET]", FONT, (255, 215, 120), (mx - 6, my + 78))
            else:
                render_card_thumbnail(mx, my, 60, 76, m.card, is_selected=is_sel)
                draw_text(f"{m.atk}/{m.defense} [{m.position}]", FONT, (140, 255, 140), (mx - 6, my + 78))

    # --- P1 SPELL/TRAP ZONE (y = 406) ---
    for idx in range(5):
        sx = 370 + idx * 110
        sy = 406
        s_rect = pygame.Rect(sx, sy, 54, 42)
        pygame.draw.rect(SCREEN, (28, 22, 34), s_rect, border_radius=3)
        pygame.draw.rect(SCREEN, (70, 55, 85), s_rect, 1, border_radius=3)
        if idx < len(game_engine.player1.spells_traps):
            st = game_engine.player1.spells_traps[idx]
            field_st_rects.append((s_rect, "P1", idx))
            is_st_sel = (selected_st_idx == idx)
            if st.face_down:
                pygame.draw.rect(SCREEN, (95, 30, 80), s_rect, border_radius=3)
                pygame.draw.rect(SCREEN, COLOR_ACCENT if is_st_sel else COLOR_BORDER, s_rect, 2 if is_st_sel else 1, border_radius=3)
                draw_text("TRAP" if st.is_trap else "SPELL", FONT, COLOR_TEXT, s_rect.center, center=True)
            else:
                render_card_thumbnail(sx, sy, 54, 42, st.card, is_selected=is_st_sel)

    # --- HANG NUT HANH DONG (y = 460) ---
    btn_summon_atk_rect = pygame.Rect(345, 460, 108, 26)
    btn_set_def_rect = pygame.Rect(460, 460, 92, 26)
    btn_change_pos_rect = pygame.Rect(559, 460, 96, 26)
    btn_activate_st_rect = pygame.Rect(662, 460, 118, 26)
    btn_set_st_rect = pygame.Rect(787, 460, 95, 26)

    pygame.draw.rect(SCREEN, (35, 110, 55), btn_summon_atk_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_summon_atk_rect, 1, border_radius=4)
    draw_text("SUMMON ATK", FONT, COLOR_TEXT, btn_summon_atk_rect.center, center=True)

    pygame.draw.rect(SCREEN, (90, 65, 25), btn_set_def_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_set_def_rect, 1, border_radius=4)
    draw_text("SET DEF", FONT, COLOR_TEXT, btn_set_def_rect.center, center=True)

    pygame.draw.rect(SCREEN, (45, 75, 120), btn_change_pos_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_change_pos_rect, 1, border_radius=4)
    draw_text("DOI TU THE", FONT, COLOR_TEXT, btn_change_pos_rect.center, center=True)

    pygame.draw.rect(SCREEN, (25, 115, 85), btn_activate_st_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_activate_st_rect, 1, border_radius=4)
    draw_text("ACTIVATE S/T", FONT, COLOR_TEXT, btn_activate_st_rect.center, center=True)

    pygame.draw.rect(SCREEN, (125, 35, 100), btn_set_st_rect, border_radius=4)
    pygame.draw.rect(SCREEN, COLOR_BORDER, btn_set_st_rect, 1, border_radius=4)
    draw_text("SET S/T", FONT, COLOR_TEXT, btn_set_st_rect.center, center=True)

    req_trib = get_required_tributes(selected_hand_card) if (selected_hand_card and is_monster_card(selected_hand_card)) else 0
    trib_info = f" | Trib:{len(selected_tribute_indices)}/{req_trib}" if req_trib > 0 else ""
    lv_info = f"LV{get_card_level(selected_hand_card)}" if (selected_hand_card and is_monster_card(selected_hand_card)) else "S/T"
    draw_text(f"Tay bai ({lv_info}{trib_info}):", FONT_BOLD, COLOR_TEXT, (345, 495))

    for idx, card in enumerate(game_engine.player1.hand[:7]):
        hx = 345 + idx * 78
        hy = 520
        card_rect = pygame.Rect(hx, hy, 65, 88)
        hand_card_rects.append((card_rect, card))
        is_c_sel = bool(selected_hand_card and card is selected_hand_card)
        render_card_thumbnail(hx, hy, 65, 88, card, is_selected=is_c_sel)

    log_box = pygame.Rect(960, 52, 305, 625)
    pygame.draw.rect(SCREEN, COLOR_PANEL, log_box, border_radius=6)
    pygame.draw.rect(SCREEN, COLOR_BORDER, log_box, 1, border_radius=6)
    draw_text("Nhat ky tran dau (Duel Log):", FONT_BOLD, COLOR_ACCENT, (970, 64))

    ly = 94
    for entry in battle_log[-27:]:
        draw_text(str(entry)[:45], FONT, COLOR_TEXT, (970, ly))
        ly += 20

    draw_text("Nhan [ESC] de quay ve Menu", FONT, (180, 180, 180), (640, HEIGHT - 18), center=True)


async def main():
    global current_state, ALL_CARDS, card_by_id, selected_card, user_main_deck
    global search_query, search_active, dragging_card, scroll_offset
    global login_user_input, login_pass_input, active_input_field, game_engine, battle_log
    global selected_attacker_idx, selected_hand_card, selected_tribute_indices, selected_st_idx
    global ai_action_banner, ai_step_timer_ms

    card_loader = CardLoader()
    try:
        ALL_CARDS = card_loader.load_and_validate()
    except Exception:
        ALL_CARDS = []

    card_by_id = {str(c["id"]): c for c in ALL_CARDS if isinstance(c, dict) and "id" in c}
    if ALL_CARDS and not selected_card:
        selected_card = ALL_CARDS[0]

    clock = pygame.time.Clock()
    running = True

    while running:
        dt_ms = clock.tick(60)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            if event.type == pygame.MOUSEWHEEL:
                mouse_pos = pygame.mouse.get_pos()
                if mouse_pos[0] > 955:
                    scroll_offset -= event.y * 30
                    scroll_offset = max(0, scroll_offset)

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mouse_pos = pygame.mouse.get_pos()
                center_x, center_y = WIDTH // 2, HEIGHT // 2

                if current_state == GameState.LOGIN:
                    u_box = pygame.Rect(center_x - 150, center_y - 95, 300, 35)
                    p_box = pygame.Rect(center_x - 150, center_y - 25, 300, 35)

                    if u_box.collidepoint(mouse_pos):
                        active_input_field = "username"
                    elif p_box.collidepoint(mouse_pos):
                        active_input_field = "password"
                    elif btn_login_rect and btn_login_rect.collidepoint(mouse_pos):
                        if login_user_input and login_pass_input:
                            await api_auth("/api/login", login_user_input, login_pass_input)
                    elif btn_register_rect and btn_register_rect.collidepoint(mouse_pos):
                        if login_user_input and login_pass_input:
                            await api_auth("/api/register", login_user_input, login_pass_input)

                elif current_state == GameState.MENU:
                    menu_cy = HEIGHT // 2 - 20
                    if pygame.Rect(center_x - 140, menu_cy - 20, 280, 40).collidepoint(mouse_pos):
                        current_state = GameState.DECK_BUILDER
                    elif pygame.Rect(center_x - 140, menu_cy + 30, 280, 40).collidepoint(mouse_pos):
                        init_battle()
                        current_state = GameState.BATTLE
                    elif pygame.Rect(center_x - 140, menu_cy + 80, 280, 40).collidepoint(mouse_pos):
                        current_state = GameState.LOGIN

                elif current_state == GameState.DECK_BUILDER:
                    search_box_rect = pygame.Rect(970, 30, 280, 32)
                    search_active = search_box_rect.collidepoint(mouse_pos)

                    if btn_save_deck_rect and btn_save_deck_rect.collidepoint(mouse_pos):
                        await api_sync_progress()

                    for rect, card in right_list_rects:
                        if rect.collidepoint(mouse_pos):
                            selected_card = card
                            dragging_card = card

                    for rect, idx in main_deck_rects:
                        if rect.collidepoint(mouse_pos) and idx < len(user_main_deck):
                            user_main_deck.pop(idx)

                elif current_state == GameState.BATTLE and game_engine and game_engine.current_turn_player is game_engine.player1:
                    if btn_next_phase_rect and btn_next_phase_rect.collidepoint(mouse_pos):
                        selected_attacker_idx = None
                        selected_tribute_indices = []
                        selected_st_idx = None
                        msg = game_engine.next_phase()
                        battle_log.append(msg)
                        recorder.log(game_engine.turn_count, game_engine.current_phase, game_engine.current_turn_player.username, "NEXT_PHASE", msg)
                        if game_engine.current_turn_player is game_engine.player2:
                            ai_action_banner = f"[AI] {msg}"
                            ai_step_timer_ms = 0
                    elif btn_summon_atk_rect and btn_summon_atk_rect.collidepoint(mouse_pos) and selected_hand_card:
                        cid = str(selected_hand_card.get("id"))
                        ok, msg = game_engine.summon_monster(cid, position="ATK", tribute_indices=selected_tribute_indices, face_down=False)
                        battle_log.append(msg)
                        if ok:
                            selected_hand_card = None
                            selected_tribute_indices = []
                            _finalize_game_if_needed()
                    elif btn_set_def_rect and btn_set_def_rect.collidepoint(mouse_pos) and selected_hand_card:
                        cid = str(selected_hand_card.get("id"))
                        ok, msg = game_engine.set_monster(cid, tribute_indices=selected_tribute_indices)
                        battle_log.append(msg)
                        if ok:
                            selected_hand_card = None
                            selected_tribute_indices = []
                            _finalize_game_if_needed()
                    elif btn_change_pos_rect and btn_change_pos_rect.collidepoint(mouse_pos) and selected_tribute_indices:
                        ok, msg = game_engine.toggle_position(selected_tribute_indices[0])
                        battle_log.append(msg)
                        if ok:
                            selected_tribute_indices = []
                    elif btn_activate_st_rect and btn_activate_st_rect.collidepoint(mouse_pos):
                        if selected_st_idx is not None:
                            ok, msg = game_engine.activate_set_spell_trap(selected_st_idx)
                            battle_log.append(msg)
                            if ok:
                                selected_st_idx = None
                                _finalize_game_if_needed()
                        elif selected_hand_card and not is_monster_card(selected_hand_card):
                            cid = str(selected_hand_card.get("id"))
                            ok, msg = game_engine.activate_spell(cid)
                            battle_log.append(msg)
                            if ok:
                                selected_hand_card = None
                                _finalize_game_if_needed()
                    elif btn_set_st_rect and btn_set_st_rect.collidepoint(mouse_pos) and selected_hand_card:
                        cid = str(selected_hand_card.get("id"))
                        ok, msg = game_engine.set_spell_trap(cid)
                        battle_log.append(msg)
                        if ok:
                            selected_hand_card = None
                    else:
                        handled = False
                        for rect, owner, idx in field_st_rects:
                            if rect.collidepoint(mouse_pos):
                                if owner == "P1":
                                    st_obj = game_engine.player1.spells_traps[idx]
                                    selected_card = st_obj.card
                                    selected_st_idx = None if selected_st_idx == idx else idx
                                    selected_hand_card = None
                                else:
                                    opp_st = game_engine.player2.spells_traps[idx]
                                    if not opp_st.face_down:
                                        selected_card = opp_st.card
                                handled = True
                                break

                        if not handled:
                            for rect, owner, idx in field_monster_rects:
                                if rect.collidepoint(mouse_pos):
                                    if owner == "P1":
                                        mon_obj = game_engine.player1.monsters[idx]
                                        selected_card = mon_obj.card
                                        selected_st_idx = None
                                        if game_engine.current_phase == "BATTLE PHASE":
                                            if not mon_obj.has_attacked:
                                                if not game_engine.player2.monsters:
                                                    ok, msg = game_engine.attack(idx, None)
                                                    battle_log.append(msg)
                                                    _finalize_game_if_needed()
                                                else:
                                                    selected_attacker_idx = idx
                                        elif game_engine.current_phase in ("MAIN PHASE 1", "MAIN PHASE 2"):
                                            if idx in selected_tribute_indices:
                                                selected_tribute_indices.remove(idx)
                                            else:
                                                selected_tribute_indices.append(idx)
                                        handled = True
                                        break
                                    elif owner == "P2":
                                        opp_mon = game_engine.player2.monsters[idx]
                                        if not opp_mon.face_down:
                                            selected_card = opp_mon.card
                                        if game_engine.current_phase == "BATTLE PHASE" and selected_attacker_idx is not None:
                                            ok, msg = game_engine.attack(selected_attacker_idx, idx)
                                            battle_log.append(msg)
                                            selected_attacker_idx = None
                                            _finalize_game_if_needed()
                                        handled = True
                                        break

                        if not handled:
                            for rect, card in hand_card_rects:
                                if rect.collidepoint(mouse_pos):
                                    selected_card = card
                                    selected_hand_card = card
                                    selected_tribute_indices = []
                                    selected_st_idx = None
                                    break

            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if dragging_card and current_state == GameState.DECK_BUILDER:
                    mouse_pos = pygame.mouse.get_pos()
                    main_deck_box = pygame.Rect(335, 68, 590, 315)
                    if main_deck_box.collidepoint(mouse_pos):
                        allowed, msg = deck_rules.can_add_card(user_main_deck, dragging_card)
                        if allowed and len(user_main_deck) < 40:
                            user_main_deck.append(dict(dragging_card))
                        else:
                            login_status_msg = strip_accents(msg)
                    dragging_card = None

            if event.type == pygame.KEYDOWN:
                if current_state == GameState.LOGIN:
                    if event.key == pygame.K_TAB:
                        active_input_field = "password" if active_input_field == "username" else "username"
                    elif event.key == pygame.K_RETURN:
                        if login_user_input and login_pass_input:
                            await api_auth("/api/login", login_user_input, login_pass_input)
                    elif event.key == pygame.K_BACKSPACE:
                        if active_input_field == "username":
                            login_user_input = login_user_input[:-1]
                        else:
                            login_pass_input = login_pass_input[:-1]
                    elif event.unicode.isprintable():
                        if active_input_field == "username":
                            login_user_input += event.unicode
                        else:
                            login_pass_input += event.unicode

                elif current_state == GameState.DECK_BUILDER and search_active:
                    if event.key == pygame.K_BACKSPACE:
                        search_query = search_query[:-1]
                    elif event.key == pygame.K_RETURN:
                        search_active = False
                    elif event.unicode.isprintable():
                        search_query += event.unicode
                        scroll_offset = 0

                if event.key == pygame.K_ESCAPE and current_state != GameState.LOGIN:
                    current_state = GameState.MENU

        if current_state == GameState.BATTLE:
            step_ai_turn(dt_ms)

        if current_state == GameState.LOGIN:
            render_login_screen()
        elif current_state == GameState.MENU:
            render_menu()
        elif current_state == GameState.DECK_BUILDER:
            render_deck_builder()
        elif current_state == GameState.BATTLE:
            render_battle_field()

        pygame.display.flip()
        await asyncio.sleep(0)

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    asyncio.run(main())