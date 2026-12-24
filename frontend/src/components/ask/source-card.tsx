import Link from "next/link";
import { cn } from "@/lib/cn";
import { isOld } from "@/lib/source-warnings";
import { snippet } from "@/lib/text";
import { timeAgo } from "@/lib/time";
import type { AskSource } from "@/lib/types";

export function SourceCard({ source, id, highlighted }: { source: AskSource; id: string; highlighted: boolean }) {
  return (
    <Link
      id={id}
      href={`/d/${source.document_id}`}
      aria-current={highlighted ? "true" : undefined}
      className={cn(
        "block rounded-xl border bg-surface p-3 transition-shadow hover:border-brand/50",
        highlighted ? "border-brand ring-2 ring-brand/30" : "border-line",
      )}
    >
      <div className="flex items-center gap-2 text-sm font-semibold">
        <span className="grid size-5 place-items-center rounded bg-brand text-[11px] text-on-brand">{source.n}</span>
        <span className="truncate">{source.title}</span>
      </div>
      <p className="mt-1 line-clamp-2 text-xs text-mute">{snippet(source.text)}</p>
      <p className={cn("mt-1 text-[11px]", isOld(source.updated_at) ? "font-semibold text-amber-ink" : "text-mute")}>
        Updated {timeAgo(source.updated_at)}
      </p>
    </Link>
  );
}
