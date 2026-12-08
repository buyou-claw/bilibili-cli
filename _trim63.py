import glob, os, re

d = os.path.join('analysis', '有何高见9527_290663424', 'digests')
f = glob.glob(os.path.join(d, '2026-09-02_~第1453*'))[0]
t = open(f, encoding='utf-8').read()

pairs = [
    ('- 「你越晚的去理解到这一点，越一直在这个过程中不停的逃避，那到时候你付出的代价就越大」。\n', ''),
    ('\n> "拔剑四顾心茫然"（03:03）\n', ''),
    ('「他把霍尔木兹海峡改成美国的海峡」，把它标注成美国的领土。',
     '「他把霍尔木兹海峡改成美国的海峡」、标注成美国领土。'),
]
for a, b in pairs:
    assert a in t, a[:24]
    t = t.replace(a, b, 1)

open(f, 'w', encoding='utf-8').write(t)
print('total', sum(1 for ch in t if '\u4e00' <= ch <= '\u9fff'))
body = t[:t.index('## 关键数据')]
for p in re.split(r'(?m)^### ', body)[1:]:
    h = p.split('\n')[0]
    print(sum(1 for ch in p[len(h):] if '\u4e00' <= ch <= '\u9fff'), h[:16])
