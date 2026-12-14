"""Explainable local suggestions; never fetch social profiles or call external AI."""
import re
from functools import lru_cache
from categorization import ALIASES

MORE = {'Fashion': ('streetwear','styling tips','outfit ideas','fashion styling'), 'Fitness': ('strength training','weightlifting','pilates','fitness coach','exercise routine'), 'Comedy': ('sketch comedy','comic sketches','standup','satire','comedy sketches'), 'Sports': ('sports commentary','cricket analysis','football analysis','sports news'), 'Lifestyle': ('day in my life','daily routine','home decor','lifestyle vlogs'), 'Beauty': ('makeup tutorials','beauty tips','skin routine'), 'Food': ('food reviews','recipe videos','home chef'), 'Technology': ('phone reviews','software tutorials'), 'Travel': ('travel vlogs','travel guides')}
@lru_cache(maxsize=1)
def patterns():
    return {cat:[(a,re.compile(r'(?<!\w)'+re.escape(a)+r'(?!\w)',re.I)) for a in (*aliases,*MORE.get(cat,()))] for cat,aliases in ALIASES.items()}

def suggest(notes='', extra=None, context=''):
    inputs=[('Notes',str(notes or '')[:5000],2),('Source tab',str(context or '')[:200],1)]
    for k,v in (extra or {}).items():
        key=re.sub(r'[^a-z0-9]+',' ',str(k).lower()).strip()
        if key in {'bio','about','description','content description','content niche','creator niche','specialization','specialisation','content themes','content topics','keywords','tags','interests','secondary category','primary category','original category','creator bio','content focus'}:
            inputs.append((str(k)[:100],str(v or '')[:5000],3))
    results=[]
    for cat,ps in patterns().items():
        evidence=[]; score=0
        for field,value,weight in inputs:
            found=[a for a,p in ps if p.search(value)]
            if found:
                score+=weight
                evidence.append({'field':field,'terms':found[:5]})
        if score: results.append({'category':cat,'score':score,'evidence':evidence})
    return sorted(results,key=lambda x:(-x['score'],x['category']))

def inferred(notes='',extra=None,context=''):
    return '; '.join(x['category'] for x in suggest(notes,extra,context)) or 'Uncategorized'
