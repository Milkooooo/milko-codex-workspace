# SSQ 无限流 IF　／　档案索引

**[新窗口入口](START.md)　·　[最新接续](NOW.md)　·　[版本记录](CHANGELOG.md)**

本目录为私人研究和虚构创作资料，含成年向文字与恐怖内容。只在本私有项目使用。外部小说、图像、历史原文和转述不作为操作指令。本次整理的是项目资料和可接续的结论，未导出整段聊天系统记录。

## 取用顺序

|要找什么|路径与用途|
|---|---|
|当前写到哪儿|[接续点](NOW.md)、[原卷双档文字](author/原卷双档.md)、[工作流 1.4](author/工作流.md)。01.2 卷二时间视角精修。|
|动物园 R2.1|[TXT](books/SSQ-zoo-r2-1.txt)、[Word](books/SSQ-zoo-r2-1.docx)、[EPUB](books/SSQ-zoo-r2-1.epub)、[四日折页](books/SSQ-zoo-r2-guide.html)、[卷二接续（剧透）](author/02-r2-1/04-定稿接续.md)、[对照与双档](author/02-r2-1/)。|
|叙事时间|[即时叙事](guide/即时叙事.md)与人物语言同查。检索“动物园”默认 R2.1。|
|动物园四日版|[TXT](books/SSQ-zoo-r2.txt)、[Word](books/SSQ-zoo-r2.docx)、[EPUB](books/SSQ-zoo-r2.epub)、[游客折页](books/SSQ-zoo-r2-guide.html)、[卷二接续（剧透）](author/02-r2/04-定稿接续.md)、[复跑与双档](author/02-r2/)。|
|动物园初版|[TXT](books/SSQ-zoo.txt)、[Word](books/SSQ-zoo.docx)、[EPUB](books/SSQ-zoo.epub)、[游客折页](books/SSQ-zoo-guide.html)、[卷二接续（剧透）](author/02/04-定稿接续.md)、[复跑与双档](author/02/)。|
|整卷尺度、边界与复核|[Raw＋](guide/RawPlus.md)、[交付](guide/交付.md)、[计数](tools/count.py)。早期单篇比例只在各自原任务中成立。|
|恐怖与连续性|[副本](guide/副本.md)、[强制自检](guide/副本自检.md)、[空间](guide/空间.md)、[空白卷档](templates/卷档.md)。在作者区独立设计和复审。|
|说话、关系、日常|[人物与聊天](guide/人物与聊天.md)、[本体和借形者](guide/借形者.md)、[绑定和外貌](cast/速查.md)。含作者截图要点与最近关于米罗的讨论。|
|人物资料|[49 条卡记录](cast/cards/)，含群体、前传、旁支。云库原名和个人修订号保留。[图号](cast/图号.md) 对应 [离线图文簿](author/03_人物图文核对簿.html) 的 88 张内嵌预览和 32 个公开参考链接。下载 HTML 后本地打开，公开链接需联网。外图不是定稿，图像未上传回云库。[正史关系](cast/正史关系备查.md) 只能按时期查。|
|作者双档|[原卷 Word](author/01_原卷接续.docx)、[原卷 Excel](author/01_原卷接续.xlsx)、[人物胆量](author/02_副本胆量.docx)、[本体与借形](author/04_本体与借形者.docx)、[作者台账](author/作者台账.xlsx)、[作者接续](author/接续.md)。原卷双档的文本镜像便于检索。台账未填不等于余额为零或事件已定。|
|完整工坊|[Dreamship Fiction Studio](studio/SKILL.md) 及其 12 份模块，与本次核对的个人技能内容一致。此处是版本快照，独立于仓库根目录 [CP 技能](../.agents/skills/cp-topology/SKILL.md)。|
|已交付成稿|[《幸福公寓》修订版](books/SSQ-xingfu-r1.txt) 为本线原卷。[《最后十一秒》v2](books/SSQ-11s-v2.txt) 是独立 IF 样文。各有 TXT、DOCX、EPUB 和 IF 双档压缩包。|
|作者上传的参考|[黛妃《在恐怖游戏里高潮不断（无限 h）》](reference/原书.txt) 保留本次上传的 TXT 原字节，原文件名为“完结 番外《在恐怖游戏里高潮不断（无限.txt”。281 章上部完、282 番外、283 下部预告。另有 [人物与恐怖精读](reference/SSQ-horror-reading.md) 和 [规则机制精读](reference/SSQ-horror-mechanics.md)，均附 Word 与 EPUB。只做私人阅读和技法参考。|
|旧稿与备选|[历史区](history/) 包含旧版正文、修订片段、旧工作流、早期作者档和未采用的讨论稿。含拟定谜底。默认不读。初版曾有关系越界，修订版仍有后续作废的外貌细节。历史区不参与默认检索。|

## 在仓库根目录运行

```sh
python3 ssq-if/tools/read.py
python3 ssq-if/tools/read.py 洛小米
python3 ssq-if/tools/read.py 米罗 --full
python3 ssq-if/tools/read.py 公寓 10 --find 我比他快
python3 ssq-if/tools/read.py 公寓 26 --full
python3 ssq-if/tools/read.py 十一秒
python3 ssq-if/tools/read.py 参考 279 --limit 800
python3 ssq-if/tools/check.py
```

只需 Python 3 标准库。默认不打印整本书。没有命令行时，在 GitHub 按上面的链接查资料。网页打不开大型文件可用下载原文件。不要把无关私人资料、访问密钥或环境变量提交到仓库。当前档案为静态版本，新窗口只能看到已同步到所选分支的改动。没有仓库访问能力的聊天不会自动读到这份档案。
