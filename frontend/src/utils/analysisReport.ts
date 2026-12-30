import { lexer, type Token, type Tokens } from 'marked'

export function bilingualHeading(text: string) {
  // Shorten only translated titles. Technical qualifiers such as "(USB-C)" stay visible.
  return /^(.+[\u4e00-\u9fff].*?)\s*[(（]([A-Za-z][^()（）]*\s+[^()（）]+)[)）]$/.exec(text)
}

export function reportChapters(tokens: Token[]) {
  const headings = tokens.flatMap((token, index) => {
    if (token.type !== 'heading') return []
    const title = analysisText(token.tokens ?? []).trim()
    const label = bilingualHeading(title)?.[1] ?? title
    return title ? [{ index, depth: token.depth as number, title, label }] : []
  })
  // Skip a single leading document title. Several H1s are chapters in their own right.
  if (headings[0]?.index === 0 && headings[0].depth === 1 && headings.slice(1).every(h => h.depth > 1)) {
    headings.shift()
  }
  return headings
}

export function reportSources(data: Record<string, unknown>) {
  const count = data.rag_source_count
  const sources: string[] = []
  if (data.rag_status === 'no_searchable_chunks') {
    return { note: '本次没有可检索的企业知识。报告中提及的品牌规范需另行核实。', sources }
  }
  if (count === 0) {
    return { note: data.rag_status === 'searched' ? '已检索企业知识库，未匹配到相关片段。' : '本次分析未使用企业知识片段。', sources }
  }
  if (typeof count !== 'number' || !Number.isSafeInteger(count) || count < 1) {
    return { note: '这份报告没有记录知识库使用情况。', sources }
  }
  if (Array.isArray(data.rag_sources)) {
    for (const item of data.rag_sources.slice(0, count)) {
      if (!item || typeof item.name !== 'string' || !item.name.trim()) continue
      const index = item.chunk_index
      sources.push(item.name + (Number.isSafeInteger(index) && index >= 0 ? ' · 片段 ' + index : ''))
    }
  }
  return { note: '已向模型提供 ' + count + ' 条企业知识片段。', sources }
}

// Only use the lexer. The report is model output, so never compile it into HTML.
export function analysisTokens(value: string): Token[] {
  const source = value.trim()
  // Some models wrap the whole response in a single Markdown code fence.
  const fenced = /^```(?:markdown|md)[ \t]*\r?\n([\s\S]+)\r?\n```$/i.exec(source)
  try {
    return lexer(fenced?.[1] ?? source, { gfm: true, breaks: true })
  } catch {
    return [{ type: 'text', text: source, raw: source }]
  }
}

export function analysisText(tokens: Token[], depth = 0): string {
  if (depth > 20) return tokens.map(t => t.raw).join('')
  return tokens.map((token): string => {
    const children = 'tokens' in token ? token.tokens : undefined
    const nested = () => analysisText(children ?? [], depth + 1)
    switch (token.type) {
      case 'space': case 'def': return ''
      case 'hr': case 'br': return '\n'
      case 'paragraph': case 'heading': return nested().trim() + '\n\n'
      case 'list': {
        const items = token.items.map((item: Tokens.ListItem, index: number) => {
          const prefix = token.ordered ? (token.start + index) + '. ' : '• '
          const text = analysisText(item.tokens, depth + 1).trim()
          return prefix + text.replace(/\n/g, '\n  ')
        })
        return '\n' + items.join('\n') + '\n\n'
      }
      case 'table':
        return [token.header, ...token.rows].map(row =>
          row.map((cell: Tokens.TableCell) => analysisText(cell.tokens, depth + 1)).join('\t')
        ).join('\n') + '\n\n'
      case 'checkbox': return token.checked ? '☑ ' : '☐ '
      default: return children ? nested() : 'text' in token ? token.text : token.raw
    }
  }).join('')
}
