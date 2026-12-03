"""Optional single round-robin league: wins rank participants; equal wins share a rank."""
from itertools import combinations

MAX_LEAGUE_PLAYERS = 16

def league_round(ids):
    if len(ids) < 2 or len(ids) > MAX_LEAGUE_PLAYERS or len(set(ids)) != len(ids):
        raise ValueError('League requires 2 to 16 distinct participants')
    return {'number': 1, 'matches': [
        {'id': f'r1m{i}', 'a': a, 'b': b, 'winner': None, 'score_a': None, 'score_b': None,
         'payout_a': None, 'payout_b': None}
        for i, (a,b) in enumerate(combinations(ids,2),1)]}

def standings(ids, rounds):
    stats = {i: {'id':i, 'played':0, 'wins':0, 'losses':0} for i in ids}
    for r in rounds:
        for m in r['matches']:
            a,b,w = m['a'],m['b'],m['winner']
            if a not in stats or b not in stats or w not in (a,b):
                continue
            loser = b if w == a else a
            stats[a]['played'] += 1; stats[b]['played'] += 1
            stats[w]['wins'] += 1; stats[loser]['losses'] += 1
    rows = sorted(stats.values(),key=lambda x: (-x['wins'],x['id']))
    rank=0; previous=None
    for i,row in enumerate(rows,1):
        if row['wins'] != previous: rank=i; previous=row['wins']
        row['rank']=rank
    return rows
