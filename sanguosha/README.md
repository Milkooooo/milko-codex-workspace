# 三国杀牌局程序

只管打牌：洗牌、发牌、判定、距离、技能、伤害、胜负、存档、复盘。没有图形界面，没有剧情，也不带任何人物设定。

- 纯 Python，零依赖，解压就能跑。
- 身份局 2 到 10 人（可以自己定各身份人数，比如九人双内奸），外加 2v2。
- 160 张牌（标准 + EX + 军争），40 名经典老将。规则细节见 `RULES.md`。
- 每个座位只拿得到自己有权看的东西。没有外面回答的座位由程序托管。

**给 GPT：先读 `GPT_GUIDE.md`，那里写了怎么带局、哪些东西不能看。**

## 开一局

```bash
python3 sgs.py new --config config/christmas_eve.json        # 按配置文件开局
python3 sgs.py new --players 甲,乙,丙,丁,戊 --me 甲            # 或者直接写名字
```

存档默认是当前目录的 `current.sgs`，用 `--save 文件名` 换。每一步自动存档。

## 打牌

输出分【公开战报】【公开牌桌】【只给某人看】几块。方括号里是选项编号，牌前面的数字是牌的编号，目标写座位号。

```bash
python3 sgs.py act --choice card:12 --targets 3          # 用 12 号牌，对 3 号座位
python3 sgs.py act --choice 仁德 --cards 12,40 --targets 5   # 发动技能
python3 sgs.py act --choice pass                         # 不出
python3 sgs.py act --choice end                          # 结束出牌阶段
python3 sgs.py act --json '[{"choice":"card:12"},{"choice":"card:40","targets":[3]}]'   # 连着做，局面有变就停
```

回答不合法时，程序说明原因，牌局不动。

| 命令 | 作用 |
|---|---|
| `view` | 重看自己的视野。换聊天窗口后先跑这个。`--seat 0` 是旁观者视角 |
| `act` | 回答当前这一步 |
| `run` | 让托管的座位往下走。真人阵亡后，每次走一个回合，`--to-end` 直接到结局 |
| `undo` | 退回上一次手动操作之前。洗牌不变，次数会写进复盘 |
| `control --seat 名字 --mode manual/bot` | 这个座位改由外面回答，或交回托管 |
| `control --seat 名字 --auto off` | 英姿、集智这类纯好处技能默认自动发动，关掉后每次都问 |
| `check --step 步号 --stamp 校验码` | 核对某一步是不是程序真的给出过 |
| `abort` | 作废这一局 |
| `replay` | 完整复盘：身份、全部暗牌、战绩、谁对谁出过几次杀。结束或作废后才给 |
| `rules 曹丕` | 查武将、技能或牌 |
| `pending` | 后台查现在等谁。响应环节不要公开这个结果 |

任何命令加 `--json-out` 都输出 JSON。

## 配置文件能写什么

| 字段 | 意思 |
|---|---|
| `players` | 名字列表。身份局默认随机排座，主公坐 1 号位先出牌 |
| `me` / `manual` | 真人 / 其他由外面回答的人 |
| `mode` | `identity` 或 `2v2` |
| `teams` | 2v2 指定组队：`[["甲","乙"],["丙","丁"]]` |
| `roles` | `[主公,忠臣,反贼,内奸]` 人数。九人双内奸写 `[1,3,3,2]` |
| `fixed_roles` / `fixed_generals` | 指定某人的身份 / 武将 |
| `random_seats` | `false` 就按名单顺序坐，主公仍转到 1 号位 |
| `pool` | `all`（40 名）、`standard`（25 名），或自己列名单 |
| `choices` / `free_pick` | 每人几个候选 / 不发候选，整个武将池随便选 |
| `seed` | 固定洗牌。不写就随机 |
| `styles` | 微调默认托管，0 到 1：`{"甲":{"激进":0.8,"留牌":0.3,"随性":0.5}}` |

## 逐行 JSON 接口

`python3 sgs.py serve`，一行一个命令，一行一个结果，字段和上面同名：

```json
{"cmd":"act","save":"current.sgs","answer":{"choice":"card:12","targets":[3]}}
```

在 Python 里直接调用也一样：`from sgs_engine import handle; handle({...})`。

返回里的 `view.pending` 是提问单，只有轮到这个座位才有。`options` 列出全部合法选择；`cards` 和 `targets` 写着可选范围、最少和最多几个。

## 给每个人装上自己的脑子

照 `examples/brains_example.py` 写一个文件，`new`、`act`、`run` 都带上 `--brains 文件名`。

每个函数只收到自己座位的视野，返回回答，还可以带一本私人笔记。笔记随存档保存，别人看不见，赛后复盘才解锁。

## 防偷看做到什么程度

- 视野只从 `sgs_engine/views.py` 一个口子出去。测试会偷偷调换别人的暗牌和身份，确认自己的视野一个字都不变。
- 盲抽手牌只有当事两人知道是哪张；看过或亮过的牌，程序替大家记着。
- 存档是封存的，随手打开看不到牌。这是防误看，不是防破解：拿着源码硬拆，拆得开。
- 开局公布洗牌指纹，赛后公布种子。两者对得上，说明中途没换过牌。
- 自定义大脑和牌局在同一个程序里运行，只能防君子。

## 检查和打包

```bash
python3 tests/test_rules.py      # 规则，一秒内
python3 tests/test_session.py    # 隔离、存档、自动对打、命令行，约半分钟
python3 tools/build.py           # 重新生成 RULES.md 和 dist/sanguosha.zip
```

**一局没打完时不要改规则代码**（`base.py`、`cards.py`、`engine.py`、`generals.py`）。存档靠重放还原，规则变了旧局可能接不上，程序会明说，不会硬接。

## 加武将

1. `sgs_engine/generals.py`：加一行武将，写好技能文字。
2. `sgs_engine/engine.py`：主动技能加在 `play_options` 和 `SKILL_FN`；触发技能加在对应时机，例如受伤后是 `after_hurt`，摸牌是 `ph_draw`。
3. `sgs_engine/bot.py`：教托管怎么用，不教就按默认处理。
4. `tests/test_rules.py`：摆个局面测一下。
