"""核对手工标记区间并计数。输入应仅含正文，不自动推测段落性质。"""
import argparse
import re
from pathlib import Path

def measure(marked, clean):
    active=False
    parts=[]
    b=c=n=0
    for part in re.split('(⟦/?R⟧)',marked):
        if part=='⟦R⟧':
            if active:raise ValueError('不允许重复、嵌套或交叠标注')
            active=True
            start=c
        elif part=='⟦/R⟧':
            if not active or c==start:raise ValueError('多余闭合或空标注')
            active=False
            n+=1
        else:
            if '⟦' in part or '⟧' in part:raise ValueError('存在未知标签')
            parts.append(part)
            length=sum(not ch.isspace() for ch in part)
            b+=length
            if active:c+=length
    if active or not n or not b:raise ValueError('存在未闭合标签、未标注或空稿')
    if ''.join(parts)!=clean:raise ValueError('去掉标注后与指定纯正文不符')
    return b,c,n

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('marked',type=Path)
    p.add_argument('--clean',required=True,type=Path)
    a=p.parse_args()
    try:
        b,c,n=measure(*(f.read_text(encoding="utf-8-sig") for f in (a.marked,a.clean)))
    except (ValueError,OSError) as e:
        p.error(str(e))
    ok=5*b<=10*c<=6*b
    print(f'正文 {b}　明确部分 {c}　片段 {n}　占比 {c/b:.2%}　'+('区间内' if ok else '需复核'))
    raise SystemExit(0 if ok else 1)
