
from .rules import RULES

QUERIES = {
'cycle': '''MATCH (a:StreamAccount {key:$src})
MATCH (b:StreamAccount {key:$dst})-[p:STREAM_TRANSFER]->(c)-[q:STREAM_TRANSFER]->(a)
WHERE a<>b AND b<>c AND c<>a AND p.seq<$seq AND q.seq<$seq
AND (NOT $ordered OR p.t<=q.t)
RETURN [p.id,q.id,$id] AS ids''',
'chain': '''MATCH (c:StreamAccount {key:$src})
MATCH (a)-[p:STREAM_TRANSFER]->(b)-[q:STREAM_TRANSFER]->(c)
WHERE a<>b AND a<>c AND b<>c AND a.key<>$dst AND b.key<>$dst AND c.key<>$dst
AND p.seq<$seq AND q.seq<$seq AND (NOT $ordered OR p.t<=q.t)
WITH p,q,[p.amount,q.amount,$amount] AS amounts
WITH p,q,reduce(lo=amounts[0],x IN amounts | CASE WHEN x<lo THEN x ELSE lo END) AS lo,
reduce(hi=amounts[0],x IN amounts | CASE WHEN x>hi THEN x ELSE hi END) AS hi
WHERE hi/lo<=1.1 RETURN [p.id,q.id,$id] AS ids''',
'group': '''UNWIND [$src,$dst] AS anchorKey
MATCH (anchor:StreamAccount {key:anchorKey})
MATCH (anchor)-[:STREAM_TRANSFER]-(b)
WITH anchor,collect(DISTINCT b) AS neighbours
WITH anchor,[anchor]+[n IN neighbours WHERE n<>anchor] AS nodes
WHERE size(nodes)=4
UNWIND nodes AS a
MATCH (a)-[t:STREAM_TRANSFER]->(b) WHERE b IN nodes
WITH anchor,collect(t.id) AS ids,count(DISTINCT [a.key,b.key]) AS pairs
WHERE pairs>=6 RETURN ids''',
'split': '''MATCH (a:StreamAccount {key:$src})-[t:STREAM_TRANSFER]->(b)
WHERE t.amount>0 AND t.amount<1500
WITH collect(t.id) AS ids,count(DISTINCT b) AS k,sum(t.amount) AS total
WHERE k>=3 AND total>=1500 RETURN ids''',
'collect': '''MATCH (b)-[t:STREAM_TRANSFER]->(a:StreamAccount {key:$dst})
WHERE t.amount>0 AND t.amount<1500
WITH collect(t.id) AS ids,count(DISTINCT b) AS k,sum(t.amount) AS total
WHERE k>=3 AND total>=1500 RETURN ids'''
}


def build_detection_query(enabled):

    unknown = set(enabled) - set(RULES)
    if unknown:
        raise ValueError(f"Unknown Neo4j rules: {sorted(unknown)}")
    branches = []
    for rule in enabled:
        head, tail = QUERIES[rule].rsplit("RETURN ", 1)
        branches.append(head + "RETURN '" + rule + "' AS rule," + tail)
    union = "\nUNION ALL\n".join(branches) or "RETURN '' AS rule,[] AS ids"
    return '''CALL () {
MATCH ()-[r:STREAM_TRANSFER]->() WHERE r.run=$run AND r.t<$cutoff
DELETE r RETURN count(*) AS expired
}
MERGE (a:StreamAccount {key:$src}) ON CREATE SET a.id=$src_id,a.run=$run
MERGE (b:StreamAccount {key:$dst}) ON CREATE SET b.id=$dst_id,b.run=$run
CREATE (a)-[:STREAM_TRANSFER {run:$run,id:$id,t:$t,amount:$amount,seq:$seq}]->(b)
CREATE (a)-[:STREAM_HISTORY {run:$run,id:$id,t:$t,amount:$amount,seq:$seq}]->(b)
WITH a,b
CALL () {
''' + union + '''
}
RETURN rule,ids'''
