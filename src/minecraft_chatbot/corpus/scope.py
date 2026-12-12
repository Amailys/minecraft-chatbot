MOBS = ["Zombie", "Skeleton", "Creeper", "Spider", "Enderman", "Witch", "Blaze",
        "Ghast", "Piglin", "Villager", "Iron Golem", "Ender Dragon", "Wither",
        "Cow", "Pig"]

TOOL_MATERIALS = ["Wooden", "Stone", "Iron", "Golden", "Diamond", "Netherite"]
TOOL_TYPES = ["Sword", "Pickaxe", "Axe", "Shovel", "Hoe"]
OTHER_GEAR = ["Bow", "Crossbow", "Trident", "Shield", "Fishing Rod", "Shears",
              "Flint and Steel", "Elytra", "Turtle Shell"]

ARMOR_MATERIALS = ["Iron", "Golden", "Diamond", "Netherite", "Chainmail"]
ARMOR_TYPES = ["Helmet", "Chestplate", "Leggings", "Boots"]
LEATHER_ARMOR = ["Leather Cap", "Leather Tunic", "Leather Pants", "Leather Boots"]

MATERIALS = ["Diamond", "Iron Ingot", "Gold Ingot", "Netherite Ingot", "Copper Ingot",
             "Coal", "Charcoal", "Redstone Dust", "Lapis Lazuli", "Emerald", "Stick",
             "String", "Obsidian", "Cobblestone", "Stone", "Planks", "Log",
             "Iron Ore", "Diamond Ore", "Gold Ore", "Coal Ore", "Redstone Ore",
             "Ancient Debris", "Netherrack", "Sand", "Gravel", "Glass", "Dirt"]

UTILITY = ["Crafting Table", "Furnace", "Blast Furnace", "Smoker", "Brewing Stand",
           "Enchanting Table", "Anvil", "Chest", "Bed", "Nether Portal", "End portal",
           "Torch", "Ladder", "Hopper", "Piston", "Smithing Table", "Grindstone"]

def build_scope():
    tools = [f"{m} {t}" for m in TOOL_MATERIALS for t in TOOL_TYPES]
    armor = [f"{m} {t}" for m in ARMOR_MATERIALS for t in ARMOR_TYPES]
    all_titles = MOBS + tools + OTHER_GEAR + armor + LEATHER_ARMOR + MATERIALS + UTILITY
    return list(dict.fromkeys(all_titles)) 