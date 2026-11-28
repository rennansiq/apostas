import sqlite3, json, pandas as pd, numpy as np
from pathlib import Path
origem = Path(__file__).resolve().parents[2] / "coletores" / "statsapi"
S = (origem / "statsapi.sqlite").as_uri() + "?mode=ro"
C = (origem / "complementos.sqlite").as_uri() + "?mode=ro"
s=sqlite3.connect(S,uri=True); c=sqlite3.connect(C,uri=True)
M=pd.read_sql('select id api_id, competition_id comp, season_id, utc_date, home_id, home, away_id, away, home_goals, away_goals, odds_available from matches',s)
M['data']=pd.to_datetime(M.utc_date,utc=True).dt.tz_convert('America/Sao_Paulo').dt.tz_localize(None)
# árbitro
ref={}
for mid,raw in c.execute('select match_id, raw from match_detail where http=200'):
    r=(json.loads(raw).get('data') or {}).get('referee') or {}
    if r.get('id'): ref[mid]=(r['id'],r.get('name'))
M['api_ref']=M.api_id.map(lambda x:ref.get(x,(None,None))[0]); M['api_ref_nome']=M.api_id.map(lambda x:ref.get(x,(None,None))[1])
# estatísticas (Argentina/copas)
st={}
def g(o,k,side):
    try: return o[k]['all'][side]
    except Exception: return None
for mid,raw in c.execute('select match_id, raw from match_stats where http=200'):
    d=(json.loads(raw) or {}).get('data') or {}; ov=d.get('overview') or {}
    st[mid]=dict(api_yc_h=g(ov,'yellow_cards','home'),api_yc_a=g(ov,'yellow_cards','away'),api_rc_h=g(ov,'red_cards','home'),api_rc_a=g(ov,'red_cards','away'),
                 api_f_h=g(ov,'fouls','home'),api_f_a=g(ov,'fouls','away'),api_ck_h=g(ov,'corner_kicks','home'),api_ck_a=g(ov,'corner_kicks','away'),
                 api_sh_h=g(ov,'total_shots','home'),api_sh_a=g(ov,'total_shots','away'),api_sot_h=g(ov,'shots_on_target','home'),api_sot_a=g(ov,'shots_on_target','away'))
M=M.join(pd.DataFrame.from_dict(st,orient='index'),on='api_id')
# odds de cartões Bet365 (linha principal) + Pinnacle 1x2/gols quando houver
rows={}
for mid,http,raw in s.execute('select match_id,http,raw from match_odds_raw'):
    if http!=200 or not raw or raw=='null': continue
    d=json.loads(raw).get('data') or {}
    r={}
    for b in d.get('bookmakers',[]):
        mk=b.get('markets') or {}; bk=b.get('bookmaker','').lower()
        if bk!='bet365': continue
        tc=mk.get('total_cards') or {}
        for line,v in tc.items():
            r['b365_cart_linha']=float(line)
            r['b365_cart_over_fech']=float((v.get('over') or {}).get('last_seen') or 'nan'); r['b365_cart_under_fech']=float((v.get('under') or {}).get('last_seen') or 'nan')
            r['b365_cart_over_abert']=float((v.get('over') or {}).get('opening') or 'nan'); r['b365_cart_under_abert']=float((v.get('under') or {}).get('opening') or 'nan')
        mo=mk.get('match_odds') or {}
        for k,n in (('home','1'),('draw','x'),('away','2')):
            v=(mo.get(k) or {}).get('last_seen'); r['b365_'+n]=float(v) if v else np.nan
        mc=mk.get('match_corners') or {}
        for line,v in mc.items():
            r['b365_esc_linha']=float(line); r['b365_esc_over_fech']=float((v.get('over') or {}).get('last_seen') or 'nan'); r['b365_esc_under_fech']=float((v.get('under') or {}).get('last_seen') or 'nan')
    rows[mid]=r
M=M.join(pd.DataFrame.from_dict(rows,orient='index'),on='api_id')
M.to_pickle('api_matches.pkl')
print(M.shape); print('com árbitro',M.api_ref.notna().sum(),'com stats',M.api_yc_h.notna().sum(),'com linha cartões',M.b365_cart_linha.notna().sum())
print(M.groupby('comp').agg(n=('api_id','size'),cart=('b365_cart_linha','count'),ref=('api_ref','count'),stats=('api_yc_h','count'),de=('data','min'),ate=('data','max')).to_string())
