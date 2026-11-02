"""Small-corpus BM25 and RRF, with deterministic ties and shared eligibility."""
from collections import Counter, defaultdict
import math
import re
import unicodedata

from .core import embedding_text

STOP = set("a al algo ante bajo con como cual cuales cuando de del desde donde el ella en entre es esta este esto ha hay la las le lo los mas me mi muy no o para pero por que quien se ser si sin sobre su sus te tiene un una uno unos y ya".split())


def tokens(text):
    text = ''.join(c for c in unicodedata.normalize('NFD',text.lower()) if not unicodedata.combining(c))
    return [w for w in re.findall(r"\w+(?:[.,]\d+)*", text) if w not in STOP]


class BM25:
    def __init__(self, chunks, k1=1.5, b=.75):
        self.chunks = chunks
        self.k1, self.b = k1,b
        self.counts = [Counter(tokens(embedding_text(c))) for c in chunks]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.avg = sum(self.lengths)/max(1,len(chunks))
        df = Counter(t for c in self.counts for t in c)
        self.idf = {t:math.log(1+(len(chunks)-n+.5)/(n+.5)) for t,n in df.items()}

    def search(self, question, limit=20, page=None, program=None):
        terms = set(tokens(question))
        scored = []
        for c,counts,length in zip(self.chunks,self.counts,self.lengths):
            if not c['relational_eligible'] or (page is not None and page not in c['pages']) or (program is not None and c['program']!=program):
                continue
            score = sum(self.idf.get(t,0)*counts[t]*(self.k1+1)/(counts[t]+self.k1*(1-self.b+self.b*length/max(1,self.avg))) for t in terms if counts[t])
            if score>0:
                scored.append({'chunk':c,'score':score})
        return sorted(scored,key=lambda h:(-h['score'],h['chunk']['id']))[:limit]


def rrf(rankings,k=60):
    values, chunks, ranks = defaultdict(float), {}, defaultdict(dict)
    for name, hits in rankings.items():
        seen = set()
        for rank,h in enumerate(hits,1):
            ident=h['chunk']['id']
            if ident in seen:
                continue
            seen.add(ident)
            values[ident]+=1/(k+rank)
            chunks[ident]=h['chunk']
            ranks[ident][name]=rank
    return [{'chunk':chunks[i],'score':values[i],'component_ranks':ranks[i]}
            for i in sorted(values,key=lambda i:(-values[i],i))]
