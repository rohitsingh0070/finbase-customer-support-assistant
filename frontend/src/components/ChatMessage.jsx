import SourceCitations from "./SourceCitations.jsx";

// Inline token matcher for safe Markdown rendering (raw HTML is never parsed).
const INLINE_TOKEN_RE =
  /(\[Source:\s*[^\]]+\]|\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g;

function renderInline(text, keyPrefix) {
  const parts = String(text || "").split(INLINE_TOKEN_RE);
  return parts.map((part, idx) => {
    if (!part) return null;
    const key = `${keyPrefix}-${idx}`;
    if (part.startsWith("[Source:") && part.endsWith("]")) {
      return (
        <span key={key} className="inline-citation">
          {part.slice(1, -1)}
        </span>
      );
    }
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={key}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <em key={key}>{part.slice(1, -1)}</em>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={key} className="inline-code">
          {part.slice(1, -1)}
        </code>
      );
    }
    return part;
  });
}

function isTableSeparator(line) {
  return /^\|?[\s:-]+\|[\s|:-]+\|?$/.test(line.trim());
}

function parseTableRow(line) {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

/**
 * Safely renders headings, bold/italic/code, inline citations, bullet/numbered
 * lists, and Markdown tables as React elements (zero dangerouslySetInnerHTML).
 */
function FormattedContent({ text }) {
  const lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
  const elements = [];
  let i = 0;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // Heading (# / ## / ### / ####)
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const className =
        level <= 2 ? "md-heading md-heading--major" : "md-heading";
      elements.push(
        <h4 key={`h-${i}`} className={className}>
          {renderInline(headingMatch[2], `h-${i}`)}
        </h4>
      );
      i += 1;
      continue;
    }

    // Markdown table
    if (
      trimmed.includes("|") &&
      i + 1 < lines.length &&
      isTableSeparator(lines[i + 1])
    ) {
      const headers = parseTableRow(trimmed);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim().includes("|")) {
        rows.push(parseTableRow(lines[i]));
        i += 1;
      }
      elements.push(
        <div key={`tbl-${i}`} className="md-table-wrap">
          <table className="md-table">
            <thead>
              <tr>
                {headers.map((head, hIdx) => (
                  <th key={hIdx}>{renderInline(head, `th-${i}-${hIdx}`)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rIdx) => (
                <tr key={rIdx}>
                  {headers.map((_, cIdx) => (
                    <td key={cIdx}>
                      {renderInline(row[cIdx] ?? "", `td-${i}-${rIdx}-${cIdx}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Unordered list
    if (/^[-•*]\s+/.test(trimmed)) {
      const items = [];
      const start = i;
      while (i < lines.length && /^[-•*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-•*]\s+/, ""));
        i += 1;
      }
      elements.push(
        <ul key={`ul-${start}`} className="message__list">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, `ul-${start}-${idx}`)}</li>
          ))}
        </ul>
      );
      continue;
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items = [];
      const start = i;
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i += 1;
      }
      elements.push(
        <ol key={`ol-${start}`} className="message__list message__list--ordered">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, `ol-${start}-${idx}`)}</li>
          ))}
        </ol>
      );
      continue;
    }

    // Paragraph (group consecutive plain lines until blank/block token)
    const paraLines = [];
    const start = i;
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^#{1,4}\s+/.test(lines[i].trim()) &&
      !/^[-•*]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !(
        lines[i].trim().includes("|") &&
        i + 1 < lines.length &&
        isTableSeparator(lines[i + 1])
      )
    ) {
      paraLines.push(lines[i].trim());
      i += 1;
    }
    elements.push(
      <p key={`p-${start}`} className="message__paragraph">
        {renderInline(paraLines.join(" "), `p-${start}`)}
      </p>
    );
  }

  return elements.length > 0 ? elements : <p className="message__paragraph">{text}</p>;
}

function ChatMessage({ message }) {
  const isUser = message.role === "user";
  const hasGroundingInfo =
    !isUser && typeof message.grounded === "boolean";
  const isInsufficient =
    !isUser &&
    (message.status === "insufficient_context" ||
      message.status === "no_relevant_results");

  return (
    <article
      className={`message ${isUser ? "message--user" : "message--assistant"}`}
    >
      <div className="message__avatar" aria-hidden="true">
        {isUser ? "You" : "FB"}
      </div>
      <div className="message__body">
        <div
          className={`message__bubble ${
            isUser ? "message__bubble--user" : "message__bubble--assistant"
          }`}
        >
          <FormattedContent text={message.content} />
        </div>

        {!isUser && (hasGroundingInfo || message.sources?.length > 0) && (
          <div className="message__meta">
            {message.grounded === true && (
              <span className="grounding-badge grounding-badge--grounded">
                ✓ Grounded in FinBase docs
              </span>
            )}
            {isInsufficient && (
              <span className="grounding-badge grounding-badge--insufficient">
                Insufficient document context
              </span>
            )}
            {!message.grounded && !isInsufficient && hasGroundingInfo && (
              <span className="grounding-badge grounding-badge--insufficient">
                Not grounded
              </span>
            )}
            <SourceCitations sources={message.sources} />
          </div>
        )}
      </div>
    </article>
  );
}

export default ChatMessage;
