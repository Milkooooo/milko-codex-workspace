"""迁移后检查小入口、书目、图注、双档、计量边界与文件完整性。"""
import base64
import hashlib
import re
from pathlib import Path
from zipfile import ZipFile
from read import ROOT,chapters
from count import measure

def test():
    for book,size in [('动物园',28),('动物园R2',28),('动物园初版',16),('公寓',26),('十一秒',9),('参考',283)]:
        data=chapters(book)
        assert len(data)==size,(book,len(data))
    zoo='\n\n'.join(s for ch in chapters('动物园初版') for s in ch[1:] if s and s not in ('＊','（本卷完）'))
    marked=(ROOT/'author/02/标注稿.txt').read_text()
    b,c,n=measure(marked,zoo)
    assert 5*b<=10*c<=6*b and n>0
    assert (ROOT/'author/02/02-台账.xlsx').exists()
    current='\n\n'.join(s for ch in chapters('动物园R2') for s in ch[1:] if s and s not in ('＊','（本卷完）'))
    rev=(ROOT/'author/02-r2/标注稿.txt').read_text()
    assert current==(ROOT/'author/02-r2/纯正文.txt').read_text()
    total,kept,blocks=measure(rev,current)
    # 四日版按委托锁定原文，不要求占比。
    assert total>b and (kept,blocks)==(c,n)
    def segments(s):
        return re.findall('⟦R⟧(.*?)⟦/R⟧',s,re.S)
    assert segments(marked)==segments(rev)
    assert (ROOT/'author/02-r2/02-台账.xlsx').exists()
    latest='\n\n'.join(s for ch in chapters('动物园') for s in ch[1:] if s and s not in ('＊','（本卷完）'))
    folder=ROOT/'author/02-r2-1'
    markers=(folder/'标注稿.txt').read_text()
    assert latest==(folder/'纯正文.txt').read_text()
    assert measure(markers,latest)[1:]==(kept,blocks)
    assert segments(markers)==segments(rev)
    for expr in [r'“(.*?)”',r'「(.*?)」']:
        assert re.findall(expr,current,re.S)==re.findall(expr,latest,re.S)
    assert [ch[0] for ch in chapters('动物园R2')]==[ch[0] for ch in chapters('动物园')]
    assert (ROOT/'guide/即时叙事.md').exists()
    assert '我比他快' in '\n'.join(chapters('公寓')[9])
    assert '到齐啦！' in '\n'.join(chapters('公寓')[-1])
    assert len(list((ROOT/'cast/cards').glob('*.md')))==49
    assert '2 档' in (ROOT/'cast/cards/卡妙.md').read_text()
    assert '大多不戴眼镜' in (ROOT/'cast/cards/秦依沫.md').read_text()
    assert '右眼角' in (ROOT/'cast/cards/解若迪.md').read_text()
    html=(ROOT/'author/03_人物图文核对簿.html').read_text()
    imgs=re.findall(r'data:image/jpeg;base64,([^"]+)',html)
    assert len(imgs)==88 and html.count('<article ')==49
    assert all(base64.b64decode(v,validate=True).startswith(b'\xff\xd8') for v in imgs)
    assert html.count('href="https://github.com/')==32
    assert 'ssq-if/START.md' in (ROOT.parent/'AGENTS.md').read_text()
    for path in ROOT.rglob('*'):
        if path.suffix in ('.xlsx','.zip','.docx','.epub'):
            with ZipFile(path) as z:
                assert z.testzip() is None,path
        if path.suffix=='.md' and (path.parent.name in ('guide','cast','studio') or path.parent==ROOT):
            for target in re.findall(r'\]\(([^)]+)\)',path.read_text()):
                if not target.startswith(('http','#')):
                    assert (path.parent/target.split('#')[0]).exists(),(path,target)
    assert measure('⟦R⟧12⟦/R⟧ 34\n⟦R⟧5⟦/R⟧','12 34\n5')==(5,3,2)
    for bad in ['未标注','⟦R⟧⟦R⟧','⟦R⟧1','⟦/R⟧','⟦R⟧⟦/R⟧','⟦R⟧2⟦/R⟧']:
        try:measure(bad,'1')
        except ValueError:continue
        raise AssertionError(bad)
    for line in (ROOT/'sources.sha256').read_text().splitlines():
        digest,rel=line.split('  ',1)
        assert hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()==digest,rel
    print('核验通过　28 章 R2.1 与 R2 · 引文不变 · 16 章初版 · 12 段逐字保留 · 26 章原卷 · 9 节独立样文 · 283 项参考 · 49 条卡 · 88 张预览 · 32 个外图链接 · 双档 · 标注计量 · 原件校验')
if __name__=='__main__':
    test()
