import { lexer, type Token, type Tokens } from 'marked'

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
