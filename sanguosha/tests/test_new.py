"""界限突破、一将成名、移动版新将、谋攻篇的逐个技能单测，外加斗地主。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_rules import Table  # noqa: E402
from sgs_engine.base import GameOver, Use  # noqa: E402


def ok(*targets, **kw):
    return dict({"choice": "ok", "targets": list(targets)} if targets else {"choice": "ok"},
                **{k: [x.id if hasattr(x, "id") else x for x in v] for k, v in kw.items()})


def names(p):
    return sorted(c.name for c in p.hand)


class TestWei(unittest.TestCase):
    def test_caocao(self):
        t = Table(["张飞", "界曹操", "刘备"])
        s, (x,) = t.give(1, "杀"), t.stack("桃")
        t.play(1, s, (2, "yes"), targets=[2])
        self.assertEqual({s, x}, set(t.p[1].hand))              # 拿到伤害牌，再摸一张
        t.run(t.g.lose_hp(t.p[1], 1, "测试"))
        self.assertEqual(len(t.p[1].hand), 2)                   # 失去体力不算伤害

    def test_simayi(self):
        t = Table(["张飞", "界司马懿", "刘备"])
        for _ in range(3):
            t.give(1, "闪")
        t.run(t.g.damage(t.p[0], t.p[1], 2), "hand", "hand")
        self.assertEqual((len(t.p[0].hand), len(t.p[1].hand)), (1, 2))      # 每点一张
        shield, (j,) = t.equip(2, "八卦阵"), t.stack(("闪", "♥"))
        c = t.run(t.g.do_judge(t.p[0], "乐不思蜀"), (2, ok(cards=[shield])))
        self.assertIs(c, shield)                                # 装备也能改判
        self.assertEqual(t.g.loc[j.id][0], "discard")

    def test_xiahoudun(self):
        t = Table(["张飞", "界夏侯惇", "刘备", "关羽"])
        t.give(1, "桃")
        t.stack(("杀", "♠"))
        t.give(1, "闪")
        t.run(t.g.damage(t.p[0], t.p[1], 1), "yes")
        self.assertEqual(len(t.p[0].hand), 1)                   # 黑色弃来源一张
        t.stack(("闪", "♥"))
        t.run(t.g.damage(t.p[0], t.p[1], 1), "yes")
        self.assertEqual(t.p[0].hp, t.p[0].max_hp - 1)          # 红色还一点伤害
        a, b, c = t.give(2, "杀"), t.give(2, "闪"), t.give(2, "桃")
        t.run(t.g.draw(t.p[1], 1), ok(cards=[a, b]))            # 回合外得到牌，清俭扣下两张
        self.assertEqual([len(t.p[1].pile["清俭"]), t.g.loc[a.id]], [2, ("pile", 2)])
        n = len(t.p[1].hand)
        t.run(t.g.s_over(t.p[0]), ok(3, cards=[a]), ok(4, cards=[b]))
        self.assertEqual((t.g.loc[a.id], t.g.loc[b.id], len(t.p[1].hand)), (("hand", 3), ("hand", 4), n + 1))
        self.assertIn(c, t.p[1].hand)

    def test_zhangliao(self):
        t = Table(["界张辽", "刘备", "关羽", "张飞"])
        a, b = t.give(2, "桃"), t.give(3, "闪")
        t.run(t.g.ph_draw(t.p[0], set()), ok(2, 3))
        self.assertEqual({a, b}, set(t.p[0].hand))
        t.give(2, "桃")
        t.run(t.g.ph_draw(t.p[0], set()), ok(2))
        self.assertEqual(len(t.p[0].hand), 4)                   # 少摸一张，拿一张，再摸一张

    def test_xuchu(self):
        t = Table(["界许褚", "刘备", "关羽"])
        w, k, d = t.stack("无中生有", "杀", "决斗")
        t.run(t.g.ph_draw(t.p[0], set()), "yes")
        self.assertEqual({k, d}, set(t.p[0].hand))
        self.assertEqual(t.g.loc[w.id][0], "discard")
        t.play(1, k, targets=[2])
        self.assertEqual(t.p[1].hp, 2)                          # 伤害+1
        t.g.s_begin(t.p[0])
        t.run(t.g.use_sha(t.p[0], Use("杀", [], None, t.p[0]), [t.p[2]]))
        self.assertEqual(t.p[2].hp, 3)                          # 下回合开始就没了

    def test_guojia(self):
        t = Table(["张飞", "界郭嘉", "刘备"])
        a, b = t.stack("桃", "闪")
        t.run(t.g.damage(t.p[0], t.p[1], 1), "yes", ok(3, cards=[a]), ok(1, cards=[b]))
        self.assertEqual((t.g.loc[a.id], t.g.loc[b.id]), (("hand", 3), ("hand", 1)))

    def test_zhenji(self):
        t = Table(["界甄姬", "刘备", "关羽"])
        a, b, c = t.stack(("杀", "♠"), ("杀", "♣"), ("闪", "♥"))
        t.run(t.g.ph_prepare(t.p[0], set()), "yes", "yes", "yes")
        self.assertEqual({a, b}, set(t.p[0].hand))
        for _ in range(3):
            t.give(1, "闪")
        t.run(t.g.ph_discard(t.p[0], set()))
        self.assertEqual(len(t.p[0].hand), 5)                   # 洛神牌不计上限：3 血留 3 闪 + 2 张洛神

    def test_lidian(self):
        t = Table(["界李典", "刘备", "关羽"])
        a, b, c, d = t.stack("杀", "闪", "桃", "无中生有")
        t.run(t.g.ph_draw(t.p[0], set()), {"choice": "ok", "cards": [d.id, c.id]})
        self.assertEqual({c, d}, set(t.p[0].hand))
        self.assertEqual({t.g.deck[0], t.g.deck[1]}, {a, b})    # 另两张在底
        t.run(t.g.damage(t.p[0], t.p[1], 1), "yes", ok(cards=[c]))
        self.assertEqual((len(t.p[0].hand), t.g.loc[c.id]), (3, ("hand", 2)))

        t = Table(["李典", "刘备", "关羽"])
        t.run(t.g.damage(t.p[1], t.p[0], 1), "yes")
        self.assertEqual((len(t.p[0].hand), len(t.p[1].hand)), (1, 1))      # 一将成名版是各摸一张


class TestShu(unittest.TestCase):
    def test_liubei(self):
        t = Table(["界刘备", "关羽", "张飞"])
        t.p[0].hp = 2
        a, b, c = t.give(1, "杀"), t.give(1, "闪"), t.give(1, "闪")
        t.play(1, "仁德·界", "用:桃", cards=[a, b], targets=[2])
        self.assertEqual((t.p[0].hp, len(t.p[1].hand)), (3, 2))
        with self.assertRaises(ValueError):
            t.play(1, "仁德·界", cards=[c], targets=[2])          # 每人每阶段一次
        t.play(1, "仁德·界", cards=[c], targets=[3])
        self.assertEqual(len(t.p[2].hand), 1)

    def test_guanyu(self):
        t = Table(["界关羽", "刘备", "曹操", "张飞", "赵云"])
        d, h = t.give(1, "闪", "♦"), t.give(1, "桃", "♥")
        t.play(1, "武圣·界", cards=[d], targets=[3])
        self.assertEqual(t.p[2].hp, 3)                          # ♦ 没有距离限制
        t.g.turn_player.t.clear()
        with self.assertRaises(ValueError):
            t.play(1, "武圣·界", cards=[h], targets=[3])          # ♥ 有
        black, dodge = t.give(2, "杀", "♠"), t.give(2, "闪")
        t.play(1, "义绝", ok(cards=[black]), cards=[h], targets=[2])
        s = t.give(1, "杀", "♥")
        t.play(1, s, targets=[2])                               # 不能出闪，不会问
        self.assertEqual(t.p[1].hp, t.p[1].max_hp - 2)
        self.assertIn(dodge, t.p[1].hand)

    def test_guanyu_red(self):
        t = Table(["界关羽", "刘备", "曹操"])
        t.p[1].hp = 2
        red = t.give(2, "桃")
        t.play(1, "义绝", "yes", "yes", cards=[t.give(1, "闪")], targets=[2])
        self.assertEqual((t.g.loc[red.id], t.p[1].hp), (("hand", 1), 3))

    def test_zhangfei(self):
        t = Table(["界张飞", "刘备", "曹操", "关羽", "赵云"])
        with self.assertRaises(ValueError):
            t.play(1, t.give(1, "杀", "♠"), targets=[3])
        dodge = t.give(2, "闪")
        s = [c for c in t.p[0].hand if c.name == "杀"][0]
        t.play(1, s, "card:%d" % dodge.id, targets=[2])          # 被闪，触发厉勇
        t.give(3, "闪")
        hp = t.p[0].hp
        t.play(1, t.give(1, "杀"), targets=[3])                  # 用过杀就没有距离；不能响应
        self.assertEqual((t.p[2].hp, t.p[0].hp), (2, hp - 1))     # 伤害+1，目标没死自己掉 1

    def test_zhugeliang(self):
        t = Table(["界诸葛亮", "刘备", "曹操", "关羽"])
        top = t.stack("杀", "闪", "桃", "酒", "决斗")
        t.run(t.g.ph_prepare(t.p[0], set()), {"choice": "ok", "cards": []})
        self.assertEqual({c.id for c in t.g.deck[:5]}, {c.id for c in top})
        t.run(t.g.ph_end(t.p[0], set()), {"choice": "ok", "cards": [t.g.deck[-1].id]})
        self.assertEqual(len(t.asked), 1)                       # 全放底才有第二次
        t.g.turn_player.t.clear()
        t.run(t.g.ph_end(t.p[0], set()))
        self.assertEqual(t.asked, [])

    def test_zhaoyun(self):
        t = Table(["刘备", "界赵云", "曹操"])
        t.p[1].hp = 1
        s, wine = t.give(1, "杀"), t.give(2, "酒")
        t.play(1, s, (2, {"choice": "龙胆·界:桃", "cards": [wine.id]}), targets=[2])
        self.assertEqual(t.p[1].hp, 1)                          # 酒当桃自救
        (x,) = t.stack("闪")
        t.g.turn_player.t.clear()
        t.play(1, t.give(1, "杀"), (2, {"choice": "龙胆·界", "cards": [t.give(2, "雷杀").id]}), (2, "yes"), (2, ok(3)), targets=[2])
        self.assertEqual(t.g.loc[x.id], ("hand", 3))            # 当闪用是基本牌，亮出基本牌，交给 3 号
        y, eq = t.stack("桃园结义")[0], t.equip(1, "诸葛连弩")
        t.play(1, t.give(1, "杀"), "card:%d" % t.give(2, "闪").id, "yes", ok(1), targets=[2])
        self.assertEqual((t.g.loc[y.id][0], t.g.loc[eq.id][0]), ("discard", "discard"))

    def test_machao(self):
        t = Table(["界马超", "界曹操", "刘备"])
        d, pay = t.give(2, "闪"), t.give(2, "桃", "♥")
        t.stack(("杀", "♥"))
        t.play(1, t.give(1, "杀", "♠"), (1, "yes"), (2, ok(cards=[pay])), (2, "card:%d" % d.id), targets=[2])
        self.assertEqual(t.p[1].hp, 4)
        t.g.turn_player.t.clear()
        t.p[1].t.clear()
        t.give(2, "闪", "♦")
        t.stack(("杀", "♠"))
        t.play(1, t.give(1, "杀", "♠"), (1, "yes"), targets=[2])
        self.assertEqual((t.p[1].hp, t.p[1].t.get("封技")), (3, True))
        self.assertEqual(len(t.p[1].hand), 1)                   # 奸雄被封，没拿到牌

    def test_huangyueying(self):
        t = Table(["界黄月英", "刘备", "曹操"])
        (a,) = t.stack("杀")
        t.p[0].auto = False
        t.play(1, t.give(1, "桃园结义"), "yes", "yes")
        self.assertEqual((t.g.loc[a.id][0], t.g.hand_limit(t.p[0])), ("discard", 4))
        arm = t.equip(1, "八卦阵")
        t.give(1, "闪")
        t.turn(2)
        t.play(2, t.give(2, "过河拆桥"), targets=[1])              # 只剩手牌可拆，不用选
        self.assertIn(arm, t.p[0].equip.values())
        self.assertEqual(len(t.p[0].hand), 0)

    def test_xushu(self):
        t = Table(["张飞", "界徐庶", "刘备"])
        t.p[1].hp = 3
        t.play(1, t.give(1, "杀"), targets=[3])
        s = t.give(2, "杀")
        t.run(t.g.ph_end(t.p[0], set()), (2, "card:%d" % s.id))
        self.assertEqual(t.p[0].hp, 3)                          # 诛害
        self.assertIn("荐言", t.p[1].skills)                     # 受伤状态下造成伤害，潜心觉醒
        self.assertEqual(t.p[1].max_hp, 3)
        t.turn(2)
        t.stack("杀", "决斗")
        t.play(2, "荐言", "锦囊", ok(3))
        self.assertEqual(names(t.p[2]), ["决斗"])

    def test_yiji(self):
        t = Table(["界伊籍", "刘备", "关羽"])
        c = t.g.deck[0]
        t.play(1, "机捷", ok(2), "yes")
        self.assertEqual((t.g.loc[c.id], len(t.p[1].hand)), (("hand", 2), 2))
        t.p[1].hp = 1
        (peach,) = t.stack("桃")
        t.run(t.g.damage(t.p[2], t.p[1], 1), (1, "yes"), (2, "card:%d" % peach.id))
        self.assertEqual(t.p[1].hp, 1)                          # 濒死摸到桃，救活自己


class TestWu(unittest.TestCase):
    def test_sunquan(self):
        t = Table(["界孙权", "刘备", "关羽"])
        a, b, w = t.give(1, "杀"), t.give(1, "闪"), t.equip(1, "诸葛连弩")
        t.play(1, "制衡·界", cards=[a, b, w])
        self.assertEqual(len(t.p[0].hand), 4)

    def test_ganning(self):
        t = Table(["张飞", "界甘宁", "刘备", "关羽"])
        t.play(1, t.give(1, "南蛮入侵"), (2, ok(2, 3)))
        self.assertEqual([p.hp for p in t.p[1:]], [4, 4, 3])
        t.play(1, t.give(1, "南蛮入侵"))
        self.assertEqual([p.hp for p in t.p[1:]], [3, 3, 2])     # 限定技，第二次不再问

    def test_lvmeng(self):
        t = Table(["界吕蒙", "刘备", "关羽"])
        t.p[0].hp = 2
        for _ in range(4):
            t.give(1, "闪")
        t.run(t.g.ph_prepare(t.p[0], set()), "heal")
        self.assertEqual((t.p[0].hp, t.p[0].max_hp), (3, 3))
        self.assertIn("攻心", t.p[0].skills)
        red = t.give(2, "桃", "♥")
        t.play(1, "攻心", {"choice": "顶", "cards": [red.id]}, targets=[2])
        self.assertIs(t.g.deck[-1], red)
        t.g.suits_gone = set("♠♥♣♦")
        t.run(t.g.s_over(t.p[0]), "yes")
        self.assertEqual(t.g.extra, [t.p[0]])

    def test_huanggai(self):
        t = Table(["界黄盖", "刘备", "关羽", "张飞", "赵云"])
        t.play(1, "苦肉·界", cards=[t.give(1, "闪")])
        self.assertEqual((t.p[0].hp, len(t.p[0].hand)), (4, 3))    # 5 人局主公 5 血
        t.give(3, "闪")
        t.play(1, t.give(1, "杀", "♥"), targets=[3])              # 红杀无距离、不能闪
        self.assertEqual(t.p[2].hp, 3)
        t.play(1, t.give(1, "杀", "♥"), targets=[2])              # 次数 +1
        self.assertEqual(t.p[1].hp, 3)
        with self.assertRaises(ValueError):
            t.play(1, t.give(1, "杀", "♦"), targets=[2])

    def test_zhouyu(self):
        t = Table(["界周瑜", "刘备", "关羽"])
        t.p[0].hp = 1
        self.assertEqual(t.g.hand_limit(t.p[0]), 3)
        t.run(t.g.ph_draw(t.p[0], set()))
        self.assertEqual(len(t.p[0].hand), 3)
        c, other = t.give(1, "闪", "♦"), t.give(2, "杀", "♠")
        t.give(2, "杀", "♦")
        t.play(1, "反间·界", (2, "drop"), cards=[c], targets=[2])
        self.assertEqual(set(t.p[1].hand), {other})
        t.p[0].t.clear()
        t.play(1, "反间·界", (2, "lose"), cards=[t.give(1, "闪", "♦")], targets=[2])
        self.assertEqual(t.p[1].hp, 3)

    def test_daqiao(self):
        t = Table(["界大乔", "刘备", "关羽"])
        t.play(1, "国色·界:乐", cards=[t.give(1, "闪", "♦")], targets=[2])
        self.assertEqual((t.p[1].judge[0][1], len(t.p[0].hand)), ("乐不思蜀", 1))
        t.p[0].t.clear()
        t.play(1, "国色·界:解", cards=[t.give(1, "闪", "♦")], targets=[2])
        self.assertEqual((t.p[1].judge, len(t.p[0].hand)), ([], 2))

    def test_luxun(self):
        t = Table(["刘备", "界陆逊", "关羽"])
        a, b = t.give(2, "桃"), t.give(2, "闪")
        t.play(1, t.give(1, "顺手牵羊"), (2, "yes"), (2, ok(2, 3)), targets=[2])
        self.assertEqual(len(t.p[1].pile["谦逊"]), 2)
        self.assertEqual((len(t.p[1].hand), len(t.p[2].hand), len(t.p[0].hand)), (0, 1, 1))     # 连营摸的那张被顺走
        t.run(t.g.s_over(t.p[0]))
        self.assertEqual(set(t.p[1].hand), {a, b})
        t.play(1, t.give(1, "南蛮入侵"))
        self.assertNotIn("谦逊·界", [q.context.get("skill") for q in t.asked])      # 多目标锦囊不触发谦逊

    def test_sunshangxiang(self):
        t = Table(["界孙尚香", "刘备", "貂蝉"])
        t.p[0].hp, t.p[1].hp = 3, 2
        with self.assertRaises(ValueError):
            t.play(1, "结姻·界:弃", cards=[t.give(1, "杀")], targets=[3])     # 只能选男性
        t.play(1, "结姻·界:弃", cards=[t.p[0].hand[0]], targets=[2])
        self.assertEqual((len(t.p[0].hand), t.p[1].hp), (1, 3))
        t.p[0].t.clear()
        t.p[0].hp = 1
        w = t.equip(1, "诸葛连弩")
        t.play(1, "结姻·界:装", cards=[w], targets=[2])
        self.assertIs(t.p[1].equip["weapon"], w)
        self.assertEqual((t.p[0].hp, len(t.p[1].hand), len(t.p[0].hand)), (2, 1, 3))      # 枭姬摸两张

    def test_zhuhuan(self):
        t = Table(["界朱桓", "刘备", "关羽"])
        t.run(t.g.turn(t.p[0]), "yes", "yes", ok(2, 3))         # 手牌并列最多、体力并列最多；没装备不能跳弃牌
        self.assertEqual((t.p[1].hp, t.p[2].hp), (3, 3))
        self.assertEqual([c.kind for c in t.p[0].hand], ["装备"])

    def test_guyong(self):
        t = Table(["界顾雍", "刘备", "关羽"])
        t.play(1, "慎行", cards=[t.give(1, "杀", "♠"), t.give(1, "杀", "♥")])
        self.assertEqual(len(t.p[0].hand), 2)
        t.g._place(t.p[0].hand[0], "discard")
        t.g._place(t.p[0].hand[0], "discard")
        t.play(1, "慎行", cards=[t.give(1, "杀", "♠"), t.give(1, "杀", "♠")])
        self.assertEqual(len(t.p[0].hand), 1)
        t.g._place(t.p[0].hand[0], "discard")
        t.give(1, "杀", "♠")
        t.give(1, "闪", "♥")
        t.run(t.g.ph_end(t.p[0], set()), ok(2, 3))              # 类别相同
        self.assertEqual((len(t.p[1].hand), len(t.p[2].hand)), (1, 1))

    def test_yufan(self):
        t = Table(["界虞翻", "刘备", "关羽"])
        a, b = t.give(1, "桃"), t.give(1, "闪")
        t.run(t.g.drop(t.p[0], [a, b]), {"choice": "ok", "cards": [b.id, a.id]})
        self.assertEqual(t.g.deck[-2:], [a, b])
        t.p[1].hp = 3
        (w,) = t.stack("诸葛连弩")
        t.run(t.g.ph_end(t.p[0], set()), ok(2))
        self.assertIs(t.p[1].equip["weapon"], w)
        self.assertEqual(t.p[1].hp, 4)
        t.play(1, "纵玄", ok(cards=[t.give(1, "酒")]))
        self.assertEqual((t.g.deck[-1].name, len(t.p[0].hand)), ("酒", 1))

    def test_chengpu(self):
        t = Table(["界程普", "刘备", "关羽"])
        t.p[1].chained = t.p[2].chained = True
        t.play(1, t.give(1, "杀", "♠"), "yes", targets=[2])
        self.assertEqual((t.p[1].hp, t.p[2].hp, t.p[0].hp), (2, 2, 2))     # 横置 +1，传导同样伤害，共造成 4 点，自己失去 2 点
        s = t.give(1, "杀")
        t.run(t.g.ph_end(t.p[0], set()), ok(cards=[s]))
        self.assertEqual(t.p[0].pile["醇"], [s])
        t.p[1].hp = 1
        t.run(t.g.damage(t.p[2], t.p[1], 1), (1, {"choice": "醇醪", "cards": [s.id]}))
        self.assertEqual((t.p[1].hp, t.p[0].pile), (1, {}))


class TestQun(unittest.TestCase):
    def test_huatuo(self):
        t = Table(["界华佗", "刘备", "关羽"])
        for p in t.p:
            p.hp = 1
        t.play(1, "青囊·界", cards=[t.give(1, "杀", "♥")], targets=[2])
        with self.assertRaises(ValueError):
            t.play(1, "青囊·界", cards=[t.give(1, "杀", "♠")], targets=[2])
        t.play(1, "青囊·界", cards=[t.p[0].hand[0]], targets=[3])
        with self.assertRaises(ValueError):
            t.play(1, "青囊·界", cards=[t.give(1, "杀", "♥")], targets=[1])     # 弃过黑色就停
        self.assertEqual([p.hp for p in t.p], [1, 2, 2])

    def test_lvbu(self):
        t = Table(["界吕布", "刘备", "关羽"])
        w = t.equip(2, "诸葛连弩")
        t.play(1, t.give(1, "杀"), (1, "card:%d" % w.id), targets=[2])
        self.assertEqual((t.g.loc[w.id], t.p[2].hp), (("hand", 1), 3))    # 是装备，视为对 3 号决斗
        t.p[0].t.clear()
        c = t.give(2, "闪")
        t.g._place(c, "discard")
        t.give(2, "桃")
        t.play(1, t.give(1, "杀"), (1, "hand"), targets=[2])
        self.assertEqual(len(t.p[1].hand), 1)                   # 不是装备，对方摸一张

    def test_diaochan(self):
        t = Table(["界貂蝉", "刘备", "关羽"])
        t.run(t.g.ph_end(t.p[0], set()))
        t.run(t.g.ph_end(t.p[0], set()))
        self.assertEqual(len(t.p[0].hand), 3)

    def test_gongsunzan(self):
        t = Table(["界公孙瓒", "刘备", "关羽", "张飞", "赵云"])
        self.assertEqual((t.g.distance(t.p[0], t.p[2]), t.g.distance(t.p[2], t.p[0])), (1, 2))
        h = t.equip(2, "赤兔")
        t.play(1, t.give(1, "杀"), "card:%d" % h.id, targets=[2])
        self.assertEqual(t.g.loc[h.id], ("hand", 1))
        t.p[0].hp = 2
        self.assertEqual(t.g.distance(t.p[1], t.p[0]), 2)

    def test_huaxiong(self):
        t = Table(["张飞", "界华雄", "刘备"])
        t.play(1, t.give(1, "杀", "♥"), targets=[2])
        t.play(1, t.give(1, "杀", "♠"), targets=[2])
        self.assertEqual((len(t.p[0].hand), len(t.p[1].hand)), (1, 1))
        t.turn(2)
        t.give(2, "杀")
        t.play(2, "势斩", (2, "card:%d" % [c for c in t.p[1].hand if c.name == "杀"][0].id), targets=[3])
        self.assertEqual(t.p[2].hp, 3)


class TestFamous(unittest.TestCase):
    def test_caorui(self):
        t = Table(["曹叡", "曹操", "刘备", "张飞"])
        t.stack(("杀", "♠"))
        t.run(t.g.damage(t.p[3], t.p[0], 2), ok(3))
        self.assertEqual(len(t.p[2].hand), 2)                   # 黑色摸伤害数
        a = t.give(1, "桃")
        t.play(1, "明鉴", targets=[2])
        self.assertIn(a, t.p[1].hand)
        t.g.s_begin(t.p[1])
        self.assertEqual((t.g.hand_limit(t.p[1]), t.p[1].t["多杀"]), (5, 1))
        t.p[0].hp = 1
        t.run(t.g.damage(t.p[3], t.p[0], 1), (1, "yes"), (2, "yes"))
        self.assertEqual((t.p[0].hp, t.p[1].hp), (1, 3))        # 兴衰

    def test_chenqun(self):
        t = Table(["陈群", "刘备", "关羽"])
        t.p[2].hp = 3
        t.play(1, "品第", "draw", cards=[t.give(1, "杀")], targets=[2])
        self.assertEqual((len(t.p[1].hand), t.p[0].chained), (1, False))
        with self.assertRaises(ValueError):
            t.play(1, "品第", cards=[t.give(1, "闪")], targets=[3])          # 同类别不行
        for _ in range(3):
            t.give(3, "闪")
        t.play(1, "品第", "drop", (3, ok(cards=t.p[2].hand[:2])), (1, "yes"), cards=[t.give(1, "决斗")], targets=[3])
        self.assertEqual((len(t.p[2].hand), t.p[0].chained), (1, True))     # 已受伤，陈群横置，再用法恩自己摸
        self.assertEqual(len(t.p[0].hand), 2)

    def test_guonvwang(self):
        t = Table(["郭女王", "刘备", "关羽", "张飞", "赵云"])
        c = t.give(1, "闪")
        t.play(1, "矫诏", (2, "杀"), cards=[c], targets=[2])
        t.play(1, "矫诏:用", targets=[2])
        self.assertEqual((t.p[1].hp, t.g.loc[c.id][0]), (3, "discard"))
        t.run(t.g.damage(t.p[2], t.p[0], 1), "up")
        t.run(t.g.damage(t.p[2], t.p[0], 1), "up")
        t.p[0].t.clear()
        d = t.give(1, "闪")
        t.play(1, "矫诏", (1, "顺手牵羊"), cards=[d])
        x = t.give(2, "桃")
        t.play(1, "矫诏:用", targets=[2])
        self.assertIn(x, t.p[0].hand)

    def test_xinxianying(self):
        t = Table(["辛宪英", "刘备", "关羽"])
        t.p[1].hp = 1
        t.give(2, "杀", "♥")
        t.give(2, "闪", "♦")
        t.play(1, "忠鉴", "drop", cards=[t.give(1, "桃", "♥")], targets=[2])      # 对方只有手牌，不用再问弃哪里的
        self.assertEqual(len(t.p[1].hand), 1)
        t = Table(["辛宪英", "刘备", "关羽"])
        t.p[1].hp = 1
        t.give(2, "杀", "♠", 7)
        t.give(2, "杀", "♠", 8)
        t.play(1, "忠鉴", cards=[t.give(1, "桃", "♥", 3)], targets=[2])
        self.assertEqual(t.p[0].marks["上限"], -1)              # 颜色点数都不同
        t.p[0].hp = 2
        t.run(t.g.ph_draw(t.p[0], set()), "heal")
        self.assertEqual(t.p[0].hp, 3)
        self.assertFalse([o for o in t.g.play_options(t.p[0]) if o.get("use") in ("桃", "装备", "无中生有")])
        t.p[0].t.clear()
        t.run(t.g.ph_draw(t.p[0], set()), "limit")
        self.assertEqual(t.p[0].marks["上限"], 0)
        t.give(1, "杀")
        self.assertFalse([o for o in t.g.play_options(t.p[0]) if o.get("use") == "杀"])

    def test_lingtong(self):
        t = Table(["凌统", "刘备", "关羽"])
        w = t.equip(1, "诸葛连弩")
        t.give(2, "闪")
        t.give(3, "闪")
        t.play(1, t.give(1, "青釭剑"), ok(2), ok(3))
        self.assertEqual((len(t.p[1].hand), len(t.p[2].hand), t.g.loc[w.id][0]), (0, 0, "discard"))
        for _ in range(6):
            t.give(1, "闪")
        t.give(2, "闪")
        t.run(t.g.ph_discard(t.p[0], set()), ok(cards=t.p[0].hand[:2]), ok(2))
        self.assertEqual(len(t.p[1].hand), 0)

    def test_bulianshi(self):
        t = Table(["步练师", "刘备", "关羽"])
        c = t.give(2, "桃", "♥")
        with self.assertRaises(ValueError):
            t.give(3, "闪")
            t.play(1, "安恤", targets=[2, 3])                    # 手牌数一样
        t.g._place(t.p[2].hand[0], "discard")
        t.play(1, "安恤", targets=[2, 3])
        self.assertEqual((t.g.loc[c.id], len(t.p[0].hand)), (("hand", 3), 1))
        t = Table(["刘备", "步练师", "关羽", "张飞"], ["主公", "反贼", "反贼", "忠臣"])
        t.p[1].hp, t.p[2].hp = 1, 2
        t.run(t.g.damage(t.p[0], t.p[1], 1), (2, ok(3)))
        self.assertEqual((t.p[2].hp, len(t.p[2].hand), t.p[1].alive), (3, 3, False))


class TestMobile(unittest.TestCase):
    def test_zhouchu(self):
        t = Table(["周处", "刘备", "关羽"])
        self.assertEqual(t.g.hand_limit(t.p[1]), t.p[1].hp - 1)
        w = t.give(1, "诸葛连弩")
        opts = {o["id"]: o for o in t.g.play_options(t.p[0])}
        self.assertNotIn("card:%d" % w.id, opts)                # 手里的装备只能当酒
        t.play(1, "乡害", cards=[w])
        t.play(1, t.give(1, "杀"), targets=[2])
        self.assertEqual(t.p[1].hp, t.p[1].max_hp - 2)

    def test_zhouchu_mission(self):
        t = Table(["周处", "刘备", "关羽"])
        low = t.give(2, "闪", None, 2)
        t.give(2, "决斗")
        t.stack("桃")
        mine = t.give(1, "杀", "♠", 9)
        t.play(1, "除害", (1, ok(cards=[mine])), (2, ok(cards=[low])), targets=[2])
        self.assertEqual(sorted(c.kind for c in t.p[0].hand), ["基本", "锦囊"])     # 桃 + 对方剩下的锦囊类别
        for i in range(3):
            t.run(t.g.damage(t.p[0], t.p[1], 1, why="测试"))
        self.assertEqual(len(t.p[0].equip), 3)
        self.assertNotIn("乡害", t.p[0].skills)
        self.assertIn("彰名", t.p[0].skills)

    def test_zhouchu_fail(self):
        t = Table(["周处", "刘备", "关羽"])
        for name in ("诸葛连弩", "八卦阵"):
            t.equip(1, name)
        t.give(2, "杀", None, 13)
        low = t.give(1, "桃", None, 3)
        t.play(1, "除害", (1, ok(cards=[low])), targets=[2])
        self.assertNotIn("除害", t.p[0].skills)                  # 3+2=5，没赢且不大于 6
        self.assertIn("乡害", t.p[0].skills)

    def test_zhangming(self):
        t = Table(["周处", "刘备", "关羽"])
        t.g.swap_skill(t.p[0], ("乡害", "除害"), ["彰名"])
        t.give(2, "闪")
        t.play(1, t.give(1, "杀", "♣"), targets=[2])             # 不能响应
        self.assertEqual(t.p[1].hp, 3)
        self.assertEqual((len(t.p[1].hand), sorted(c.kind for c in t.p[0].hand)), (0, sorted(["锦囊", "装备"])))
        self.assertEqual(len(t.g.counted(t.p[0])), 0)

    def test_xiangchong(self):
        t = Table(["张飞", "向宠", "刘备"])
        d = t.give(2, "闪")
        t.play(1, t.give(1, "杀"), (2, "card:%d" % d.id), targets=[2])     # 1 号没有牌可给，只能让他拿回来
        self.assertEqual((t.g.loc[d.id], t.p[1].marks["固营"]), (("hand", 2), 1))
        t.run(t.g.ph_prepare(t.p[1], set()))
        self.assertEqual((len(t.p[1].hand), t.p[1].marks.get("固营")), (0, None))
        t.turn(2)
        w = t.equip(3, "诸葛连弩")
        a, b = t.give(2, "杀"), t.give(2, "闪")
        t.play(2, "睦阵:给", cards=[a, b], targets=[3])
        self.assertEqual((t.g.loc[w.id], len(t.p[2].hand)), (("hand", 2), 2))
        t.play(2, "睦阵:装", cards=[w], targets=[3])
        self.assertEqual((len(t.p[1].hand), len(t.p[2].hand)), (1, 1))

    def test_yanghu(self):
        t = Table(["羊祜", "刘备", "关羽"])
        c = t.give(1, "杀", None, 8)
        t.run(t.g.ph_end(t.p[0], set()), ok(cards=[c]))
        self.assertIn("明伐牌：%s" % c.text, t.g.tokens(t.p[0]))
        t.give(2, "杀", None, 9)
        t.give(2, "闪")
        t.run(t.g.s_play_start(t.p[0]), ok(2), (2, ok(cards=[t.p[1].hand[0]])))        # 8+2 比 9 大
        self.assertEqual(sorted(c.rank == 7 for c in t.p[0].hand)[-1], True)
        self.assertEqual((len(t.p[0].hand), len(t.p[1].hand)), (2, 0))
        t.play(1, "戎备", targets=[3])
        self.assertEqual(len(t.p[2].equip), 4)

    def test_dongbai(self):
        t = Table(["董白", "刘备", "关羽", "张飞"])
        c, extra = t.give(1, "杀", "♠"), t.give(2, "闪")
        t.play(1, "连诛", (2, {"choice": "give", "cards": [extra.id]}), cards=[c], targets=[2])
        self.assertEqual((t.g.loc[extra.id], t.g.loc[c.id]), (("hand", 1), ("hand", 1)))    # 上家就是董白，传回来了
        t.p[0].t.clear()
        t.play(1, "连诛", cards=[c], targets=[3])                 # 3 号没有别的牌，只能让她摸两张
        self.assertEqual((t.g.loc[c.id], len(t.p[0].hand)), (("hand", 3), 3))
        self.assertNotIn(c, t.g.free(t.p[2]))                   # 黠慧锁住
        self.assertNotIn(c, t.g.mine(t.p[2]))
        t.p[0].t["杀"] = 1
        s = t.give(1, "杀", "♥")
        t.play(1, s, (1, "yes"), targets=[3])                   # 对拿着连诛牌的人不限次数距离，还能拿回来
        self.assertEqual((t.p[2].hp, t.g.loc[c.id]), (3, ("hand", 1)))
        t.give(1, "闪", "♦")
        self.assertTrue(all(x.color == "red" for x in t.g.counted(t.p[0])))

    def test_xiahui_is_secret(self):
        """从董白手里摸走的是黑是红，旁边的人看不出来。"""
        from sgs_engine.views import build_view, visible_events
        seen = []
        for suit in ("♠", "♥"):
            t = Table(["刘备", "董白", "关羽"])
            t.give(2, "杀", suit)
            t.play(1, t.give(1, "顺手牵羊", "♠", 3), targets=[2])
            seen.append((build_view(t.g, 3), visible_events(t.g, 3)))
            self.assertEqual(len(build_view(t.g, 1)["me"]["locked"]), suit == "♠")       # 自己当然知道
        self.assertEqual(seen[0], seen[1])

    def test_xiahui_unlock(self):
        t = Table(["刘备", "董白", "关羽"])
        c = t.give(2, "杀", "♠")
        t.play(1, t.give(1, "顺手牵羊"), targets=[2])
        self.assertEqual((t.g.loc[c.id], c.id in t.g.locked), (("hand", 1), True))
        t.run(t.g.lose_hp(t.p[0], 1, "测试"))
        self.assertNotIn(c.id, t.g.locked)


class TestMou(unittest.TestCase):
    def test_luxun(self):
        t = Table(["刘备", "谋陆逊", "关羽"])
        a, b = t.give(2, "桃"), t.give(2, "闪")
        t.play(1, t.give(1, "过河拆桥"), (2, ok(cards=[a])), targets=[2])
        self.assertEqual((t.p[1].marks["谦逊"], t.g.loc[a.id], t.g.loc[b.id][0]), (["过河拆桥"], ("pile", 2), "discard"))
        top = t.g.deck[-3:]                                     # 本回合失去两张，看三张
        t.run(t.g.s_over(t.p[0]), (2, "yes"), ok(3, cards=top[:1]), ok(2, cards=top[1:]))
        self.assertEqual(t.g.loc[a.id], ("hand", 2))
        t.turn(2)
        x = t.give(1, "闪")
        t.run(t.g.s_play_start(t.p[1]), {"choice": "用:过河拆桥", "targets": [1]})
        self.assertEqual((t.g.loc[x.id][0], t.p[1].marks["谦逊"]), ("discard", []))

    def test_zhuran(self):
        t = Table(["谋朱然", "刘备", "关羽"])
        a, b = t.give(1, "杀", "♠"), t.give(1, "闪", "♥")
        c = t.give(2, "闪")
        t.play(1, "镇围", (1, ok(cards=[a, b])), (2, ok(cards=[c])), "damage", "draw", targets=[2])
        self.assertEqual((t.p[1].hp, len(t.p[0].hand)), (3, 3))     # 两项都达成：伤害，再摸三张
        pay = t.p[0].hand[:2]
        t.run(t.g.ph_end(t.p[0], set()), ok(2, cards=pay))
        self.assertEqual((len(t.p[1].hand), len(t.p[0].hand)), (3, 1))
        t.p[0].t.clear()
        t.play(1, "镇围", "pass", ok(cards=[t.p[1].hand[0]]), targets=[3])
        self.assertEqual([q.seat for q in t.asked[:2]], [1, 2])     # 3 号没牌不用问，合援过的 2 号可以帮忙弃

    def test_secret_choice(self):
        """镇围：后决定的人看不到先决定的人弃了什么。"""
        from sgs_engine.views import build_view, visible_events
        seen = []
        for n in (1, 2):
            t = Table(["谋朱然", "刘备", "关羽"])
            cards = [t.give(1, x) for x in ("杀", "闪", "桃")]
            t.give(2, "闪")
            gen = t.g.sk_zhenwei(t.p[0], "镇围", [], [t.p[1]])
            next(gen)
            req = gen.send(ok(cards=cards[:n]))
            seen.append((build_view(t.g, 2, req), visible_events(t.g, 2)))
            gen.close()
        self.assertEqual(seen[0], seen[1])


class TestLandlord(unittest.TestCase):
    def test_basics(self):
        t = Table(["刘备", "关羽", "张飞"], mode="doudizhu")
        self.assertEqual([p.role for p in t.p], ["地主", "农民", "农民"])
        self.assertEqual((t.p[0].max_hp, t.p[1].max_hp), (5, 4))
        self.assertNotIn("激将", t.p[0].skills)                  # 地主不是主公
        k = t.give(1, "乐不思蜀", zone="judge")
        a, b = t.give(1, "闪"), t.give(1, "闪")
        t.run(t.g.ph_judge(t.p[0], set()), {"choice": "card:%d" % k.id, "cards": [a.id, b.id]})
        self.assertEqual(t.g.loc[k.id][0], "discard")
        t.run(t.g.ph_prepare(t.p[0], set()))
        self.assertEqual(len(t.p[0].hand), 1)
        for _ in range(2):
            t.play(1, t.give(1, "杀"), targets=[2])
        self.assertEqual(t.p[1].hp, 2)
        with self.assertRaises(ValueError):
            t.play(1, t.give(1, "杀"), targets=[2])

    def test_win(self):
        t = Table(["刘备", "关羽", "张飞"], mode="doudizhu")
        t.p[1].hp, t.p[2].hp = 1, 2
        t.run(t.g.damage(t.p[0], t.p[1], 1), (3, "heal"))
        self.assertEqual((t.p[2].hp, len(t.p[0].hand)), (3, 0))
        with self.assertRaises(GameOver) as e:
            t.run(t.g.damage(t.p[0], t.p[2], 3))
        self.assertEqual(e.exception.reason, "地主获胜")
        t = Table(["刘备", "关羽", "张飞"], mode="doudizhu")
        with self.assertRaises(GameOver) as e:
            t.run(t.g.damage(t.p[1], t.p[0], 5))
        self.assertEqual({p.seat for p in e.exception.winners}, {2, 3})


if __name__ == "__main__":
    unittest.main()
