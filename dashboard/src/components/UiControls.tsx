import { Children, Fragment, cloneElement, isValidElement } from "react";
import type { ComponentPropsWithoutRef, CSSProperties, ReactElement, ReactNode } from "react";

/** Native form semantics; Chromium's customizable picker is themed in CSS.
 * Browsers without base-select retain their accessible system picker. */
export function ThemedSelect({ className, ...props }: ComponentPropsWithoutRef<"select">) {
  return <select {...props} className={[className, "sv-select"].filter(Boolean).join(" ")} />;
}

type NodeProps = { children?: ReactNode; className?: string; colSpan?: number; style?: CSSProperties; title?: string; role?: string; scope?: string; [key: string]: unknown };
type Element = ReactElement<NodeProps>;
function elements(children: ReactNode): Element[] {
  return Children.toArray(children).flatMap(child => {
    if (!isValidElement<NodeProps>(child)) return [];
    return child.type === Fragment ? elements(child.props.children) : [child];
  });
}
function plainText(node: ReactNode): string | null {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (node == null || typeof node === "boolean") return "";
  if (Array.isArray(node)) {
    const parts = node.map(plainText);
    return parts.some(p => p === null) ? null : parts.join("");
  }
  return null;
}
function hasButton(node: ReactNode): boolean {
  return elements(node).some(el => el.type === "button" || hasButton(el.props.children));
}
function mapFragments(node: ReactNode, fn: (el: Element) => ReactNode): ReactNode {
  return Children.map(node, child => {
    if (!isValidElement<NodeProps>(child)) return child;
    if (child.type === Fragment) return cloneElement(child, undefined, mapFragments(child.props.children, fn));
    return fn(child);
  });
}

/** Retain the supplied rows, keys, handlers, cell contents and column order.
 * Container queries turn the same semantic table into labelled rows on narrow panels. */
export function ResponsiveTable({ children, className, ...props }: ComponentPropsWithoutRef<"table">) {
  const sections = elements(children);
  const heads = sections.filter(el => el.type === "thead").flatMap(el => elements(el.props.children));
  const headerCells = heads.flatMap(row => elements(row.props.children));
  const labels = headerCells.map(cell => plainText(cell.props.children) ?? "");
  const bodyRows = sections.filter(el => el.type === "tbody").flatMap(el => elements(el.props.children));
  const actionColumns = labels.map((label, index) => /\bactions?\b/i.test(label) && bodyRows.some(row => {
    const cell = elements(row.props.children)[index];
    return cell && !cell.props.colSpan && hasButton(cell.props.children);
  }));
  const renderSection = (section: Element) => {
    if (section.type !== "thead" && section.type !== "tbody" && section.type !== "tfoot") return section;
    const header = section.type === "thead";
    return cloneElement(section, { role: "rowgroup" }, mapFragments(section.props.children, row => {
      if (row.type !== "tr") return row;
      let col = 0;
      return cloneElement(row, { role: "row" }, mapFragments(row.props.children, cell => {
        if (cell.type !== "td" && cell.type !== "th") return cell;
        const index = col;
        col += cell.props.colSpan || 1;
        const spanning = (cell.props.colSpan || 1) > 1;
        const action = !spanning && actionColumns[index];
        const numeric = /^(#|ID|Rank|Balance|Earned|Spent|Points|Price|Prize|Entries|Inventory|Played|Wins|Losses|Attempts|Guess|Difference|Size)\b|^#$/i.test(labels[index] || "");
        const names = [cell.props.className, action ? "sv-action-cell" : "", numeric ? "sv-numeric-cell" : "", spanning ? "sv-span-cell" : ""].filter(Boolean).join(" ");
        if (header) return cloneElement(cell, { className: names, role: "columnheader", scope: "col" });
        const content = cell.props.children;
        const text = plainText(content);
        // Keep numerical values and existing structured content intact; text may expand on focus.
        const truncate = !action && !numeric && !spanning && text !== null && text.length > 32 && !cell.props.style?.whiteSpace;
        const value = truncate ? <span className="sv-cell-text" tabIndex={0} title={text} onClick={event => event.currentTarget.focus()}>{content}</span> : content;
        return cloneElement(cell, { className: names, role: "cell" },
          !spanning && <span className="sv-cell-label" aria-hidden="true">{labels[index]}</span>,
          <div className="sv-cell-value">{value}</div>);
      }));
    }));
  };
  return <div className={`sv-table-frame${labels.length >= 6 ? " sv-table-dense" : ""}`}>
    <table {...props} role="table" className={[className, "sv-table"].filter(Boolean).join(" ")}>
      {mapFragments(children, renderSection)}
    </table>
  </div>;
}
