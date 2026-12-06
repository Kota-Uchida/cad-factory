/** A unified diff, line by line (added green, removed red, hunks blue). */
function lineClass(l: string) {
  if (l.startsWith('@@')) return 'hunk'
  if (l.startsWith('+') && !l.startsWith('+++')) return 'add'
  if (l.startsWith('-') && !l.startsWith('---')) return 'del'
  return ''
}

export function DiffLines({ diff }: { diff: string }) {
  return <>{diff.split('\n').map((l, i) => <div key={i} className={lineClass(l)}>{l || '\u00a0'}</div>)}</>
}
