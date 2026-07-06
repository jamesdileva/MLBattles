import random
import json
import os

# ============================================================
# DATA
# ============================================================

TYPES = ["Normal", "Fire", "Water", "Grass", "Electric", "Psychic", "Poison", "Rock"]

TYPE_EFFECTIVENESS = {
    ("Fire", "Fire"): 0.5, ("Fire", "Water"): 0.5, ("Fire", "Grass"): 2, ("Fire", "Rock"): 0.5,
    ("Water", "Fire"): 2, ("Water", "Water"): 0.5, ("Water", "Grass"): 0.5, ("Water", "Rock"): 2,
    ("Grass", "Fire"): 0.5, ("Grass", "Water"): 2, ("Grass", "Grass"): 0.5,
    ("Grass", "Poison"): 0.5, ("Grass", "Rock"): 2,
    ("Electric", "Water"): 2, ("Electric", "Grass"): 0.5, ("Electric", "Rock"): 0.5,
    ("Psychic", "Poison"): 2, ("Psychic", "Psychic"): 0.5, ("Psychic", "Rock"): 0.5,
    ("Poison", "Grass"): 2, ("Poison", "Poison"): 0.5, ("Poison", "Rock"): 0.5,
    ("Rock", "Fire"): 2, ("Rock", "Normal"): 0.5, ("Rock", "Poison"): 0.5,
    ("Normal", "Rock"): 0.5,
}

MOVES = {
    "Diet Fire Breath": {"type": "Fire", "power": 40},
    "Inferiorno": {"type": "Fire", "power": 110},
    "Soggy Splash": {"type": "Water", "power": 40},
    "Hydro Pump-fake": {"type": "Water", "power": 100},
    "Vine Whip-lash": {"type": "Grass", "power": 45},
    "Solar BEAM-boo": {"type": "Grass", "power": 120},
    "Static Hug": {"type": "Electric", "power": 40},
    "Thunder-Clutz": {"type": "Electric", "power": 90},
    "Tackle": {"type": "Normal", "power": 40},
    "HeadBUTT": {"type": "Normal", "power": 70},
    "Hyper Fang": {"type": "Normal", "power": 80},
    "Quick Stab": {"type": "Normal", "power": 60},
    "Psychedelic": {"type": "Psychic", "power": 50},
    "Mind Bend": {"type": "Psychic", "power": 90},
    "Smog-adjacent": {"type": "Poison", "power": 30},
    "Toxic Spill": {"type": "Poison", "power": 70},
    "Rock Toss": {"type": "Rock", "power": 50},
    "Boulder Fling": {"type": "Rock", "power": 85},
    "Scratch-ish": {"type": "Normal", "power": 35},
    "Slam Dunk": {"type": "Normal", "power": 85},
    "Bite-Sized": {"type": "Normal", "power": 60},
    "Splash (but useless)": {"type": "Normal", "power": 0},
    "Wrap Battle": {"type": "Normal", "power": 15},
    "Shadow Realm Peek": {"type": "Psychic", "power": 60},
}

BOOTMONS_DATA = {
    "Pika-Sue": {
        "types": ["Electric"],
        "base_stats": {"hp": 35, "atk": 55, "def": 40, "spd": 90},
        "evolution": ("Pika-Sue-perstar", 14),
        "learnset": {1: "Static Hug", 9: "Thunder-Clutz", 18: "HeadBUTT", 22: "Slam Dunk"},
        "desc": "A yellow rodent drawn entirely from memory. Its cheeks look like ketchup packets."
    },
    "Pika-Sue-perstar": {
        "types": ["Electric"],
        "base_stats": {"hp": 60, "atk": 85, "def": 60, "spd": 120},
        "evolution": None,
        "learnset": {1: "Static Hug", 9: "Thunder-Clutz", 18: "HeadBUTT", 22: "Slam Dunk"},
        "desc": "Now with more attitude and a poorly drawn lightning bolt."
    },
    "Squirt-L": {
        "types": ["Water"],
        "base_stats": {"hp": 44, "atk": 48, "def": 65, "spd": 43},
        "evolution": ("Squirt-L-Esauce", 16),
        "learnset": {1: "Soggy Splash", 1: "Tackle", 10: "Bite-Sized", 18: "Hydro Pump-fake"},
        "desc": "A tiny turtle that sprayed water once. It was kinda damp."
    },
    "Squirt-L-Esauce": {
        "types": ["Water"],
        "base_stats": {"hp": 70, "atk": 78, "def": 95, "spd": 58},
        "evolution": None,
        "learnset": {1: "Soggy Splash", 1: "Tackle", 10: "Bite-Sized", 18: "Hydro Pump-fake"},
        "desc": "Still damp. Has cannons. Is vaguely threatening."
    },
    "Bulba-Sore": {
        "types": ["Grass"],
        "base_stats": {"hp": 45, "atk": 49, "def": 49, "spd": 45},
        "evolution": ("Bulba-Sore-gasm", 16),
        "learnset": {1: "Vine Whip-lash", 1: "Tackle", 8: "Smog-adjacent", 18: "Solar BEAM-boo"},
        "desc": "A dinosaur with a questionable growth on its back."
    },
    "Bulba-Sore-gasm": {
        "types": ["Grass"],
        "base_stats": {"hp": 70, "atk": 82, "def": 82, "spd": 60},
        "evolution": None,
        "learnset": {1: "Vine Whip-lash", 1: "Tackle", 8: "Smog-adjacent", 18: "Solar BEAM-boo"},
        "desc": "The growth bloomed. It smells like a gym sock."
    },
    "Barry-Zard": {
        "types": ["Fire"],
        "base_stats": {"hp": 78, "atk": 84, "def": 78, "spd": 100},
        "evolution": ("Barry-Zard-Over", 36),
        "learnset": {1: "Diet Fire Breath", 1: "Scratch-ish", 12: "Bite-Sized", 25: "Inferiorno"},
        "desc": "A fire lizard that really wants to be a dragon but isn't."
    },
    "Barry-Zard-Over": {
        "types": ["Fire"],
        "base_stats": {"hp": 100, "atk": 120, "def": 100, "spd": 110},
        "evolution": None,
        "learnset": {1: "Diet Fire Breath", 1: "Scratch-ish", 12: "Bite-Sized", 25: "Inferiorno"},
        "desc": "It has wings now. Still not a dragon. Very angry about it."
    },
    "Rat-Fatal": {
        "types": ["Normal"],
        "base_stats": {"hp": 30, "atk": 56, "def": 35, "spd": 72},
        "evolution": ("Rat-Fatal-ity", 20),
        "learnset": {1: "Tackle", 1: "Bite-Sized", 10: "Hyper Fang"},
        "desc": "A rat. It's a rat. What more do you want?"
    },
    "Rat-Fatal-ity": {
        "types": ["Normal"],
        "base_stats": {"hp": 55, "atk": 81, "def": 60, "spd": 97},
        "evolution": None,
        "learnset": {1: "Tackle", 1: "Bite-Sized", 10: "Hyper Fang", 20: "HeadBUTT"},
        "desc": "Bigger rat. Has teeth. Run."
    },
    "Weeze-L": {
        "types": ["Poison"],
        "base_stats": {"hp": 65, "atk": 60, "def": 70, "spd": 60},
        "evolution": ("Weeze-L-Lung", 30),
        "learnset": {1: "Smog-adjacent", 1: "Tackle", 15: "Toxic Spill"},
        "desc": "Two heads, one brain cell between them."
    },
    "Weeze-L-Lung": {
        "types": ["Poison"],
        "base_stats": {"hp": 85, "atk": 80, "def": 95, "spd": 70},
        "evolution": None,
        "learnset": {1: "Smog-adjacent", 1: "Tackle", 15: "Toxic Spill", 30: "Slam Dunk"},
        "desc": "Now with three heads. Still zero brain cells."
    },
    "Snore-Laxative": {
        "types": ["Normal"],
        "base_stats": {"hp": 160, "atk": 110, "def": 65, "spd": 30},
        "evolution": None,
        "learnset": {1: "Tackle", 1: "HeadBUTT", 10: "Slam Dunk"},
        "desc": "A big sleepy guy. Blocks roads. Doesn't care."
    },
    "Jiggle-Puff-Daddy": {
        "types": ["Normal"],
        "base_stats": {"hp": 115, "atk": 45, "def": 20, "spd": 20},
        "evolution": None,
        "learnset": {1: "Scratch-ish", 1: "Wrap Battle", 8: "HeadBUTT"},
        "desc": "It sings a song that puts you to sleep. It is a war crime."
    },
    "Golly-Wobbles": {
        "types": ["Water"],
        "base_stats": {"hp": 95, "atk": 75, "def": 79, "spd": 81},
        "evolution": None,
        "learnset": {1: "Soggy Splash", 1: "Bite-Sized", 15: "Hydro Pump-fake"},
        "desc": "A sea serpent made of rubber. It honks when scared."
    },
    "Rock-Bottom": {
        "types": ["Rock"],
        "base_stats": {"hp": 40, "atk": 80, "def": 100, "spd": 20},
        "evolution": ("Rock-Fortress", 25),
        "learnset": {1: "Rock Toss", 1: "Tackle", 12: "Boulder Fling"},
        "desc": "Basically a rock with eyes. Not the sharpest tool in the shed."
    },
    "Rock-Fortress": {
        "types": ["Rock"],
        "base_stats": {"hp": 60, "atk": 100, "def": 140, "spd": 20},
        "evolution": None,
        "learnset": {1: "Rock Toss", 1: "Tackle", 12: "Boulder Fling", 25: "Slam Dunk"},
        "desc": "More rock. More eyes. Somehow more rock than before."
    },
    "Grim-Mace": {
        "types": ["Rock"],
        "base_stats": {"hp": 50, "atk": 95, "def": 80, "spd": 50},
        "evolution": None,
        "learnset": {1: "Rock Toss", 1: "Scratch-ish", 15: "Boulder Fling"},
        "desc": "A rock that looks like a face. It's not happy about existing."
    },
    "Moo-Two": {
        "types": ["Psychic"],
        "base_stats": {"hp": 106, "atk": 110, "def": 90, "spd": 130},
        "evolution": ("Moo-Three", 45),
        "learnset": {1: "Psychedelic", 1: "Shadow Realm Peek", 10: "Mind Bend", 25: "Slam Dunk"},
        "desc": "A psychic cow that escaped from a lab. It has seen things."
    },
    "Moo-Three": {
        "types": ["Psychic"],
        "base_stats": {"hp": 120, "atk": 130, "def": 100, "spd": 140},
        "evolution": None,
        "learnset": {1: "Psychedelic", 1: "Shadow Realm Peek", 10: "Mind Bend", 25: "Slam Dunk"},
        "desc": "Now with three heads. All psychic. All disappointed in you."
    },
}

ROUTES = [
    {
        "name": "Tall-ish Grass",
        "min_level": 2, "max_level": 5,
        "encounters": ["Pika-Sue", "Squirt-L", "Bulba-Sore", "Rat-Fatal", "Jiggle-Puff-Daddy"]
    },
    {
        "name": "Slightly Dark Cave",
        "min_level": 7, "max_level": 11,
        "encounters": ["Rock-Bottom", "Weeze-L", "Snore-Laxative", "Grim-Mace"]
    },
    {
        "name": "Beach Adjacent",
        "min_level": 12, "max_level": 17,
        "encounters": ["Golly-Wobbles", "Barry-Zard", "Jiggle-Puff-Daddy", "Squirt-L", "Pika-Sue"]
    },
    {
        "name": "Mysterious Lab Ruins",
        "min_level": 18, "max_level": 24,
        "encounters": ["Moo-Two", "Grim-Mace", "Weeze-L", "Rat-Fatal", "Pika-Sue-perstar"]
    },
    {
        "name": "Crusty Volcano",
        "min_level": 25, "max_level": 32,
        "encounters": ["Barry-Zard-Over", "Rock-Fortress", "Golly-Wobbles", "Moo-Two", "Snore-Laxative"]
    },
]

GYM_LEADER_BLOCK = {
    "name": "Block",
    "quote": "I'm hard as rocks! ...Wait, that came out wrong.",
    "defeat_quote": "I've been... stoned...",
    "badge": "Pebble of Participation",
    "team": [
        {"species": "Rock-Bottom", "level": 14, "moves": ["Rock Toss", "Tackle", "Boulder Fling", "HeadBUTT"]},
        {"species": "Snore-Laxative", "level": 15, "moves": ["HeadBUTT", "Tackle", "Slam Dunk", "Bite-Sized"]},
        {"species": "Grim-Mace", "level": 17, "moves": ["Rock Toss", "Scratch-ish", "Boulder Fling", "HeadBUTT"]},
    ]
}

ITEMS = {
    "Boot Ball": {"price": 100, "desc": "A ball that catches things. Probably."},
    "Ramen": {"price": 50, "desc": "Instant noodles. Heals 40 HP. Tastes like betrayal."},
    "Energy Drunk": {"price": 30, "desc": "D-rank energy drink. +5 ATK for the battle."},
}

# ============================================================
# CLASSES
# ============================================================

class Bootmon:
    def __init__(self, species, level, moves=None):
        self.species = species
        self.level = level
        self.xp = 0
        data = BOOTMONS_DATA[species]
        self.types = data["types"]
        base = data["base_stats"]
        self.max_hp = base["hp"] + level * 2
        self.hp = self.max_hp
        self.atk = base["atk"] + level
        self.defense = base["def"] + level
        self.spd = base["spd"] + level
        self.evolution = data["evolution"]
        learnset = data["learnset"]
        known = [m for lv, m in sorted(learnset.items()) if lv <= level]
        self.moves = (known[-4:] if len(known) >= 4 else known) if known else ["Tackle"]
        if moves:
            self.moves = moves

    def __repr__(self):
        return f"Lv{self.level} {self.species} ({self.hp}/{self.max_hp}HP)"

    def take_damage(self, amount):
        self.hp = max(0, self.hp - amount)

    def is_fainted(self):
        return self.hp <= 0

    def heal_full(self):
        self.hp = self.max_hp

    def gain_xp(self, amount):
        self.xp += amount
        needed = self.level * 20
        if self.xp >= needed:
            self.xp -= needed
            self.level_up()
            return True
        return False

    def level_up(self):
        self.level += 1
        base = BOOTMONS_DATA[self.species]["base_stats"]
        self.max_hp = base["hp"] + self.level * 2
        self.hp = self.max_hp
        self.atk = base["atk"] + self.level
        self.defense = base["def"] + self.level
        self.spd = base["spd"] + self.level
        print(f"  {self.species} grew to Lv.{self.level}!")

        learnset = BOOTMONS_DATA[self.species]["learnset"]
        if self.level in learnset:
            new_move = learnset[self.level]
            if new_move not in self.moves:
                self.moves.append(new_move)
                if len(self.moves) > 4:
                    self.moves.pop(0)
                print(f"  {self.species} learned {new_move}!")

        if self.evolution:
            evo_species, evo_level = self.evolution
            if self.level >= evo_level:
                print(f"\n  What?! {self.species} is evolving!")
                print(f"  ...")
                print(f"  {self.species} evolved into {evo_species}!")
                self.species = evo_species
                self.evolution = None
                base = BOOTMONS_DATA[self.species]["base_stats"]
                self.max_hp = base["hp"] + self.level * 2
                self.hp = self.max_hp
                self.atk = base["atk"] + self.level
                self.defense = base["def"] + self.level
                self.spd = base["spd"] + self.level


class Trainer:
    def __init__(self, name):
        self.name = name
        self.team = []
        self.inventory = {"Boot Ball": 5, "Ramen": 3, "Energy Drunk": 1}
        self.badges = []
        self.money = 500
        self.current_route = 0

    def add_bootmon(self, bootmon):
        if len(self.team) < 6:
            self.team.append(bootmon)
            return True
        return False

    def first_alive(self):
        for b in self.team:
            if not b.is_fainted():
                return b
        return None

    def all_fainted(self):
        return all(b.is_fainted() for b in self.team)

    def heal_all(self):
        for b in self.team:
            b.heal_full()


# ============================================================
# BATTLE SYSTEM
# ============================================================

def type_effectiveness(move_type, defender_types):
    mult = 1.0
    for dt in defender_types:
        key = (move_type, dt)
        if key in TYPE_EFFECTIVENESS:
            mult *= TYPE_EFFECTIVENESS[key]
    return mult


def calc_damage(attacker, defender, move_name):
    move = MOVES[move_name]
    power = move["power"]
    if power == 0:
        return 0, 1.0
    attack = attacker.atk
    defense = defender.defense
    level = attacker.level
    damage = ((2 * level / 5 + 2) * power * attack / defense / 50 + 2)
    damage *= random.uniform(0.85, 1.0)
    mult = type_effectiveness(move["type"], defender.types)
    damage = int(damage * mult)
    return max(1, damage), mult


def print_type_mult(msg, mult):
    if mult == 2:
        print(f"{msg} It's super effective!")
    elif mult == 0.5:
        print(f"{msg} It's not very effective...")
    elif mult == 0:
        print(f"{msg} It has no effect!")


def battle_menu():
    print("\n[1] Fight   [2] Bag   [3] Ball   [4] Switch   [5] Flee")
    while True:
        try:
            c = int(input("> "))
            if 1 <= c <= 5:
                return c
        except ValueError:
            pass
        print("Not a thing. Pick 1-5.")


def choose_move(bootmon):
    print(f"\n{bootmon.species} moves:")
    for i, m in enumerate(bootmon.moves, 1):
        move = MOVES[m]
        pwr = f", {move['power']}p" if move["power"] > 0 else ", ???"
        print(f"  [{i}] {m} ({move['type']}{pwr})")
    while True:
        try:
            c = int(input("> "))
            if 1 <= c <= len(bootmon.moves):
                return bootmon.moves[c - 1]
        except ValueError:
            pass
        print(f"Pick 1-{len(bootmon.moves)}.")


def choose_switch(trainer):
    alive_indices = []
    print()
    for i, b in enumerate(trainer.team, 1):
        status = " [OUT]" if b == trainer.first_alive() else ""
        if b.is_fainted():
            status = " [GONE]"
        print(f"  [{i}] {b}{status}")
        if not b.is_fainted():
            alive_indices.append(i)
    while True:
        try:
            c = int(input("> "))
            if c in alive_indices:
                return c - 1
        except ValueError:
            pass
        print("Not a valid pick.")


def enemy_turn(enemy, player_mon):
    enemy_move = random.choice(enemy.moves)
    e_move_data = MOVES[enemy_move]
    if e_move_data["power"] == 0:
        print(f"  {enemy.species} used {enemy_move}! ...Nothing happened.")
        return None
    edmg, emult = calc_damage(enemy, player_mon, enemy_move)
    player_mon.take_damage(edmg)
    msg = f"  {enemy.species} used {enemy_move}!"
    if emult != 1.0:
        print_type_mult(msg, emult)
    else:
        print(f"{msg} ({edmg} damage)")
    if player_mon.is_fainted():
        print(f"  {player_mon.species} fainted!")
        return "fainted"
    return None


def player_turn(player, player_mon, enemy, move_name):
    dmg, mult = calc_damage(player_mon, enemy, move_name)
    enemy.take_damage(dmg)
    msg = f"  {player_mon.species} used {move_name}!"
    if mult != 1.0:
        print_type_mult(msg, mult)
    else:
        print(f"{msg} ({dmg} damage)")
    if enemy.is_fainted():
        return "enemy_fainted"
    return None


def handle_faint_switch(player):
    if player.all_fainted():
        return None
    print("  Send out another bootmon!")
    idx = choose_switch(player)
    return player.team[idx]


def use_item(player, item_name, bootmon):
    if item_name == "Ramen":
        heal = 40
        actual = min(bootmon.max_hp - bootmon.hp, heal)
        bootmon.hp += actual
        player.inventory["Ramen"] = player.inventory.get("Ramen", 0) - 1
        print(f"  {bootmon.species} ate Ramen. +{actual} HP. Tastes like cardboard.")
    elif item_name == "Energy Drunk":
        bootmon.atk += 5
        player.inventory["Energy Drunk"] = player.inventory.get("Energy Drunk", 0) - 1
        print(f"  {bootmon.species} chugged Energy Drunk! +5 ATK!")
    else:
        print("  Can't use that here.")


# --- Wild Battle ---

def wild_battle(player, wild):
    player_mon = player.first_alive()
    print(f"\nWild {wild.species} appeared! Lv.{wild.level}")
    print(f"\"{BOOTMONS_DATA[wild.species]['desc']}\"")

    while True:
        if player_mon.is_fainted():
            player_mon = handle_faint_switch(player)
            if player_mon is None:
                return False
            continue

        print(f"\n{player_mon}")
        print(f"{wild}")

        action = battle_menu()

        if action == 1:
            move = choose_move(player_mon)
            move_data = MOVES[move]
            if move_data["power"] == 0:
                print(f"  {player_mon.species} used {move}! ...Nothing happened.")
            elif player_mon.spd >= wild.spd:
                result = player_turn(player, player_mon, wild, move)
                if result == "enemy_fainted":
                    break
                if enemy_turn(wild, player_mon) == "fainted":
                    player_mon = handle_faint_switch(player)
                    if player_mon is None:
                        return False
                    continue
            else:
                if enemy_turn(wild, player_mon) == "fainted":
                    player_mon = handle_faint_switch(player)
                    if player_mon is None:
                        return False
                    continue
                result = player_turn(player, player_mon, wild, move)
                if result == "enemy_fainted":
                    break

        elif action == 2:
            usable = [k for k, v in player.inventory.items() if v > 0 and k != "Boot Ball"]
            if not usable:
                print("Nothing useful in the bag.")
                continue
            print("\nBag:")
            for i, item in enumerate(usable, 1):
                print(f"  [{i}] {item} x{player.inventory[item]}: {ITEMS[item]['desc']}")
            print(f"  [{len(usable) + 1}] Cancel")
            try:
                c = int(input("> "))
                if 1 <= c <= len(usable):
                    item = usable[c - 1]
                    use_item(player, item, player_mon)
                    if enemy_turn(wild, player_mon) == "fainted":
                        player_mon = handle_faint_switch(player)
                        if player_mon is None:
                            return False
                        continue
            except ValueError:
                pass

        elif action == 3:
            if player.inventory.get("Boot Ball", 0) <= 0:
                print("No Boot Balls left!")
                continue
            if attempt_catch(player, wild):
                return True

        elif action == 4:
            idx = choose_switch(player)
            if idx is not None and player.team[idx] != player_mon and not player.team[idx].is_fainted():
                player_mon = player.team[idx]
                print(f"  Go, {player_mon.species}!")
                if enemy_turn(wild, player_mon) == "fainted":
                    player_mon = handle_faint_switch(player)
                    if player_mon is None:
                        return False
                    continue

        elif action == 5:
            if random.random() < 0.5:
                print("  You fled like a coward! Safely!")
                return True
            else:
                print("  Couldn't escape!")
                if enemy_turn(wild, player_mon) == "fainted":
                    player_mon = handle_faint_switch(player)
                    if player_mon is None:
                        return False
                    continue

    print(f"\n  Wild {wild.species} was defeated!")
    xp_gain = random.randint(10, 25) + wild.level * 5
    for b in player.team:
        if not b.is_fainted():
            if b.gain_xp(xp_gain):
                print(f"  {b}")
    return True


def attempt_catch(player, wild):
    if player.inventory["Boot Ball"] <= 0:
        return False
    player.inventory["Boot Ball"] -= 1
    print(f"  You threw a Boot Ball!")

    hp_ratio = wild.hp / wild.max_hp
    catch_rate = int(50 * (1 - hp_ratio * 0.7))
    print(f"  ... *wiggle* ...")

    if random.randint(1, 100) <= catch_rate:
        print(f"  ... *click*")
        print(f"\n  Caught {wild.species}! Lv.{wild.level}")
        if not player.add_bootmon(wild):
            print(f"  Team is full! {wild.species} was sent to the cloud... it's gone.")
        return True
    else:
        print(f"  ... *pop*")
        print(f"  {wild.species} broke free!")
        player_mon = player.first_alive()
        if player_mon:
            if enemy_turn(wild, player_mon) == "fainted":
                handle_faint_switch(player)
        return False


# --- Gym Battle ---

def gym_battle(player, gym_data):
    print(f"\n{'=' * 45}")
    print(f"GYM LEADER {gym_data['name'].upper()} wants to battle!")
    print(f"\"{gym_data['quote']}\"")
    print(f"{'=' * 45}")

    enemy_team = []
    for e in gym_data["team"]:
        b = Bootmon(e["species"], e["level"], e["moves"])
        enemy_team.append(b)

    enemy_idx = 0
    enemy = enemy_team[enemy_idx]
    print(f"\n{gym_data['name']} sent out {enemy.species}!")

    player_mon = player.first_alive()

    while enemy_idx < len(enemy_team):
        enemy = enemy_team[enemy_idx]

        if player_mon is None or player_mon.is_fainted():
            player_mon = handle_faint_switch(player)
            if player_mon is None:
                break

        print(f"\n{player_mon}")
        print(f"{enemy}")

        action = battle_menu()

        if action == 1:
            move = choose_move(player_mon)
            move_data = MOVES[move]
            if move_data["power"] == 0:
                print(f"  {player_mon.species} used {move}! ...Nothing happened.")
            elif player_mon.spd >= enemy.spd:
                result = player_turn(player, player_mon, enemy, move)
                if result == "enemy_fainted":
                    print(f"\n{gym_data['name']}'s {enemy.species} fainted!")
                    xp_gain = random.randint(15, 30) + enemy.level * 5
                    for b in player.team:
                        if not b.is_fainted() and b.gain_xp(xp_gain):
                            print(f"  {b}")
                    enemy_idx += 1
                    if enemy_idx < len(enemy_team):
                        print(f"\n{gym_data['name']} sent out {enemy_team[enemy_idx].species}!")
                    continue
                if enemy_turn(enemy, player_mon) == "fainted":
                    player_mon = handle_faint_switch(player)
                    if player_mon is None:
                        break
                    continue
            else:
                if enemy_turn(enemy, player_mon) == "fainted":
                    player_mon = handle_faint_switch(player)
                    if player_mon is None:
                        break
                    continue
                result = player_turn(player, player_mon, enemy, move)
                if result == "enemy_fainted":
                    print(f"\n{gym_data['name']}'s {enemy.species} fainted!")
                    xp_gain = random.randint(15, 30) + enemy.level * 5
                    for b in player.team:
                        if not b.is_fainted() and b.gain_xp(xp_gain):
                            print(f"  {b}")
                    enemy_idx += 1
                    if enemy_idx < len(enemy_team):
                        print(f"\n{gym_data['name']} sent out {enemy_team[enemy_idx].species}!")
                    continue

        elif action == 2:
            usable = [k for k, v in player.inventory.items() if v > 0 and k != "Boot Ball"]
            if not usable:
                print("Nothing useful in the bag.")
                continue
            print("\nBag:")
            for i, item in enumerate(usable, 1):
                print(f"  [{i}] {item} x{player.inventory[item]}: {ITEMS[item]['desc']}")
            print(f"  [{len(usable) + 1}] Cancel")
            try:
                c = int(input("> "))
                if 1 <= c <= len(usable):
                    item = usable[c - 1]
                    use_item(player, item, player_mon)
                    if enemy_turn(enemy, player_mon) == "fainted":
                        player_mon = handle_faint_switch(player)
                        if player_mon is None:
                            break
                        continue
            except ValueError:
                pass

        elif action == 3:
            print("  You can't catch a trainer's bootmon! That's kidnapping!")

        elif action == 4:
            idx = choose_switch(player)
            if idx is not None and player.team[idx] != player_mon and not player.team[idx].is_fainted():
                player_mon = player.team[idx]
                print(f"  Go, {player_mon.species}!")
                if enemy_turn(enemy, player_mon) == "fainted":
                    player_mon = handle_faint_switch(player)
                    if player_mon is None:
                        break
                    continue

        elif action == 5:
            print("  You can't flee from a gym battle! Man up!")

    if enemy_idx >= len(enemy_team):
        print(f"\n{gym_data['name']}: \"{gym_data['defeat_quote']}\"")
        print(f"You defeated {gym_data['name']} and earned the {gym_data['badge']}!")
        if gym_data["badge"] not in player.badges:
            player.badges.append(gym_data["badge"])
            player.money += 500
            print(f"Also scored 500 Boot Bucks!")
        return True
    else:
        print("\n  You blacked out!")
        return False


# ============================================================
# GAMEPLAY
# ============================================================

def explore(player):
    route = ROUTES[player.current_route]
    print(f"\n--- {route['name']} ---")
    if random.random() < 0.65:
        species = random.choice(route["encounters"])
        level = random.randint(route["min_level"], route["max_level"])
        wild = Bootmon(species, level)
        wild_battle(player, wild)
    else:
        print("  Just some slightly moving grass. Nothing here.")
    save_game(player)


def visit_center(player):
    print("\n--- Bootmon Center ---")
    print("\"Hi! Welcome! We'll fix your bootleg monsters real quick!\"")
    print("  — Nurse Ann-Oying")
    player.heal_all()
    print("  Your team is fully healed!")
    save_game(player)


def visit_shop(player):
    print("\n--- Boot Mart ---")
    print("\"Welcome to Boot Mart! Where our prices are... numbers!\"")
    items_for_sale = ["Boot Ball", "Ramen", "Energy Drunk"]
    while True:
        print(f"\n  Boot Bucks: ${player.money}")
        for i, item in enumerate(items_for_sale, 1):
            info = ITEMS[item]
            print(f"  [{i}] {item} — ${info['price']} | {info['desc']}")
        print(f"  [{len(items_for_sale) + 1}] Leave")
        try:
            c = int(input("> "))
            if c == len(items_for_sale) + 1:
                break
            if 1 <= c <= len(items_for_sale):
                item = items_for_sale[c - 1]
                if player.money >= ITEMS[item]["price"]:
                    player.money -= ITEMS[item]["price"]
                    player.inventory[item] = player.inventory.get(item, 0) + 1
                    print(f"  Bought {item}!")
                else:
                    print("  Not enough Boot Bucks! Get a job!")
        except ValueError:
            pass
    save_game(player)


def view_team(player):
    print("\n--- Your Bootmons ---")
    if not player.team:
        print("  You have nothing. Go catch something.")
        return
    for i, b in enumerate(player.team, 1):
        types = "/".join(b.types)
        fnt = " [FAINTED]" if b.is_fainted() else ""
        print(f"  [{i}] Lv.{b.level} {b.species}{fnt}")
        print(f"       HP:{b.hp}/{b.max_hp}  ATK:{b.atk} DEF:{b.defense} SPD:{b.spd}")
        print(f"       Type: {types}  XP:{b.xp}/{b.level * 20}")
        print(f"       Moves: {', '.join(b.moves)}")


def view_inventory(player):
    print("\n--- Bag ---")
    print(f"  Boot Bucks: ${player.money}")
    for item, count in sorted(player.inventory.items()):
        if count > 0:
            print(f"  {item} x{count}")
    if player.badges:
        print(f"\n  Badges ({len(player.badges)}):")
        for b in player.badges:
            print(f"    {b}")
    else:
        print("\n  Badges: None. Embarrassing.")


def show_map(player):
    print("\n--- MAP ---")
    for i, route in enumerate(ROUTES):
        here = " <-- YOU" if i == player.current_route else ""
        print(f"  {i + 1}. {route['name']} (Lv{route['min_level']}-{route['max_level']}){here}")
    print(f"  C. Bootmon Center")
    print(f"  S. Boot Mart")
    print(f"  G. Gym — Block (Rock BM)")


def select_activity(player):
    show_map(player)
    print("\nGo where?")
    print(f"  [1-{len(ROUTES)}] Explore route")
    print("  [C] Bootmon Center")
    print("  [S] Boot Mart")
    print("  [G] Challenge Gym Leader Block")
    c = input("> ").strip().upper()

    if c == "C":
        visit_center(player)
    elif c == "S":
        visit_shop(player)
    elif c == "G":
        if "Pebble of Participation" in player.badges:
            print("  You already crushed Block. He's still crying about it.")
            return
        won = gym_battle(player, GYM_LEADER_BLOCK)
        if won:
            print("  You're a real bootleg champion!")
        else:
            print("  You blacked out! Dragged to the Bootmon Center...")
            player.heal_all()
        save_game(player)
    else:
        try:
            idx = int(c) - 1
            if 0 <= idx < len(ROUTES):
                player.current_route = idx
                explore(player)
        except ValueError:
            pass


# ============================================================
# SAVE / LOAD
# ============================================================

SAVE_FILE = "save.json"


def save_game(player):
    try:
        data = {
            "name": player.name,
            "money": player.money,
            "badges": player.badges,
            "current_route": player.current_route,
            "inventory": {k: v for k, v in player.inventory.items() if v > 0},
            "team": [
                {
                    "species": b.species,
                    "level": b.level,
                    "xp": b.xp,
                    "hp": b.hp,
                    "max_hp": b.max_hp,
                    "atk": b.atk,
                    "defense": b.defense,
                    "spd": b.spd,
                    "moves": b.moves,
                    "evolution": b.evolution,
                    "types": b.types,
                }
                for b in player.team
            ],
        }
        with open(SAVE_FILE, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"  Save failed: {e}")


def load_game():
    if not os.path.exists(SAVE_FILE):
        return None
    try:
        with open(SAVE_FILE) as f:
            data = json.load(f)
        player = Trainer(data["name"])
        player.money = data.get("money", 500)
        player.badges = data.get("badges", [])
        player.current_route = data.get("current_route", 0)
        player.inventory = data.get("inventory", {"Boot Ball": 5, "Ramen": 3, "Energy Drunk": 1})
        for bd in data.get("team", []):
            b = Bootmon(bd["species"], bd["level"], bd.get("moves", ["Tackle"]))
            b.xp = bd.get("xp", 0)
            b.hp = bd.get("hp", b.max_hp)
            b.max_hp = bd.get("max_hp", b.max_hp)
            b.atk = bd.get("atk", b.atk)
            b.defense = bd.get("defense", b.defense)
            b.spd = bd.get("spd", b.spd)
            b.evolution = bd.get("evolution", BOOTMONS_DATA[bd["species"]].get("evolution"))
            player.team.append(b)
        return player
    except Exception as e:
        print(f"  Save corrupted: {e}. Starting fresh.")
        return None


def new_game():
    print("\nPROF. YOLK: \"Hey! You! Finally awake! Welcome to the world of BOOTMONS!\"")
    print("PROF. YOLK: \"It's like those other monsters but we didn't get the license.\"")
    name = input("  Your name: ").strip() or "Hero"

    player = Trainer(name)

    print("\nPROF. YOLK: \"Pick a starter! They're all kinda lame!\"")
    starters = [
        ("Pika-Sue", "Electric — A yellow rat. Shocking."),
        ("Squirt-L", "Water — A damp turtle. Moist."),
        ("Bulba-Sore", "Grass — A dinosaur with a pimple."),
    ]
    for i, (s, d) in enumerate(starters, 1):
        print(f"  [{i}] {s} — {d}")

    while True:
        try:
            c = int(input("> "))
            if 1 <= c <= 3:
                break
        except ValueError:
            pass
        print("  Pick 1, 2, or 3!")

    starter = starters[c - 1][0]
    b = Bootmon(starter, 5)
    player.add_bootmon(b)
    print(f"\nPROF. YOLK: \"Fine. Here's {starter}. Don't lose it.\"")
    print(f"  {BOOTMONS_DATA[starter]['desc']}")
    print("PROF. YOLK: \"Now go catch 'em all or whatever. I'm napping.\"")
    return player


# ============================================================
# MAIN
# ============================================================

def main():
    print("=" * 45)
    print("  BOOTLEG BRAWLERS")
    print("  Gotta Catch 'Em All (Sort Of)")
    print("=" * 45)

    loaded = load_game()
    if loaded:
        print(f"\nWelcome back, {loaded.name}!")
        print(f"  Team: {len(loaded.team)} | Badges: {len(loaded.badges)} | Cash: ${loaded.money}")
        choice = input("  [C]ontinue or [N]ew game? ").strip().upper()
        if choice == "N":
            player = new_game()
        else:
            player = loaded
    else:
        player = new_game()

    save_game(player)

    while True:
        print(f"\n{'=' * 45}")
        print(f"  {player.name} | {len(player.team)}/6 Bootmons | ${player.money}")
        print(f"{'=' * 45}")
        print("  [1] Explore   [2] Team   [3] Bag")
        print("  [4] Map       [5] Save   [Q] Quit")
        c = input("> ").strip().upper()

        if c == "1":
            select_activity(player)
        elif c == "2":
            view_team(player)
        elif c == "3":
            view_inventory(player)
        elif c == "4":
            show_map(player)
        elif c == "5":
            save_game(player)
            print("  Saved!")
        elif c == "Q":
            save_game(player)
            print("\nThanks for playing Bootleg Brawlers!")
            print("\"Real Pokemon is better. This is just what we had.\"")
            print("  — Prof. Yolk")
            break
        else:
            print("  That's not a thing.")


if __name__ == "__main__":
    main()
