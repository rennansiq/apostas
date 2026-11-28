import pandas as pd, numpy as np, importlib.util, time
spec=importlib.util.spec_from_file_location('f','features_jogo.py'); f=importlib.util.module_from_spec(spec); spec.loader.exec_module(f)
t0=time.time()
D=pd.read_pickle('base_unificada.pkl')
tag=f.tag
# indicadores de over por linha
ind={}
for L in f.LINHAS_CART: ind[f'cart_over{tag(L)}']=(D.cart_total>L).astype(float).where(D.cart_total.notna())
for L in f.LINHAS_FALT: ind[f'falt_over{tag(L)}']=(D.falt_total>L).astype(float).where(D.falt_total.notna())
D=pd.concat([D,pd.DataFrame(ind)],axis=1)
sh=lambda s,n=10,m=5:s.shift().rolling(n,min_periods=m).mean()
# média da liga antes do jogo (últimos 300 jogos completos da competição)
C=D[D.ok].copy()
gl=C.groupby('Liga')
C['liga_cart_prev']=gl.cart_total.transform(lambda s:s.shift().rolling(300,min_periods=50).mean())
C['liga_falt_prev']=gl.falt_total.transform(lambda s:s.shift().rolling(300,min_periods=50).mean())
C['cart_exc']=C.cart_total-C.liga_cart_prev; C['falt_exc']=C.falt_total-C.liga_falt_prev
# --- árbitro ---
R=C[C.arbitro.notna()].copy(); g=R.groupby('arbitro'); out={}
out['arb_cart_m10']=g.cart_total.transform(sh); out['arb_falt_m10']=g.falt_total.transform(sh)
out['arb_cart_n10']=g.cart_total.transform(lambda s:s.notna().astype(float).shift().rolling(10,min_periods=1).sum())
out['arb_falt_n10']=g.falt_total.transform(lambda s:s.notna().astype(float).shift().rolling(10,min_periods=1).sum())
out['arb_jogos_antes']=g.cumcount()
out['arb_cart_exc_m10']=g.cart_exc.transform(sh); out['arb_falt_exc_m10']=g.falt_exc.transform(sh)
gl2=R.groupby(['arbitro','Liga'])
out['arb_cart_m10_liga']=gl2.cart_total.transform(lambda s:sh(s,10,3)); out['arb_falt_m10_liga']=gl2.falt_total.transform(lambda s:sh(s,10,3))
for L in f.LINHAS_CART: out[f'arb_cart_over{tag(L)}_10']=g[f'cart_over{tag(L)}'].transform(lambda s:s.shift().rolling(10,min_periods=5).sum())
for L in f.LINHAS_FALT: out[f'arb_falt_over{tag(L)}_10']=g[f'falt_over{tag(L)}'].transform(lambda s:s.shift().rolling(10,min_periods=5).sum())
RA=pd.DataFrame(out,index=R.index)
print('árbitro ok',time.time()-t0)
# jogos não completos (futuros): última janela do árbitro
fut=D.index[~D.ok & D.arbitro.notna()]
if len(fut):
    last=R.groupby('arbitro').tail(10)
    agg=last.groupby('arbitro').agg(arb_cart_m10=('cart_total','mean'),arb_falt_m10=('falt_total','mean'),arb_cart_exc_m10=('cart_exc','mean'),arb_falt_exc_m10=('falt_exc','mean'))
    RF=D.loc[fut,['arbitro']].join(agg,on='arbitro').drop(columns='arbitro')
    RA=pd.concat([RA,RF])
D=D.join(RA)
D=D.join(C[['liga_cart_prev','liga_falt_prev']])
D[['liga_cart_prev','liga_falt_prev']]=D.groupby('Liga')[['liga_cart_prev','liga_falt_prev']].ffill()
D['arb_cart_esperado']=D.liga_cart_prev+D.arb_cart_exc_m10
D['arb_falt_esperado']=D.liga_falt_prev+D.arb_falt_exc_m10
# --- times ---
tf=D[['ID','Data','ok','team_casa','team_fora','cart_casa','cart_fora','cart_total','falt_casa','falt_fora']].copy()
tf.columns=['ID','Data','ok','ID Casa','ID Fora','cart_casa','cart_fora','cart_total','falt_casa','falt_fora']
TM=f.features_times(tf)
D=D.merge(TM,left_on='ID',right_index=True,how='left')
print('times ok',time.time()-t0)
# --- tabela / must win (só ligas de pontos corridos) ---
copa=D.Liga.str.contains('Libertadores|Sudamericana|Copa|Champions League|Europa League|Conference|Cup|Superliga|Women',case=False,na=True)
tb=D[~copa][['ID','Liga','Temporada','Data','ok','team_casa','team_fora','gols_casa','gols_fora']].rename(columns={'team_casa':'ID Casa','team_fora':'ID Fora','gols_casa':'Gols Casa','gols_fora':'Gols Fora'})
# restringe às ligas com estatística útil (temporadas >= 2019) para acelerar
tb=tb[tb.Temporada>=2019]
TB=f.tabela_antes(tb)
D=D.merge(TB,left_on='ID',right_index=True,how='left')
print('tabela ok',time.time()-t0)
D['exp_cart_times']=(D.casa_cart_jogo_m10+D.fora_cart_jogo_m10)/2
D['exp_falt_times']=D.casa_falt_com_m10+D.fora_falt_com_m10
D.to_pickle('base_features.pkl'); print(D.shape)
