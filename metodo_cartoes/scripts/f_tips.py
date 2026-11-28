import pandas as pd, numpy as np, re, unicodedata, difflib
D=pd.read_pickle('base_features.pkl'); A=pd.read_pickle('api_matches.pkl')
oc=[c for c in A.columns if c.startswith('b365_')]
D=D.merge(A[['api_id']+oc],on='api_id',how='left')
T=pd.read_pickle('tips.pkl').reset_index(drop=True); T['data']=pd.to_datetime(T.data,errors='coerce'); T['bet_id']=T.index
CM={'Brasileirão A':'Brazil Serie A','Brasileirão B':'Brazil Serie B','Argentina - 1ª Divisão':'Argentina Primera División','Itália - Série A':'Italy Serie A',
'Inglaterra - Premier League':'England Premier League','Espanha - La Liga':'Spain La Liga','Libertadores':'South America Copa Libertadores','Holanda - 1ª Divisão':'Netherlands Eredivisie',
'França - 1ª Divisão':'France Ligue 1','Copa Sulamericana':'South America Copa Sudamericana','Alemanha - Bundesliga 1':'Germany Bundesliga','Copa do Brasil':'Brazil Copa do Brasil',
'Inglaterra - Championship':'England Championship','Liga dos Campeoes':'Europe UEFA Champions League','Champions League':'Europe UEFA Champions League','Escócia - 1ª Divisão':'Scotland Premiership',
'Portugal - 1ª Divisão':'Portugal Liga NOS','Itália - Série B':'Italy Serie B','Austrália - A-League':'Australia A-League','Turquia - Super Liga':'Turkey Süper Lig',
'DINAMARCA - Superliga':'Denmark Superliga','MLS':'USA MLS','Polônia - 1ª Divisão':'Poland Ekstraklasa','França - Ligue 2':'France Ligue 2','França - 2ª Divisão':'France Ligue 2','Romênia - Superliga':'Romania Liga I'}
ALIAS={'marselha':'marseille','espanhol':'espanyol','bilbao':'athletic','sevilha':'sevilla','estrasburgo':'strasbourg','lion':'lyon','milao':'milan','napoles':'napoli','roma':'roma',
'atletico madri':'atletico madrid','atletico de madri':'atletico madrid','bayern':'bayern munchen','colonia':'koln','monaco':'monaco','nantes':'nantes','turim':'torino','genova':'genoa',
'mirrasol':'mirassol','sao paulo':'sao paulo','athletico pr':'athletico paranaense','atletico pr':'athletico paranaense','athletico - pr':'athletico paranaense','atletico mg':'atletico mineiro',
'atletico go':'atletico goianiense','bragantino':'bragantino','vasco':'vasco da gama','gremio':'gremio','sheff utd':'sheffield united','man utd':'manchester united','man city':'manchester city',
'nottm forest':'nottingham forest','fullham':'fulham','wolves':'wolverhampton','spurs':'tottenham','psv':'psv','az':'az alkmaar','anderlecth':'anderlecht','rivadia mendoza':'independiente rivadavia',
'rivadavia':'independiente rivadavia','olympique de marseille':'marseille','lyon':'lyonnais','alkmaar':'az','psg':'psg','gimnasia lp':'gimnasia la plata','racing':'racing club','paris fc':'paris','tucuman':'atletico tucuman','gimnasia mendoza':'gimnasia mendoza','estudiantes':'estudiantes','union santa fe':'union','argentinos jrs':'argentinos juniors'}
STOP={'fc','cf','sc','ac','club','clube','de','futbol','futebol','esporte','sport','the','cd','ca','afc','ss','us','as','sv','vfl','vfb','rc','fk','calcio','u'}
def norm(s): return unicodedata.normalize('NFKD',str(s)).encode('ascii','ignore').decode().lower().strip()
def tok(s): return [w for w in re.split(r'[^a-z0-9]+',s) if w and w not in STOP]
def canon(s): s=norm(s); return ALIAS.get(s,s)
def sim(a,b):
    a,b=canon(a),norm(b); ta,tb=tok(a),tok(b)
    if not ta or not tb: return 0
    j=len(set(ta)&set(tb))/min(len(set(ta)),len(set(tb)))
    return max(j,difflib.SequenceMatcher(None,''.join(ta),''.join(tb)).ratio())
T['Liga']=T.comp.map(CM)
D['d']=D.Data.dt.normalize()
res=[]
for _,t in T[T.Liga.notna()].iterrows():
    c=D[(D.Liga==t.Liga)&((D.d-t.data).dt.days.abs()<=1)]
    if c.empty: res.append((t.bet_id,None,0)); continue
    s=np.array([min(sim(t.casa,h),sim(t.fora,a)) for h,a in zip(c.Casa,c.Fora)])
    i=s.argmax(); res.append((t.bet_id,c.ID.iloc[i] if s[i]>=0.5 else None,s[i]))
R=pd.DataFrame(res,columns=['bet_id','ID','s'])
T=T.merge(R,on='bet_id',how='left')
ct=T[T.mercado=='Total de Cartoes']
print('entradas de cartões:',len(ct),'| com liga na base:',ct.Liga.notna().sum(),'| casadas com jogo:',ct.ID.notna().sum())
print(ct[ct.Liga.notna()&ct.ID.isna()][['data','comp','casa','fora']].to_string())
print(ct[ct.Liga.isna()].comp.value_counts().to_string())
T.to_pickle('tips_ligadas.pkl')
# marca seleções na base
sel=ct.dropna(subset=['ID']).groupby('ID').agg(tip_n=('bet_id','size'),tip_tipo=('tipo',lambda s:'/'.join(sorted(set(s)))),tip_odd=('odd','mean'),tip_res=('res','first'))
D=D.merge(sel,left_on='ID',right_index=True,how='left'); D['tip']=D.tip_n.notna().astype(int)
D.drop(columns=['d']).to_pickle('base_cartoes.pkl'); print(D.shape, D.tip.sum())
