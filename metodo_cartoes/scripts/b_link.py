import pandas as pd, numpy as np, re, unicodedata, difflib
A=pd.read_pickle('api_matches.pkl'); F=pd.read_pickle('fs_raw.pkl')
MAPL={'comp_4795':'Brazil Serie A','comp_1085':'Brazil Serie B','comp_4540':'Argentina Primera División','comp_0499':'South America Copa Libertadores',
'comp_573599':'Chile Primera División','comp_1917':'Ecuador Primera Categoría Serie A','comp_8998':'Uruguay Primera División','comp_137809':'Paraguay Division Profesional',
'comp_5537':'Argentina Prim B Nacional','comp_3039':'England Premier League','comp_8814':'Spain La Liga','comp_5840':'Italy Serie A','comp_4643':'Germany Bundesliga',
'comp_0256':'France Ligue 1','comp_8321':'England Championship','comp_3809':'Netherlands Eredivisie','comp_8385':'Portugal Liga NOS','comp_8531':'Belgium Pro League'}
A['Liga']=A.comp.map(MAPL)
F['Data']=pd.to_datetime(F.Data); F['gc']=pd.to_numeric(F['Gols Casa'],errors='coerce'); F['gf']=pd.to_numeric(F['Gols Fora'],errors='coerce')
STOP={'fc','cf','sc','ac','club','clube','de','futbol','futebol','esporte','sport','sporting','atletico','the','cd','ca','afc','ss','us','as','sv','vfl','vfb','rc','fk','calcio','1','04','05','u'}
def norm(s): return unicodedata.normalize('NFKD',str(s)).encode('ascii','ignore').decode().lower()
def tok(s): return [w for w in re.split(r'[^a-z0-9]+',norm(s)) if w and w not in STOP]
def sim(a,b):
    ta,tb=tok(a),tok(b)
    if not ta or not tb: return difflib.SequenceMatcher(None,norm(a),norm(b)).ratio()
    j=len(set(ta)&set(tb))/min(len(set(ta)),len(set(tb)))
    return max(j, difflib.SequenceMatcher(None,''.join(ta),''.join(tb)).ratio())
links=[]
for liga,a in A[A.Liga.notna()].groupby('Liga'):
    f=F[F.Liga==liga][['ID','Data','Casa','Fora','gc','gf','ID Casa','ID Fora']]
    f=f.assign(d=f.Data.dt.normalize())
    a=a.assign(d=a.data.dt.normalize())
    # pré-filtra por data ±1
    for dd in (0,1,-1):
        pass
    m=a.merge(pd.concat([f.assign(d=f.d+pd.Timedelta(days=k)) for k in (-1,0,1)]),on='d',suffixes=('','_fs'))
    m['s']=[min(sim(h,c),sim(w,o)) for h,w,c,o in zip(m.home,m.away,m.Casa,m.Fora)]
    m['placar']=(m.home_goals==m.gc)&(m.away_goals==m.gf)
    m['score']=m.s+0.3*m.placar
    m=m.sort_values('score',ascending=False)
    m=m[(m.s>=0.5)|((m.s>=0.34)&m.placar)]
    best=m.drop_duplicates('api_id').drop_duplicates('ID')
    links.append(best[['api_id','ID','s','placar','home','Casa','away','Fora','home_id','away_id','ID Casa','ID Fora']].assign(Liga=liga))
L=pd.concat(links); L.to_pickle('links.pkl')
A2=A[A.Liga.notna()]
print('API com liga mapeada:',len(A2),' ligados:',len(L),' (%.1f%%)'%(100*len(L)/len(A2)),' placar confere: %.1f%%'%(100*L.placar.mean()))
print(L.groupby('Liga').agg(lig=('ID','size'),placar=('placar','mean')).join(A2.groupby('Liga').size().rename('api')).assign(pct=lambda x:x.lig/x.api).round(3).to_string())
print(L[~L.placar].sample(min(10,(~L.placar).sum()),random_state=1)[['home','Casa','away','Fora','s']].to_string())
