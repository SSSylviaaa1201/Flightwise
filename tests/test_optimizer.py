import itertools
import random
from services.analytics.optimizer import solve

def test_matches_exhaustive_lexicographic_objective():
    for seed in range(30):
        rng=random.Random(seed)
        groups=[[{'price':rng.randint(100,25000)/100,'ontime':rng.randint(10,100)/100,'source_row':i*10+j} for j in range(rng.randint(2,4))] for i in range(rng.randint(1,4))]
        combos=list(itertools.product(*groups))
        mincost=min(sum(round(x['price']*100) for x in c) for c in combos)
        budget=(mincost+rng.randint(0,10000))/100
        feasible=[c for c in combos if sum(round(x['price']*100) for x in c)<=round(budget*100)]
        best=min(feasible,key=lambda c:(-sum(round(x['ontime']*1e6) for x in c),sum(round(x['price']*100) for x in c)))
        result=solve(groups,budget)
        assert result['status']=='optimal'
        assert round(result['metrics']['cost']*100)==sum(round(x['price']*100) for x in best)
        assert abs(result['metrics']['average_ontime']-sum(x['ontime'] for x in best)/len(best))<1e-9

def test_budget_cent_boundary_and_empty_candidates():
    groups=[[{'price':10.01,'ontime':.8,'source_row':2}],[{'price':20.02,'ontime':.9,'source_row':3}]]
    assert solve(groups,30.02)['status']=='infeasible'
    assert solve(groups,30.03)['status']=='optimal'
    assert solve([[]],100)['empty_request_indices']==[0]
