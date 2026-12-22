// Independent reference. Run manually with Node from the repository root.
// All descriptor properties are written in JCS order, all input records hand ordered.
import {createHash} from 'node:crypto'
import {writeFileSync} from 'node:fs'

const hash = (...parts) => createHash('sha256').update(Buffer.concat(parts)).digest()
const byte = n => Buffer.from([n])
const bytes = s => Buffer.from(s, 'utf8')
const split = n => 2 ** Math.floor(Math.log2(n - 1))
function tree(d) {
  if (!d.length) return hash()
  if (d.length === 1) return hash(byte(0), bytes(d[0]))
  const k = split(d.length)
  return hash(byte(1), tree(d.slice(0,k)), tree(d.slice(k)))
}
function path(d, i) {
  if (d.length === 1) return []
  const k = split(d.length), left = d.slice(0,k), right = d.slice(k)
  return i < k ? [...path(left,i), tree(right).toString('hex')]
               : [...path(right,i-k), tree(left).toString('hex')]
}
const a = '["node",["str","A"],[]]'
const cases = [
  ['empty', false, false, 0, []],
  ['isolated', false, false, 1, [a]],
  ['loop', false, false, 1, [a, '["edge",["str","A"],["str","A"],null,[]]']],
  ['parallel', true, true, 2, [a, '["node",["str","B"],[]]',
    '["edge",["str","A"],["str","B"],["int","7"],[]]',
    '["edge",["str","A"],["str","B"],["str","7"],[]]']],
  ['river',true,false,5,[
    '["node",["str","A"],[["station",["str","S-01"]]]]',
    '["node",["str","B"],[]]',
    '["node",["str","C"],[["station",["str","S-17"]]]]',
    '["node",["str","D"],[]]',
    '["node",["str","E"],[["station",["str","S-22"]]]]',
    '["edge",["str","A"],["str","C"],null,[["length_m",["int","320"]]]]',
    '["edge",["str","B"],["str","C"],null,[["length_m",["int","280"]]]]',
    '["edge",["str","C"],["str","D"],null,[["length_m",["int","450"]]]]']]
]
const fixtures = {}
for (const [name,directed,multigraph,node_count,records] of cases) {
  const descriptor = {attributes:[], directed, edge_count:records.length-node_count,
    format:"graphseal-graph-v1", multigraph, node_count, tree:"rfc9162-sha256",
    tree_root:tree(records).toString('hex')}
  const root = hash(bytes("GraphSeal/graph/v1\0"),bytes(JSON.stringify(descriptor))).toString('hex')
  fixtures[name] = {records, descriptor, root, paths:records.map((_,i)=>path(records,i))}
}
writeFileSync('tests/fixtures/v1.json', JSON.stringify(fixtures,null,2)+'\n')
