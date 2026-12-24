import { splitCitations } from "./cite";
import type { AskResponse, AskSource } from "./types";

// shortcut: one age limit for every document, add a review date per document if some go stale faster
const OLD_MS = 365 * 24 * 60 * 60 * 1000;

export const isOld = (updatedAt: string, now: Date = new Date()): boolean =>
  now.getTime() - new Date(updatedAt).getTime() > OLD_MS;

const list = new Intl.ListFormat("en", { type: "conjunction" });
const names = (sources: AskSource[]) =>
  `Source${sources.length === 1 ? "" : "s"} ${list.format(sources.map((s) => String(s.n)))}`;

/** What a reader should know before relying on this answer. */
export function sourceWarnings({ answer, sources, conflicts }: AskResponse, now: Date = new Date()): string[] {
  const warnings: string[] = [];

  const disagreeing = sources.filter((s) => conflicts.includes(s.n));
  if (disagreeing.length > 1) {
    const [newest, next] = [...disagreeing].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at));
    const clear = newest.updated_at.slice(0, 10) !== next.updated_at.slice(0, 10);
    warnings.push(
      `${names(disagreeing)} disagree. ${clear ? `Source ${newest.n} was updated most recently. ` : ""}Check them before you rely on this answer.`,
    );
  }

  const cited = new Set(splitCitations(answer ?? "", sources.length).map((part) => (part.kind === "cite" ? part.n : 0)));
  const old = sources.filter((s) => cited.has(s.n) && isOld(s.updated_at, now));
  if (old.length) {
    warnings.push(`${names(old)} ${old.length === 1 ? "was" : "were"} last updated over a year ago and may be out of date.`);
  }
  return warnings;
}
