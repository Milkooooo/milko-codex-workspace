"""按姓名、书与章节定位。仅使用 Python 标准库，不修改档案。"""
from pathlib import Path
import re
import argparse

ROOT = Path(__file__).resolve().parents[1]
BOOKS = {
    "动物园": ("books/SSQ-zoo-r2-1.txt", r"^第[一二三四五六七八九十]+章　.+"),
    "动物园R2": ("books/SSQ-zoo-r2.txt", r"^第[一二三四五六七八九十]+章　.+"),
    "动物园初版": ("books/SSQ-zoo.txt", r"^第[一二三四五六七八九十]+章　.+"),
    "公寓": ("books/SSQ-xingfu-r1.txt", r"^第[一二三四五六七八九十]+章　.+"),
    "十一秒": ("books/SSQ-11s-v2.txt", r"^[一二三四五六七八九十]+　.+"),
    "参考": ("reference/原书.txt", r"^第\d+章.*"),
}

def chapters(book):
    path, pattern = BOOKS[book]
    lines = (ROOT / path).read_text(encoding="utf-8-sig").splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(pattern, line)]
    return [lines[i:j] for i,j in zip(starts, starts[1:]+[len(lines)])]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name",nargs="?",default="接续",help="接续、角色全名、动物园、公寓、十一秒、参考")
    p.add_argument("chapter",nargs="?",type=int,help="第几章，按原文顺序")
    p.add_argument("--find",help="只显示关键字上下文")
    p.add_argument("--full",action="store_true",help="取完整指定章或角色原卡")
    p.add_argument("--limit",type=int,default=1600,help="输出字符上限")
    a=p.parse_args()
    if a.limit<1:p.error("上限至少为 1")
    if a.name in BOOKS:
        blocks=chapters(a.name)
        if a.chapter is not None:
            if not 1<=a.chapter<=len(blocks):p.error("超出章节范围")
            data=blocks[a.chapter-1]
        elif a.find:
            data=[f'{i}　{line}' for i,b in enumerate(blocks,1) for line in b if a.find in line]
        else:
            data=[f'{i}　{b[0]}' for i,b in enumerate(blocks,1)]
    else:
        cards={f.stem:f for f in (ROOT/'cast/cards').glob('*.md')}
        src=ROOT/'NOW.md' if a.name=='接续' else cards.get(a.name)
        if not src:p.error("请按 cast/速查.md 输入姓名，借形者另查 guide/借形者.md")
        s=src.read_text()
        if not a.full and not a.find:s=s.split('## 参考出处')[0].split('## 云库原卡')[0]
        data=s.splitlines()
    if a.find:
        hits=[i for i,line in enumerate(data) if a.find in line]
        data=[line for i,line in enumerate(data) if any(abs(i-j)<=2 for j in hits)]
    out='\n'.join(data).strip() or '未命中'
    print(out if a.full or len(out)<=a.limit else out[:a.limit]+'\n〔已截短，指定章节或关键字查看〕')

if __name__=='__main__':
    main()
