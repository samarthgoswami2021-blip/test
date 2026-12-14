"""Deterministic category tagging. No external data or model calls."""
import re
ALIASES = {
 'Fashion': ('fashion','fashion blogger','clothing','outfit','ootd','style blogger','fashionista','फैशन'),
 'Sports': ('sports','sport','cricket','football','basketball','tennis','athlete','badminton','खेल'),
 'Fitness': ('fitness','gym','workout','bodybuilding','yoga','personal trainer','फिटनेस'),
 'Comedy': ('comedy','comedian','stand up','stand-up','funny reels','humour','humor','कॉमेडी'),
 'Lifestyle': ('lifestyle','life style','daily vlogger','daily vlog','life fitness','लाइफस्टाइल'),
 'Beauty': ('beauty','makeup','skin care','skincare','cosmetics','ब्यूटी'),
 'Technology': ('technology','tech','gadgets','tech reviewer'),
 'Food': ('food','cooking','recipe','foodie'),
 'Travel': ('travel','tourism','travel blogger'),
 'Gaming': ('gaming','gamer','esports'),
 'Education': ('education','educational','teacher'),
 'Finance': ('finance','personal finance','fintech'),
 'Parenting': ('parenting','motherhood','mom blogger'),
 'Music': ('music','musician','singer'),
 'Dance': ('dance','dancer','choreography'),
}

def known(text):
    text=str(text or '').casefold()
    return [category for category, aliases in ALIASES.items() if any(re.search(r'(?<!\w)'+re.escape(a)+r'(?!\w)',text) for a in aliases)]

def tags(value, context=''):
    parts=re.split(r'\s*[,;/|&]+\s*|\s+and\s+',str(value or '').strip(),flags=re.I)
    result=[]
    for part in parts:
        part=part.strip()
        if not part or part.casefold() in ('unknown','uncategorized','n/a','na','none','-','not specified'): continue
        for tag in known(part) or [part[:100].title()]:
            if tag.casefold() not in [x.casefold() for x in result]: result.append(tag)
    return result or known(context) or ['Uncategorized']

def normalize(value,context=''):
    return '; '.join(tags(value,context))[:1000]
