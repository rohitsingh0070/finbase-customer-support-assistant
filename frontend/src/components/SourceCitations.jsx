import { useState } from "react";

/**
 * Consolidates duplicate (document, page) citations while preserving section notes.
 */
function consolidateSources(sources) {
  const byKey = new Map();
  for (const src of sources) {
    if (!src?.document) continue;
    const pageKey = src.page ?? "";
    const key = `${src.document}::${pageKey}`;
    if (!byKey.has(key)) {
      byKey.set(key, {
        document: src.document,
        page: src.page,
        chunk_id: src.chunk_id,
        sections: src.section ? [src.section] : [],
      });
    } else if (src.section) {
      const existing = byKey.get(key);
      if (!existing.sections.includes(src.section)) {
        existing.sections.push(src.section);
      }
    }
  }
  return Array.from(byKey.values());
}

/**
 * Displays verified, consolidated source citations returned by the FastAPI backend.
 * Never invents or modifies citations on the frontend.
 */
function SourceCitations({ sources }) {
  const [expanded, setExpanded] = useState(false);

  if (!Array.isArray(sources) || sources.length === 0) {
    return null;
  }

  const uniqueSources = consolidateSources(sources);
  const label =
    uniqueSources.length === 1
      ? "1 source cited"
      : `${uniqueSources.length} sources cited`;

  return (
    <div className="citations">
      <button
        type="button"
        className="citations__toggle"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
      >
        <span>{label}</span>
        <span className="citations__chevron" aria-hidden="true">
          {expanded ? "▲" : "▼"}
        </span>
      </button>

      {expanded && (
        <ul className="citations__list">
          {uniqueSources.map((src, idx) => (
            <li
              key={`${src.document}-${src.page ?? idx}`}
              className="citations__item"
            >
              <span className="citations__doc">{src.document}</span>
              {src.page !== undefined && src.page !== null && (
                <span className="citations__page">Page {src.page}</span>
              )}
              {src.sections.length > 0 && (
                <span className="citations__section">
                  {src.sections.join(" · ")}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default SourceCitations;
