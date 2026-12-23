import { Fragment, type ReactNode } from "react";

/**
 * The small Markdown subset program terms use (headings, lists, paragraphs, **bold**), rendered
 * as React elements: no HTML from the text ever reaches the page.
 */
export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) {
      blocks.push(
        <ul key={`ul-${blocks.length}`} className="ms-5 list-disc space-y-1">
          {list.map((item, i) => (
            <li key={i}>{inline(item)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (/^[-*]\s+/.test(line) || /^\d+[.)]\s+/.test(line)) {
      list.push(line.replace(/^([-*]|\d+[.)])\s+/, ""));
      continue;
    }
    flush();
    if (!line) continue;
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (heading) {
      const level = heading[1]?.length ?? 1;
      const content = inline(heading[2] ?? "");
      blocks.push(
        level === 1 ? (
          <h3 key={blocks.length} className="mt-4 text-lg font-bold first:mt-0">
            {content}
          </h3>
        ) : (
          <h4 key={blocks.length} className="mt-3 font-bold first:mt-0">
            {content}
          </h4>
        ),
      );
    } else {
      blocks.push(<p key={blocks.length}>{inline(line)}</p>);
    }
  }
  flush();
  return <div className="flex flex-col gap-2 text-sm leading-7">{blocks}</div>;
}

function inline(text: string): ReactNode {
  return text
    .split(/(\*\*[^*]+\*\*)/g)
    .map((part, i) =>
      part.startsWith("**") && part.endsWith("**") ? (
        <strong key={i}>{part.slice(2, -2)}</strong>
      ) : (
        <Fragment key={i}>{part}</Fragment>
      ),
    );
}
