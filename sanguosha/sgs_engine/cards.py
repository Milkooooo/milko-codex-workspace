"""牌堆定义：标准版 104 张 + EX 4 张 + 军争篇 52 张，共 160 张。每张牌有唯一编号。"""

SUITS = ("♠", "♥", "♣", "♦")
RANK_TEXT = {1: "A", 11: "J", 12: "Q", 13: "K"}

SHA = ("杀", "火杀", "雷杀")
BASIC = SHA + ("闪", "桃", "酒")
DELAYED = ("乐不思蜀", "兵粮寸断", "闪电")
INSTANT = (
    "过河拆桥", "顺手牵羊", "决斗", "借刀杀人", "无中生有", "无懈可击",
    "南蛮入侵", "万箭齐发", "五谷丰登", "桃园结义", "火攻", "铁索连环",
)
TRICKS = INSTANT + DELAYED
WEAPONS = {
    "诸葛连弩": 1, "雌雄双股剑": 2, "青釭剑": 2, "寒冰剑": 2, "古锭刀": 2,
    "青龙偃月刀": 3, "丈八蛇矛": 3, "贯石斧": 3, "方天画戟": 4, "朱雀羽扇": 4, "麒麟弓": 5,
}
ARMORS = ("八卦阵", "仁王盾", "藤甲", "白银狮子")
PLUS_HORSES = ("绝影", "的卢", "爪黄飞电", "骅骝")
MINUS_HORSES = ("赤兔", "大宛", "紫骍")


def slot_of(name):
    """装备栏位；不是装备返回 None。"""
    if name in WEAPONS:
        return "weapon"
    if name in ARMORS:
        return "armor"
    if name in PLUS_HORSES:
        return "plus"
    if name in MINUS_HORSES:
        return "minus"
    return None


SLOT_TEXT = {"weapon": "武器", "armor": "防具", "plus": "+1马", "minus": "-1马"}


class Card:
    __slots__ = ("id", "suit", "rank", "name")

    def __init__(self, cid, suit, rank, name):
        self.id, self.suit, self.rank, self.name = cid, suit, rank, name

    @property
    def color(self):
        return "red" if self.suit in "♥♦" else "black"

    @property
    def kind(self):
        if self.name in BASIC:
            return "基本"
        if self.name in TRICKS:
            return "锦囊"
        return "装备"

    @property
    def face(self):
        return self.suit + RANK_TEXT.get(self.rank, str(self.rank))

    @property
    def text(self):
        return "%s %s" % (self.face, self.name)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "suit": self.suit,
                "rank": RANK_TEXT.get(self.rank, str(self.rank)), "kind": self.kind, "text": self.text}

    def __repr__(self):
        return "<%d %s>" % (self.id, self.text)


# 每个花色一行，A 到 K，同点数的多张牌用 / 分开。
_STANDARD = {
    "♠": "闪电/决斗 八卦阵/雌雄双股剑/寒冰剑 过河拆桥/顺手牵羊 过河拆桥/顺手牵羊 青龙偃月刀/绝影 乐不思蜀/青釭剑 "
         "杀/南蛮入侵 杀/杀 杀/杀 杀/杀 顺手牵羊/无懈可击 过河拆桥/丈八蛇矛 南蛮入侵/大宛",
    "♥": "桃园结义/万箭齐发 闪/闪 桃/五谷丰登 桃/五谷丰登 麒麟弓/赤兔 桃/乐不思蜀 "
         "桃/无中生有 桃/无中生有 桃/无中生有 杀/杀 杀/无中生有 桃/过河拆桥/闪电 闪/爪黄飞电",
    "♣": "决斗/诸葛连弩 杀/八卦阵/仁王盾 杀/过河拆桥 杀/过河拆桥 杀/的卢 杀/乐不思蜀 "
         "杀/南蛮入侵 杀/杀 杀/杀 杀/杀 杀/杀 借刀杀人/无懈可击 借刀杀人/无懈可击",
    "♦": "决斗/诸葛连弩 闪/闪 闪/顺手牵羊 闪/顺手牵羊 闪/贯石斧 杀/闪 "
         "杀/闪 杀/闪 杀/闪 杀/闪 闪/闪 桃/方天画戟/无懈可击 杀/紫骍",
}
_JUNZHENG = {
    "♠": "古锭刀 藤甲 酒 雷杀 雷杀 雷杀 雷杀 雷杀 酒 兵粮寸断 铁索连环 铁索连环 无懈可击",
    "♥": "无懈可击 火攻 火攻 火杀 桃 桃 火杀 闪 闪 火杀 闪 闪 无懈可击",
    "♣": "白银狮子 藤甲 酒 兵粮寸断 雷杀 雷杀 雷杀 雷杀 酒 铁索连环 铁索连环 铁索连环 铁索连环",
    "♦": "朱雀羽扇 桃 桃 火杀 火杀 闪 闪 闪 酒 闪 闪 火攻 骅骝",
}


def build_deck(junzheng=True, counts=None):
    """返回按编号排列的牌表。编号固定不变：标准版 1-108，军争篇 109-160。

    counts 可以改某种牌的张数，例如 {"闪电": 0, "桃": 14}。多出来的牌按原有花色点数循环复制。
    """
    cards = []
    for table in ((_STANDARD, _JUNZHENG) if junzheng else (_STANDARD,)):
        for suit in SUITS:
            for i, names in enumerate(table[suit].split()):
                for name in names.split("/"):
                    cards.append(Card(len(cards) + 1, suit, i + 1, name))
    for name, n in sorted((counts or {}).items()):
        have = [c for c in cards if c.name == name]
        gone = set(c.id for c in have[n:])
        last = max(c.id for c in cards)
        cards = [c for c in cards if c.id not in gone]
        cards += [Card(last + i + 1, have[i % len(have)].suit, have[i % len(have)].rank, name) for i in range(n - len(have))]
    return cards


CARD_TEXT = {
    "杀": "出牌阶段限一次，对攻击范围内一名其他角色使用，目标不出【闪】则受到1点伤害。",
    "火杀": "同【杀】，造成火焰伤害。",
    "雷杀": "同【杀】，造成雷电伤害。",
    "闪": "抵消一张【杀】，或响应【万箭齐发】。",
    "桃": "出牌阶段对自己使用，回复1点体力；或在角色濒死时对其使用，回复1点体力。",
    "酒": "出牌阶段限一次，本回合下一张【杀】伤害+1；或自己濒死时使用，回复1点体力。",
    "过河拆桥": "弃置一名其他角色区域里的一张牌。",
    "顺手牵羊": "获得距离1的一名其他角色区域里的一张牌。",
    "决斗": "与一名其他角色轮流打出【杀】，由目标先出，先不出的一方受到对方造成的1点伤害。",
    "借刀杀人": "令一名装备武器的其他角色对其攻击范围内你指定的角色使用【杀】，否则你获得其武器。",
    "无中生有": "摸两张牌。",
    "无懈可击": "抵消一张锦囊牌对一名角色的效果，也能抵消另一张【无懈可击】。",
    "南蛮入侵": "所有其他角色依次打出【杀】，否则受到1点伤害。",
    "万箭齐发": "所有其他角色依次打出【闪】，否则受到1点伤害。",
    "五谷丰登": "亮出等同存活人数的牌，从使用者起每人依次选一张。",
    "桃园结义": "所有角色各回复1点体力。",
    "火攻": "目标展示一张手牌，你可弃置一张同花色手牌，对其造成1点火焰伤害。",
    "铁索连环": "横置或重置一至两名角色；也可重铸（弃置此牌，摸一张）。",
    "乐不思蜀": "目标判定阶段判定，不为♥则跳过出牌阶段。",
    "兵粮寸断": "对距离1的角色使用，其判定阶段判定，不为♣则跳过摸牌阶段。",
    "闪电": "放在自己判定区，判定为♠2至♠9则受到3点雷电伤害，否则移到下家。",
    "诸葛连弩": "范围1。出牌阶段可使用任意张【杀】。",
    "雌雄双股剑": "范围2。【杀】指定异性目标后，可令其选择弃一张手牌或让你摸一张牌。",
    "青釭剑": "范围2。【杀】无视目标防具。",
    "寒冰剑": "范围2。【杀】将造成伤害时，可防止此伤害，改为依次弃置目标两张牌。",
    "古锭刀": "范围2。【杀】对没有手牌的目标伤害+1。",
    "青龙偃月刀": "范围3。【杀】被【闪】抵消后，可对同一目标再使用一张【杀】。",
    "丈八蛇矛": "范围3。可将两张手牌当【杀】使用或打出。",
    "贯石斧": "范围3。【杀】被【闪】抵消后，可弃两张牌使其依然造成伤害。",
    "方天画戟": "范围4。使用的【杀】是最后一张手牌时，最多可指定三个目标。",
    "朱雀羽扇": "范围4。使用普通【杀】时可改为火【杀】。",
    "麒麟弓": "范围5。【杀】造成伤害时，可弃置目标一匹坐骑。",
    "八卦阵": "需要【闪】时可判定，红色则视为出了一张【闪】。",
    "仁王盾": "黑色【杀】对你无效。",
    "藤甲": "普通【杀】、【南蛮入侵】、【万箭齐发】对你无效；受到火焰伤害+1。",
    "白银狮子": "受到多于1点的伤害时减至1点；失去此装备时回复1点体力。",
}
for _n in PLUS_HORSES:
    CARD_TEXT[_n] = "+1马：其他角色与你的距离+1。"
for _n in MINUS_HORSES:
    CARD_TEXT[_n] = "-1马：你与其他角色的距离-1。"
