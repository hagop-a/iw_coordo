import type { ReactNode } from "react";

// The assistant writes short Markdown: paragraphs, bullet or numbered lists, **bold** and
// `code`. This renders exactly that as React elements, so model output is never injected as HTML.

function inline(text: string, keyPrefix: string): ReactNode[] {
  return text
    .split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
    .filter(Boolean)
    .map((part, index) => {
      const key = `${keyPrefix}-${index}`;
      if (part.startsWith("**") && part.endsWith("**")) {
        return (
          <strong key={key} className="font-semibold text-slate-900">
            {part.slice(2, -2)}
          </strong>
        );
      }
      if (part.startsWith("`") && part.endsWith("`")) {
        return (
          <code key={key} className="rounded bg-slate-100 px-1 font-mono text-[0.85em]">
            {part.slice(1, -1)}
          </code>
        );
      }
      return part;
    });
}

const BULLET = /^\s*(?:[-*•]|\d+[.)])\s+/;

export function Markdown({ text }: { text: string }) {
  const blocks = text.trim().split(/\n\s*\n/);
  return (
    <div className="space-y-2.5">
      {blocks.map((block, b) => {
        const lines = block.split("\n").filter((line) => line.trim());
        const listStart = lines.findIndex((line) => BULLET.test(line));
        if (listStart === -1) {
          return (
            <p key={b}>
              {lines.map((line, l) => (
                <span key={l}>
                  {l > 0 && <br />}
                  {inline(line.replace(/^#+\s*/, ""), `${b}-${l}`)}
                </span>
              ))}
            </p>
          );
        }
        const ordered = /^\s*\d/.test(lines[listStart]);
        const items = lines.slice(listStart).reduce<string[]>((acc, line) => {
          if (BULLET.test(line) || acc.length === 0) acc.push(line.replace(BULLET, ""));
          else acc[acc.length - 1] += ` ${line.trim()}`;
          return acc;
        }, []);
        const List = ordered ? "ol" : "ul";
        return (
          <div key={b} className="space-y-1.5">
            {lines.slice(0, listStart).map((line, l) => (
              <p key={l}>{inline(line, `${b}-p${l}`)}</p>
            ))}
            <List className={ordered ? "list-decimal space-y-1 pl-5" : "list-disc space-y-1 pl-5"}>
              {items.map((item, i) => (
                <li key={i}>{inline(item, `${b}-${i}`)}</li>
              ))}
            </List>
          </div>
        );
      })}
    </div>
  );
}
