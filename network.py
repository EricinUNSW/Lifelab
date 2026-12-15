"""Verified nontrivial strongly connected components, iterative Kosaraju."""
from collections import defaultdict

def network(c):
    g=defaultdict(set);back=defaultdict(set)
    for a,b in c.execute("select src,dst from edges where ok=1 and kind='synthesis' and src!=dst and src!='fusion'"):
        g[a].add(b);back[b].add(a)
    nodes=set(g)|set(back);seen=set();order=[]
    for root in sorted(nodes):
        if root in seen:continue
        seen.add(root);stack=[(root,iter(g[root]))]
        while stack:
            v,it=stack[-1]
            w=next(it,None)
            if w is None:order.append(v);stack.pop()
            elif w not in seen:
                seen.add(w);stack.append((w,iter(g[w])))
    seen.clear();groups=[]
    for root in reversed(order):
        if root in seen:continue
        seen.add(root);stack=[root];group=set()
        while stack:
            v=stack.pop();group.add(v)
            for w in back[v]-seen:seen.add(w);stack.append(w)
        if len(group)>1:groups.append(sorted(group))
    return dict(nodes=len(nodes),edges=sum(map(len,g.values())),
                reciprocal=sum(len(g[x]&back[x]) for x in nodes)//2,
                groups=sorted(groups,key=lambda a:(-len(a),a)))
